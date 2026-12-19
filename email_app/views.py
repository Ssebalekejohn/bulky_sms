import csv
import io
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from billing.analytics import build_client_email_charts
from billing.models import CreditBalance
from .domains import generate_dkim_keypair, verify_domain_dns
from .models import EmailCampaign, EmailRecipient, EmailContact, EmailLog, SenderDomain
from .forms import (
    QuickEmailForm, EmailCampaignForm, EmailCSVUploadForm, EmailContactForm, SenderDomainForm
)
from .tasks import send_email_campaign_task


def _split_invalid_emails(emails):
    valid, invalid = [], []
    for email in emails:
        try:
            validate_email(email)
            valid.append(email)
        except ValidationError:
            invalid.append(email)
    return valid, invalid


@login_required
def email_dashboard(request):
    campaigns = EmailCampaign.objects.filter(user=request.user)[:5]
    recent_logs = EmailLog.objects.filter(user=request.user)[:5]
    stats = {
        'total_campaigns': EmailCampaign.objects.filter(user=request.user).count(),
        'scheduled_count': EmailCampaign.objects.filter(user=request.user, status='scheduled').count(),
        'total_contacts': EmailContact.objects.filter(user=request.user).count(),
        'total_sent': EmailLog.objects.filter(user=request.user, status='sent').count(),
    }
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    charts = build_client_email_charts(request.user)
    return render(request, 'email_app/dashboard.html', {
        'stats': stats,
        'campaigns': campaigns,
        'recent_logs': recent_logs,
        'balance': balance,
        'charts': charts,
    })


@login_required
def quick_email(request):
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    verified_domains = SenderDomain.objects.filter(user=request.user, is_verified=True)
    if request.method == 'POST':
        form = QuickEmailForm(request.POST)
        if form.is_valid():
            emails = list(dict.fromkeys(
                e.strip() for e in form.cleaned_data['recipients'].splitlines() if e.strip()
            ))
            if balance.credits < len(emails):
                messages.error(request, f'Insufficient credits. Need {len(emails)}, have {balance.credits}.')
                return render(request, 'email_app/quick_email.html', {
                    'form': form, 'balance': balance, 'verified_domains': verified_domains,
                })

            scheduled_at = form.cleaned_data.get('scheduled_at')
            with transaction.atomic():
                campaign = EmailCampaign.objects.create(
                    user=request.user,
                    name=f'Quick Email {timezone.now().strftime("%Y-%m-%d %H:%M")}',
                    subject=form.cleaned_data['subject'],
                    body_text=form.cleaned_data['body_text'],
                    body_html=form.cleaned_data.get('body_html', ''),
                    from_name=form.cleaned_data.get('from_name', ''),
                    from_email=form.cleaned_data.get('from_email', ''),
                    total_recipients=len(emails),
                    scheduled_at=scheduled_at,
                    status='scheduled' if scheduled_at else 'sending',
                    source='web',
                )
                EmailRecipient.objects.bulk_create([EmailRecipient(campaign=campaign, email=e) for e in emails])
                if not scheduled_at:
                    transaction.on_commit(lambda cid=campaign.id: send_email_campaign_task.delay(cid))

            if not scheduled_at:
                messages.success(request, f'Sending email to {len(emails)} recipients...')
            else:
                messages.success(request, f'Email scheduled for {campaign.scheduled_at}')
            return redirect('email_campaign_list')
    else:
        form = QuickEmailForm()
    return render(request, 'email_app/quick_email.html', {
        'form': form, 'balance': balance, 'verified_domains': verified_domains,
    })


@login_required
def email_campaign_list(request):
    campaigns = EmailCampaign.objects.filter(user=request.user)
    return render(request, 'email_app/campaign_list.html', {'campaigns': campaigns})


@login_required
def email_campaign_detail(request, pk):
    campaign = get_object_or_404(EmailCampaign, pk=pk, user=request.user)
    recipients = campaign.recipients.all()[:50]
    return render(request, 'email_app/campaign_detail.html', {'campaign': campaign, 'recipients': recipients})


@login_required
def create_email_campaign(request):
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    contacts = EmailContact.objects.filter(user=request.user)
    groups = contacts.values_list('group', flat=True).distinct().exclude(group='')
    verified_domains = SenderDomain.objects.filter(user=request.user, is_verified=True)

    if request.method == 'POST':
        form = EmailCampaignForm(request.POST)
        if form.is_valid():
            selected_emails = list(dict.fromkeys(request.POST.getlist('emails')))
            selected_groups = request.POST.getlist('groups')
            if selected_groups:
                group_emails = list(contacts.filter(group__in=selected_groups).values_list('email', flat=True))
                selected_emails = list(dict.fromkeys(selected_emails + group_emails))
            manual = [e.strip() for e in request.POST.get('manual_emails', '').splitlines() if e.strip()]
            selected_emails = list(dict.fromkeys(selected_emails + manual))

            if not selected_emails:
                messages.error(request, 'Please select at least one recipient.')
                return render(request, 'email_app/create_campaign.html', {'form': form, 'contacts': contacts, 'groups': groups, 'balance': balance})

            valid_emails, invalid_emails = _split_invalid_emails(selected_emails)
            if invalid_emails:
                messages.error(request, f'Invalid email address(es): {", ".join(invalid_emails[:5])}')
                return render(request, 'email_app/create_campaign.html', {'form': form, 'contacts': contacts, 'groups': groups, 'balance': balance})

            if balance.credits < len(valid_emails):
                messages.error(request, f'Insufficient credits. Need {len(valid_emails)}, have {balance.credits}.')
                return render(request, 'email_app/create_campaign.html', {'form': form, 'contacts': contacts, 'groups': groups, 'balance': balance})

            with transaction.atomic():
                campaign = form.save(commit=False)
                campaign.user = request.user
                campaign.total_recipients = len(valid_emails)
                campaign.status = 'scheduled' if campaign.scheduled_at else 'sending'
                campaign.source = 'web'
                campaign.save()
                EmailRecipient.objects.bulk_create([EmailRecipient(campaign=campaign, email=e) for e in valid_emails])
                if not campaign.scheduled_at:
                    transaction.on_commit(lambda cid=campaign.id: send_email_campaign_task.delay(cid))

            if not campaign.scheduled_at:
                messages.success(request, 'Email campaign started!')
            else:
                messages.success(request, f'Campaign scheduled for {campaign.scheduled_at}')
            return redirect('email_campaign_list')
    else:
        form = EmailCampaignForm()
    return render(request, 'email_app/create_campaign.html', {
        'form': form, 'contacts': contacts, 'groups': groups, 'balance': balance,
        'verified_domains': verified_domains,
    })


@login_required
def email_contact_list(request):
    all_contacts = EmailContact.objects.filter(user=request.user)
    groups = all_contacts.values_list('group', flat=True).distinct().exclude(group='')
    selected_group = request.GET.get('group', '').strip()
    query = request.GET.get('q', '').strip()

    contacts = all_contacts
    if selected_group:
        contacts = contacts.filter(group=selected_group)
    if query:
        contacts = contacts.filter(Q(name__icontains=query) | Q(email__icontains=query))

    if request.method == 'POST':
        form = EmailContactForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email'].strip()
            if EmailContact.objects.filter(user=request.user, email=email).exists():
                messages.warning(request, f'Contact {email} already exists.')
            else:
                contact = form.save(commit=False)
                contact.user = request.user
                contact.email = email
                contact.save()
                messages.success(request, f'Contact {email} added!')
                return redirect('email_contact_list')
    else:
        form = EmailContactForm()

    return render(request, 'email_app/contact_list.html', {
        'contacts': contacts,
        'groups': groups,
        'selected_group': selected_group,
        'query': query,
        'form': form,
    })


@login_required
def delete_email_contact(request, pk):
    if request.method == 'POST':
        contact = get_object_or_404(EmailContact, pk=pk, user=request.user)
        contact.delete()
        messages.success(request, 'Email contact deleted.')
    return redirect('email_contact_list')


@login_required
def cancel_email_campaign(request, pk):
    if request.method == 'POST':
        campaign = get_object_or_404(EmailCampaign, pk=pk, user=request.user)
        if campaign.status == 'scheduled':
            campaign.status = 'draft'
            campaign.scheduled_at = None
            campaign.save(update_fields=['status', 'scheduled_at'])
            messages.success(request, 'Scheduled email campaign cancelled and moved to draft.')
        else:
            messages.warning(request, 'Only scheduled campaigns can be cancelled.')
    return redirect('email_campaign_detail', pk=pk)


@login_required
def upload_email_contacts(request):
    if request.method == 'POST':
        form = EmailCSVUploadForm(request.POST, request.FILES)
        if form.is_valid():
            csv_file = request.FILES['csv_file']
            group = (form.cleaned_data.get('group') or '').strip()
            try:
                decoded = csv_file.read().decode('utf-8-sig')
            except UnicodeDecodeError:
                messages.error(request, 'Invalid file encoding. Please upload a UTF-8 CSV file.')
                return render(request, 'email_app/upload_contacts.html', {'form': form})

            reader = csv.DictReader(io.StringIO(decoded))
            fieldnames = [f.strip().lower() for f in (reader.fieldnames or [])]
            if 'email' not in fieldnames:
                messages.error(request, 'CSV must include an "email" column.')
                return render(request, 'email_app/upload_contacts.html', {'form': form})

            created, skipped, invalid = 0, 0, 0
            for raw_row in reader:
                row = {(k or '').strip().lower(): (v or '').strip() for k, v in raw_row.items() if k is not None}
                email = row.get('email', '')
                if not email:
                    continue
                try:
                    validate_email(email)
                except ValidationError:
                    invalid += 1
                    continue
                _, was_created = EmailContact.objects.get_or_create(
                    user=request.user,
                    email=email,
                    defaults={'name': row.get('name', ''), 'group': row.get('group') or group},
                )
                if was_created:
                    created += 1
                else:
                    skipped += 1

            msg = f'Imported {created} contacts. {skipped} duplicates skipped.'
            if invalid:
                msg += f' {invalid} invalid email(s) skipped.'
            messages.success(request, msg)
            return redirect('email_contact_list')
    else:
        form = EmailCSVUploadForm()
    return render(request, 'email_app/upload_contacts.html', {'form': form})


@login_required
def email_history(request):
    logs = EmailLog.objects.filter(user=request.user)
    return render(request, 'email_app/history.html', {'logs': logs})


@login_required
def sender_domains(request):
    domains = SenderDomain.objects.filter(user=request.user)
    if request.method == 'POST':
        form = SenderDomainForm(request.POST)
        if form.is_valid():
            domain_name = form.cleaned_data['domain']
            if SenderDomain.objects.filter(user=request.user, domain=domain_name).exists():
                messages.warning(request, f'{domain_name} is already in your sending domains.')
            elif SenderDomain.objects.filter(domain=domain_name, is_verified=True).exclude(user=request.user).exists():
                messages.error(request, f'{domain_name} is already verified by another account.')
            else:
                private_pem, public_txt = generate_dkim_keypair()
                SenderDomain.objects.create(
                    user=request.user,
                    domain=domain_name,
                    dkim_private_key=private_pem,
                    dkim_public_key_txt=public_txt,
                )
                messages.success(request, f'Added {domain_name}. Add the DNS records below and click Verify DNS.')
                return redirect('sender_domains')
    else:
        form = SenderDomainForm()
    return render(request, 'email_app/domains.html', {
        'domains': domains,
        'form': form,
    })


@login_required
def verify_sender_domain(request, pk):
    domain_obj = get_object_or_404(SenderDomain, pk=pk, user=request.user)
    if request.method == 'POST':
        if SenderDomain.objects.filter(domain=domain_obj.domain, is_verified=True).exclude(pk=domain_obj.pk).exists():
            messages.error(request, f'{domain_obj.domain} is already verified by another account.')
            return redirect('sender_domains')
        ok, details = verify_domain_dns(domain_obj)
        if ok:
            messages.success(request, f'{domain_obj.domain} is verified! You can now send directly from @{domain_obj.domain}.')
        else:
            messages.warning(request, f'{domain_obj.domain} DNS not ready yet: {"; ".join(details["errors"])}')
    return redirect('sender_domains')


@login_required
def delete_sender_domain(request, pk):
    if request.method == 'POST':
        domain_obj = get_object_or_404(SenderDomain, pk=pk, user=request.user)
        name = domain_obj.domain
        domain_obj.delete()
        messages.success(request, f'Removed {name}.')
    return redirect('sender_domains')
