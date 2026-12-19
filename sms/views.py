import csv
import io
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from billing.analytics import build_client_sms_charts
from billing.models import CreditBalance, SMSPricingSettings
from email_app.models import EmailContact, EmailLog
from .models import SMSCampaign, SMSRecipient, Contact, SMSLog
from .forms import QuickSMSForm, CampaignForm, CSVUploadForm, ContactForm
from .tasks import send_campaign_task


@login_required
def dashboard(request):
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    campaigns = SMSCampaign.objects.filter(user=request.user)[:5]
    recent_logs = SMSLog.objects.filter(user=request.user)[:5]
    stats = {
        'total_campaigns': SMSCampaign.objects.filter(user=request.user).count(),
        'scheduled_count': SMSCampaign.objects.filter(user=request.user, status='scheduled').count(),
        'total_contacts': Contact.objects.filter(user=request.user).count(),
        'email_contacts': EmailContact.objects.filter(user=request.user).count(),
        'total_sent': SMSLog.objects.filter(user=request.user, status='sent').count(),
        'email_sent': EmailLog.objects.filter(user=request.user, status='sent').count(),
        'balance': balance.credits,
        'sms_provider': (settings.SMS_PROVIDER or 'mock').upper(),
        'chars_per_sms': SMSPricingSettings.get_chars_per_sms(),
    }
    charts = build_client_sms_charts(request.user)
    return render(request, 'sms/dashboard.html', {
        'stats': stats,
        'campaigns': campaigns,
        'recent_logs': recent_logs,
        'charts': charts,
    })


@login_required
def quick_send(request):
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    chars_per_sms = SMSPricingSettings.get_chars_per_sms()
    if request.method == 'POST':
        form = QuickSMSForm(request.POST)
        if form.is_valid():
            phones = list(dict.fromkeys(
                p.strip() for p in form.cleaned_data['recipients'].splitlines() if p.strip()
            ))
            message = form.cleaned_data['message']
            sender_id = form.cleaned_data.get('sender_id') or request.user.sender_id
            scheduled_at = form.cleaned_data.get('scheduled_at')

            sms_parts = max(1, (len(message) + chars_per_sms - 1) // chars_per_sms)
            required_credits = len(phones) * sms_parts

            if balance.credits < required_credits:
                messages.error(request, f'Insufficient credits. Need {required_credits}, have {balance.credits}.')
                return render(request, 'sms/quick_send.html', {'form': form, 'balance': balance, 'chars_per_sms': chars_per_sms})

            with transaction.atomic():
                campaign = SMSCampaign.objects.create(
                    user=request.user,
                    name=f'Quick Send {timezone.now().strftime("%Y-%m-%d %H:%M")}',
                    message=message,
                    sender_id=sender_id,
                    total_recipients=len(phones),
                    scheduled_at=scheduled_at,
                    status='scheduled' if scheduled_at else 'sending',
                    source='web',
                )
                SMSRecipient.objects.bulk_create([
                    SMSRecipient(campaign=campaign, phone=p) for p in phones
                ])
                if not scheduled_at:
                    transaction.on_commit(lambda cid=campaign.id: send_campaign_task.delay(cid))

            if not scheduled_at:
                messages.success(request, f'Sending SMS to {len(phones)} recipients...')
            else:
                messages.success(request, f'SMS scheduled for {scheduled_at}')
            return redirect('campaign_list')
    else:
        form = QuickSMSForm()
    return render(request, 'sms/quick_send.html', {'form': form, 'balance': balance, 'chars_per_sms': chars_per_sms})


@login_required
def campaign_list(request):
    campaigns = SMSCampaign.objects.filter(user=request.user)
    return render(request, 'sms/campaign_list.html', {'campaigns': campaigns})


@login_required
def campaign_detail(request, pk):
    campaign = get_object_or_404(SMSCampaign, pk=pk, user=request.user)
    recipients = campaign.recipients.all()[:50]
    return render(request, 'sms/campaign_detail.html', {'campaign': campaign, 'recipients': recipients})


@login_required
def create_campaign(request):
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    contacts = Contact.objects.filter(user=request.user)
    groups = contacts.values_list('group', flat=True).distinct().exclude(group='')
    chars_per_sms = SMSPricingSettings.get_chars_per_sms()

    if request.method == 'POST':
        form = CampaignForm(request.POST)
        if form.is_valid():
            selected_phones = request.POST.getlist('phones')
            selected_groups = request.POST.getlist('groups')
            manual_phones = [p.strip() for p in request.POST.get('manual_phones', '').splitlines() if p.strip()]

            ordered_phones = list(dict.fromkeys(selected_phones))
            if selected_groups:
                group_phones = list(contacts.filter(group__in=selected_groups).values_list('phone', flat=True))
                ordered_phones = list(dict.fromkeys(ordered_phones + group_phones))
            ordered_phones = list(dict.fromkeys(ordered_phones + manual_phones))

            if not ordered_phones:
                messages.error(request, 'Please select at least one recipient.')
                return render(request, 'sms/create_campaign.html', {'form': form, 'contacts': contacts, 'groups': groups, 'balance': balance, 'chars_per_sms': chars_per_sms})

            message = form.cleaned_data['message']
            sms_parts = max(1, (len(message) + chars_per_sms - 1) // chars_per_sms)
            required_credits = len(ordered_phones) * sms_parts

            if balance.credits < required_credits:
                messages.error(request, f'Insufficient credits. Need {required_credits}, have {balance.credits}.')
                return render(request, 'sms/create_campaign.html', {'form': form, 'contacts': contacts, 'groups': groups, 'balance': balance, 'chars_per_sms': chars_per_sms})

            with transaction.atomic():
                campaign = form.save(commit=False)
                campaign.user = request.user
                campaign.sender_id = campaign.sender_id or request.user.sender_id
                campaign.total_recipients = len(ordered_phones)
                campaign.status = 'scheduled' if campaign.scheduled_at else 'sending'
                campaign.source = 'web'
                campaign.save()

                SMSRecipient.objects.bulk_create([
                    SMSRecipient(campaign=campaign, phone=p) for p in ordered_phones
                ])
                if not campaign.scheduled_at:
                    transaction.on_commit(lambda cid=campaign.id: send_campaign_task.delay(cid))

            if not campaign.scheduled_at:
                messages.success(request, 'Campaign started!')
            else:
                messages.success(request, f'Campaign scheduled for {campaign.scheduled_at}')
            return redirect('campaign_list')
    else:
        form = CampaignForm()
    return render(request, 'sms/create_campaign.html', {'form': form, 'contacts': contacts, 'groups': groups, 'balance': balance, 'chars_per_sms': chars_per_sms})


@login_required
def contact_list(request):
    all_contacts = Contact.objects.filter(user=request.user)
    groups = all_contacts.values_list('group', flat=True).distinct().exclude(group='')
    selected_group = request.GET.get('group', '').strip()
    query = request.GET.get('q', '').strip()

    contacts = all_contacts
    if selected_group:
        contacts = contacts.filter(group=selected_group)
    if query:
        contacts = contacts.filter(Q(name__icontains=query) | Q(phone__icontains=query))

    if request.method == 'POST':
        form = ContactForm(request.POST)
        if form.is_valid():
            phone = form.cleaned_data['phone'].strip()
            if Contact.objects.filter(user=request.user, phone=phone).exists():
                messages.warning(request, f'Contact {phone} already exists.')
            else:
                contact = form.save(commit=False)
                contact.user = request.user
                contact.phone = phone
                contact.save()
                messages.success(request, f'Contact {phone} added!')
                return redirect('contact_list')
    else:
        form = ContactForm()

    return render(request, 'sms/contact_list.html', {
        'contacts': contacts,
        'groups': groups,
        'selected_group': selected_group,
        'query': query,
        'form': form,
    })


@login_required
def delete_contact(request, pk):
    if request.method == 'POST':
        contact = get_object_or_404(Contact, pk=pk, user=request.user)
        contact.delete()
        messages.success(request, 'Contact deleted.')
    return redirect('contact_list')


@login_required
def cancel_campaign(request, pk):
    if request.method == 'POST':
        campaign = get_object_or_404(SMSCampaign, pk=pk, user=request.user)
        if campaign.status == 'scheduled':
            campaign.status = 'draft'
            campaign.scheduled_at = None
            campaign.save(update_fields=['status', 'scheduled_at'])
            messages.success(request, 'Scheduled campaign cancelled and moved to draft.')
        else:
            messages.warning(request, 'Only scheduled campaigns can be cancelled.')
    return redirect('campaign_detail', pk=pk)


@login_required
def upload_contacts(request):
    if request.method == 'POST':
        form = CSVUploadForm(request.POST, request.FILES)
        if form.is_valid():
            csv_file = request.FILES['csv_file']
            group = (form.cleaned_data.get('group') or '').strip()
            try:
                decoded = csv_file.read().decode('utf-8-sig')
            except UnicodeDecodeError:
                messages.error(request, 'Invalid file encoding. Please upload a UTF-8 CSV file.')
                return render(request, 'sms/upload_contacts.html', {'form': form})

            reader = csv.DictReader(io.StringIO(decoded))
            fieldnames = [f.strip().lower() for f in (reader.fieldnames or [])]
            if 'phone' not in fieldnames:
                messages.error(request, 'CSV must include a "phone" column.')
                return render(request, 'sms/upload_contacts.html', {'form': form})

            created, skipped = 0, 0
            for raw_row in reader:
                row = {(k or '').strip().lower(): (v or '').strip() for k, v in raw_row.items() if k is not None}
                phone = row.get('phone', '')
                if not phone:
                    continue
                name = row.get('name', '')
                row_group = row.get('group') or group
                _, was_created = Contact.objects.get_or_create(
                    user=request.user,
                    phone=phone,
                    defaults={'name': name, 'group': row_group},
                )
                if was_created:
                    created += 1
                else:
                    skipped += 1

            messages.success(request, f'Imported {created} contacts. {skipped} duplicates skipped.')
            return redirect('contact_list')
    else:
        form = CSVUploadForm()
    return render(request, 'sms/upload_contacts.html', {'form': form})


@login_required
def sms_history(request):
    logs = SMSLog.objects.filter(user=request.user)
    return render(request, 'sms/history.html', {'logs': logs})
