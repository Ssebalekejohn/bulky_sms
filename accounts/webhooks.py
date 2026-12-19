import json
import logging
import requests
from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=2)
def dispatch_webhook_event(self, app_id, event, payload):
    """Send a signed JSON webhook POST to a ProductApp's webhook_url."""
    from .models import ProductApp

    app = ProductApp.objects.filter(pk=app_id, is_active=True).first()
    if not app or not app.webhook_url:
        return {'sent': False, 'reason': 'No active webhook URL'}

    body_dict = {
        'event': event,
        'app': {'id': app.id, 'name': app.name, 'slug': app.slug},
        'timestamp': timezone.now().isoformat(),
        'data': payload,
    }
    body_bytes = json.dumps(body_dict, sort_keys=True).encode('utf-8')
    headers = {
        'Content-Type': 'application/json',
        'X-Wamz-Event': event,
    }
    sig = app.sign_payload(body_bytes)
    if sig:
        headers['X-Wamz-Signature'] = sig

    try:
        resp = requests.post(app.webhook_url, data=body_bytes, headers=headers, timeout=8)
        return {'sent': 200 <= resp.status_code < 300, 'status_code': resp.status_code}
    except requests.RequestException as exc:
        logger.warning('Webhook delivery failed for app=%s event=%s: %s', app.slug, event, exc)
        return {'sent': False, 'error': str(exc)}


def emit_campaign_webhooks(campaign, event_name, actual_cost, remaining_balance):
    """Queue campaign completion and optional low-credit webhooks for campaign.app."""
    app = getattr(campaign, 'app', None)
    if not app or not app.webhook_url:
        return

    payload = {
        'campaign_id': campaign.id,
        'status': campaign.status,
        'total_recipients': campaign.total_recipients,
        'sent_count': campaign.sent_count,
        'failed_count': campaign.failed_count,
        'credits_used': actual_cost,
        'balance': remaining_balance,
    }
    try:
        dispatch_webhook_event.delay(app.id, event_name, payload)
        if actual_cost > 0 and app.low_credit_threshold > 0 and remaining_balance <= app.low_credit_threshold:
            dispatch_webhook_event.delay(app.id, 'credits.low', {
                'balance': remaining_balance,
                'threshold': app.low_credit_threshold,
            })
    except Exception as exc:
        logger.warning('Failed to enqueue webhook for app=%s: %s', app.slug, exc)
