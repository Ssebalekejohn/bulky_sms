from celery import shared_task
from django.utils import timezone
from django.db import transaction


@shared_task(bind=True, max_retries=3)
def send_campaign_task(self, campaign_id):
    from .models import SMSCampaign, SMSRecipient, SMSLog
    from .gateway import get_gateway
    from billing.models import CreditBalance, Transaction

    campaign = SMSCampaign.objects.select_related('user', 'app').get(pk=campaign_id)
    pending_recipients = list(campaign.recipients.filter(status='pending'))
    if not pending_recipients:
        if campaign.status not in ('completed', 'failed'):
            campaign.status = 'failed' if (campaign.sent_count == 0 and campaign.failed_count > 0) else 'completed'
            campaign.save(update_fields=['status'])
        return

    unit_cost = campaign.sms_parts
    reserved = len(pending_recipients) * unit_cost

    with transaction.atomic():
        balance, _ = CreditBalance.objects.get_or_create(user=campaign.user)
        balance = CreditBalance.objects.select_for_update().get(pk=balance.pk)
        if balance.credits < reserved:
            now = timezone.now()
            SMSRecipient.objects.filter(pk__in=[r.pk for r in pending_recipients]).update(
                status='failed', error_message='Insufficient credits'
            )
            campaign.failed_count += len(pending_recipients)
            campaign.status = 'failed'
            campaign.sent_at = now
            campaign.save(update_fields=['failed_count', 'status', 'sent_at'])
            return
        balance.deduct(reserved)
        campaign.status = 'sending'
        campaign.save(update_fields=['status'])

    gateway = get_gateway()
    sender_id = campaign.sender_id or campaign.user.sender_id or None
    newly_sent = 0
    logs_to_create = []

    try:
        for recipient in pending_recipients:
            result = gateway.send(recipient.phone, campaign.message, sender_id)
            if result['success']:
                recipient.status = 'sent'
                recipient.message_id = result.get('message_id', '')
                recipient.sent_at = timezone.now()
                campaign.sent_count += 1
                newly_sent += 1
            else:
                recipient.status = 'failed'
                recipient.error_message = str(result.get('error', ''))[:255]
                campaign.failed_count += 1
            recipient.save(update_fields=['status', 'message_id', 'error_message', 'sent_at'])
            logs_to_create.append(SMSLog(
                user=campaign.user,
                app=campaign.app,
                phone=recipient.phone,
                message=campaign.message,
                sender_id=sender_id or '',
                status='sent' if result['success'] else 'failed',
                message_id=recipient.message_id,
                credits_used=unit_cost if result['success'] else 0,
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
        actual_cost = newly_sent * unit_cost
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
                    description=f'Campaign: {campaign.name}',
                )
            if logs_to_create:
                SMSLog.objects.bulk_create(logs_to_create)
            campaign.credits_used += actual_cost
            campaign.save(update_fields=['sent_count', 'failed_count', 'credits_used'])
        from accounts.webhooks import emit_campaign_webhooks
        emit_campaign_webhooks(campaign, 'sms.completed', actual_cost, remaining_balance)


@shared_task
def process_scheduled_campaigns():
    """Run every minute via celery beat to dispatch scheduled campaigns"""
    from .models import SMSCampaign
    now = timezone.now()
    due = SMSCampaign.objects.filter(status='scheduled', scheduled_at__lte=now)
    for campaign in due:
        send_campaign_task.delay(campaign.id)


@shared_task(bind=True, max_retries=3)
def send_single_sms_task(self, user_id, phone, message, sender_id=None, source='api'):
    from .models import SMSLog
    from .gateway import get_gateway
    from billing.models import CreditBalance, Transaction, SMSPricingSettings
    from django.contrib.auth import get_user_model
    User = get_user_model()

    user = User.objects.get(pk=user_id)
    unit_cost = SMSPricingSettings.calculate_sms_parts(message)

    with transaction.atomic():
        balance, _ = CreditBalance.objects.get_or_create(user=user)
        balance = CreditBalance.objects.select_for_update().get(pk=balance.pk)
        if balance.credits < unit_cost:
            log = SMSLog.objects.create(
                user=user,
                phone=phone,
                message=message,
                sender_id=sender_id or '',
                status='failed',
                credits_used=0,
                source=source,
            )
            return {'success': False, 'error': 'Insufficient credits', 'log_id': log.id}
        balance.deduct(unit_cost)

    try:
        gateway = get_gateway()
        result = gateway.send(phone, message, sender_id)
    except Exception as exc:
        with transaction.atomic():
            bal = CreditBalance.objects.select_for_update().get(user=user)
            bal.add(unit_cost)
        raise self.retry(exc=exc, countdown=30)

    status = 'sent' if result['success'] else 'failed'
    log = SMSLog.objects.create(
        user=user,
        phone=phone,
        message=message,
        sender_id=sender_id or '',
        status=status,
        message_id=result.get('message_id', ''),
        credits_used=unit_cost if result['success'] else 0,
        source=source,
    )

    with transaction.atomic():
        if result['success']:
            Transaction.objects.create(
                user=user,
                transaction_type='deduction',
                credits=-unit_cost,
                status='completed',
                description=f'SMS to {phone}',
            )
        else:
            bal = CreditBalance.objects.select_for_update().get(user=user)
            bal.add(unit_cost)
    return {'success': result['success'], 'log_id': log.id}
