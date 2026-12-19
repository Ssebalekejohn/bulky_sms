from datetime import timedelta
from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone


def build_timeseries(days=7, user=None):
    """Return daily SMS & Email sent/failed counts over the last `days` days."""
    from sms.models import SMSLog
    from email_app.models import EmailLog

    today = timezone.localdate()
    start_date = today - timedelta(days=days - 1)
    date_list = [start_date + timedelta(days=i) for i in range(days)]

    sms_qs = SMSLog.objects.filter(created_at__date__gte=start_date)
    email_qs = EmailLog.objects.filter(created_at__date__gte=start_date)
    if user is not None:
        sms_qs = sms_qs.filter(user=user)
        email_qs = email_qs.filter(user=user)

    sms_by_day = {
        row['day']: row
        for row in sms_qs.annotate(day=TruncDate('created_at')).values('day').annotate(
            sent=Count('id', filter=Q(status__in=['sent', 'delivered'])),
            failed=Count('id', filter=Q(status='failed')),
        )
    }
    email_by_day = {
        row['day']: row
        for row in email_qs.annotate(day=TruncDate('created_at')).values('day').annotate(
            sent=Count('id', filter=Q(status='sent')),
            failed=Count('id', filter=Q(status='failed')),
        )
    }

    return {
        'labels': [d.strftime('%b %d') for d in date_list],
        'sms_sent': [int((sms_by_day.get(d) or {}).get('sent') or 0) for d in date_list],
        'sms_failed': [int((sms_by_day.get(d) or {}).get('failed') or 0) for d in date_list],
        'email_sent': [int((email_by_day.get(d) or {}).get('sent') or 0) for d in date_list],
        'email_failed': [int((email_by_day.get(d) or {}).get('failed') or 0) for d in date_list],
    }


def build_client_sms_charts(user):
    from sms.models import SMSLog
    from email_app.models import EmailLog

    ts = build_timeseries(days=7, user=user)
    sms_agg = SMSLog.objects.filter(user=user).aggregate(
        sent=Count('id', filter=Q(status__in=['sent', 'delivered'])),
        failed=Count('id', filter=Q(status='failed')),
        web=Count('id', filter=Q(source='web')),
        api=Count('id', filter=Q(source='api')),
    )
    email_sent = EmailLog.objects.filter(user=user, status='sent').count()
    email_failed = EmailLog.objects.filter(user=user, status='failed').count()
    return {
        'labels': ts['labels'],
        'sms_sent_series': ts['sms_sent'],
        'sms_failed_series': ts['sms_failed'],
        'donut_labels': ['SMS Sent', 'SMS Failed', 'Emails Sent', 'Emails Failed'],
        'donut_values': [
            int(sms_agg['sent'] or 0),
            int(sms_agg['failed'] or 0),
            int(email_sent),
            int(email_failed),
        ],
        'source_labels': ['Web Dashboard', 'REST API'],
        'source_values': [int(sms_agg['web'] or 0), int(sms_agg['api'] or 0)],
    }


def build_client_email_charts(user):
    from email_app.models import EmailLog

    ts = build_timeseries(days=7, user=user)
    agg = EmailLog.objects.filter(user=user).aggregate(
        sent=Count('id', filter=Q(status='sent')),
        failed=Count('id', filter=Q(status='failed')),
        web=Count('id', filter=Q(source='web')),
        api=Count('id', filter=Q(source='api')),
    )
    return {
        'labels': ts['labels'],
        'email_sent_series': ts['email_sent'],
        'email_failed_series': ts['email_failed'],
        'donut_labels': ['Emails Sent', 'Emails Failed'],
        'donut_values': [int(agg['sent'] or 0), int(agg['failed'] or 0)],
        'source_labels': ['Web Dashboard', 'REST API'],
        'source_values': [int(agg['web'] or 0), int(agg['api'] or 0)],
    }


def build_system_admin_analytics():
    from sms.models import SMSLog, SMSCampaign
    from email_app.models import EmailLog, EmailCampaign
    from billing.models import CreditBalance, Transaction

    User = get_user_model()
    ts = build_timeseries(days=14, user=None)

    sms_agg = SMSLog.objects.aggregate(
        sent=Count('id', filter=Q(status__in=['sent', 'delivered'])),
        failed=Count('id', filter=Q(status='failed')),
        credits=Sum('credits_used'),
    )
    email_agg = EmailLog.objects.aggregate(
        sent=Count('id', filter=Q(status='sent')),
        failed=Count('id', filter=Q(status='failed')),
    )
    sms_sent = int(sms_agg['sent'] or 0)
    sms_failed = int(sms_agg['failed'] or 0)
    sms_total = sms_sent + sms_failed
    delivery_rate = round((sms_sent / sms_total) * 100, 1) if sms_total else 100.0

    total_revenue = Transaction.objects.filter(
        transaction_type='purchase', status='completed'
    ).aggregate(total=Sum('amount'))['total'] or 0
    total_wallet_credits = CreditBalance.objects.aggregate(total=Sum('credits'))['total'] or 0

    top_clients_qs = (
        User.objects.annotate(
            sms_total=Count('sms_logs', distinct=True),
            email_total=Count('email_logs', distinct=True),
        )
        .order_by('-sms_total', '-email_total', 'username')[:6]
    )
    top_client_labels = [u.username for u in top_clients_qs]
    top_client_sms = [int(u.sms_total) for u in top_clients_qs]
    top_client_email = [int(u.email_total) for u in top_clients_qs]

    metrics = {
        'total_users': User.objects.count(),
        'sms_sent': sms_sent,
        'sms_failed': sms_failed,
        'sms_delivery_rate': delivery_rate,
        'sms_credits_used': int(sms_agg['credits'] or 0),
        'email_sent': int(email_agg['sent'] or 0),
        'email_failed': int(email_agg['failed'] or 0),
        'total_revenue': float(total_revenue),
        'total_wallet_credits': int(total_wallet_credits),
        'scheduled_campaigns': (
            SMSCampaign.objects.filter(status='scheduled').count()
            + EmailCampaign.objects.filter(status='scheduled').count()
        ),
    }
    charts = {
        'labels': ts['labels'],
        'sms_sent_series': ts['sms_sent'],
        'sms_failed_series': ts['sms_failed'],
        'email_sent_series': ts['email_sent'],
        'donut_labels': ['SMS Delivered', 'SMS Failed', 'Emails Sent', 'Emails Failed'],
        'donut_values': [sms_sent, sms_failed, metrics['email_sent'], metrics['email_failed']],
        'top_client_labels': top_client_labels,
        'top_client_sms': top_client_sms,
        'top_client_email': top_client_email,
    }
    return metrics, charts
