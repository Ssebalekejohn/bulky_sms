from celery import shared_task
from django.conf import settings
from django.utils import timezone
from django.db import transaction


@shared_task(bind=True, max_retries=3)
def send_email_campaign_task(self, campaign_id):
    from .models import EmailCampaign, EmailRecipient, EmailLog, SenderDomain
    from .gateway import send_email
    from billing.models import CreditBalance, Transaction

    campaign = EmailCampaign.objects.select_related('user', 'app').get(pk=campaign_id)
    pending_recipients = list(campaign.recipients.filter(status='pending'))
    if not pending_recipients:
        if campaign.status not in ('completed', 'failed'):
            campaign.status = 'failed' if (campaign.sent_count == 0 and campaign.failed_count > 0) else 'completed'
            campaign.save(update_fields=['status'])
        return

    reserved = len(pending_recipients)
    with transaction.atomic():
        balance, _ = CreditBalance.objects.get_or_create(user=campaign.user)
        balance = CreditBalance.objects.select_for_update().get(pk=balance.pk)
        if balance.credits < reserved:
            EmailRecipient.objects.filter(pk__in=[r.pk for r in pending_recipients]).update(
                status='failed', error_message='Insufficient credits'
            )
            campaign.failed_count += len(pending_recipients)
            campaign.status = 'failed'
            campaign.sent_at = timezone.now()
            campaign.save(update_fields=['failed_count', 'status', 'sent_at'])
            return
        balance.deduct(reserved)
        campaign.status = 'sending'
        campaign.save(update_fields=['status'])

    requested_from = (campaign.from_email or '').strip()
    requested_domain = requested_from.rsplit('@', 1)[1].lower() if '@' in requested_from else ''
    verified_domain = None
    if requested_domain:
        verified_domain = SenderDomain.objects.filter(
            user=campaign.user,
            domain=requested_domain,
            is_verified=True,
        ).first()

    if verified_domain:
        from_email = requested_from
        reply_to = campaign.reply_to or None
        dkim_domain = verified_domain.domain
        dkim_selector = verified_domain.dkim_selector
        dkim_private_key = verified_domain.dkim_private_key
    else:
        from_email = settings.DEFAULT_FROM_EMAIL
        reply_to = campaign.reply_to or requested_from or campaign.user.email or None
        dkim_domain = None
        dkim_selector = None
        dkim_private_key = None

    from_name = campaign.from_name or campaign.user.get_full_name() or campaign.user.username
    newly_sent = 0
    logs_to_create = []

    try:
        for recipient in pending_recipients:
            send_kwargs = dict(
                to_email=recipient.email,
                subject=campaign.subject,
                body_text=campaign.body_text,
                body_html=campaign.body_html or None,
                from_email=from_email,
                from_name=from_name,
                reply_to=reply_to,
            )
            if dkim_domain and dkim_private_key:
                send_kwargs.update(
                    dkim_domain=dkim_domain,
                    dkim_selector=dkim_selector,
                    dkim_private_key=dkim_private_key,
                )
            result = send_email(**send_kwargs)
            if result['success']:
                recipient.status = 'sent'
                recipient.sent_at = timezone.now()
                campaign.sent_count += 1
                newly_sent += 1
            else:
                recipient.status = 'failed'
                recipient.error_message = str(result.get('error', ''))[:255]
                campaign.failed_count += 1
            recipient.save(update_fields=['status', 'error_message', 'sent_at'])
            logs_to_create.append(EmailLog(
                user=campaign.user,
                app=campaign.app,
                to_email=recipient.email,
                subject=campaign.subject,
                body_text=campaign.body_text,
                from_email=from_email or '',
                status='sent' if result['success'] else 'failed',
                error_message=recipient.error_message,
                credits_used=1 if result['success'] else 0,
                source=campaign.source,
            ))

        campaign.status = 'failed' if (campaign.sent_count == 0 and campaign.failed_count > 0) else 'completed'
        campaign.sent_at = timezone.now()
        campaign.save(update_fields=['status', 'sent_at'])
    except Exception as exc:
        if self.request.retries >= self.max_retries:
            campaign.status = 'failed'
            campaign.save(update_fields=['status'])
        raise self.retry(exc=exc, countdown=60)
    finally:
        actual_cost = newly_sent
        refund = reserved - actual_cost
        remaining_balance = 0
        with transaction.atomic():
            bal = CreditBalance.objects.select_for_update().get(user=campaign.user)
            if refund > 0:
                bal.add(refund)
            remaining_balance = bal.credits
            if actual_cost > 0:
                Transaction.objects.create(
                    user=campaign.user,
                    transaction_type='deduction',
                    credits=-actual_cost,
                    status='completed',
                    description=f'Email Campaign: {campaign.name}',
                )
            if logs_to_create:
                EmailLog.objects.bulk_create(logs_to_create)
            campaign.credits_used += actual_cost
            campaign.save(update_fields=['sent_count', 'failed_count', 'credits_used'])
        from accounts.webhooks import emit_campaign_webhooks
        emit_campaign_webhooks(campaign, 'email.completed', actual_cost, remaining_balance)


@shared_task
def process_scheduled_email_campaigns():
    from .models import EmailCampaign
    now = timezone.now()
    due = EmailCampaign.objects.filter(status='scheduled', scheduled_at__lte=now)
    for campaign in due:
        send_email_campaign_task.delay(campaign.id)
