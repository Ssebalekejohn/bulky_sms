from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from accounts.models import ProductApp, MessageTemplate
from billing.models import CreditBalance
from sms.models import Contact, SMSLog, SMSCampaign
from sms.tasks import send_campaign_task
from email_app.models import EmailContact, SenderDomain, EmailCampaign

User = get_user_model()


class APITests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='apiuser', email='api@example.com', password='pw123456')
        self.api_key = self.user.generate_api_key()
        self.balance = CreditBalance.objects.create(user=self.user, credits=10)
        self.client = APIClient()
        self.client.credentials(HTTP_X_API_KEY=self.api_key)

    def test_duplicate_sms_contact_returns_400(self):
        Contact.objects.create(user=self.user, phone='+256700000001', name='One')
        resp = self.client.post('/api/v1/contacts/', {'phone': '+256700000001', 'name': 'Dup'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_duplicate_email_contact_returns_400(self):
        EmailContact.objects.create(user=self.user, email='dup@example.com', name='One')
        resp = self.client.post('/api/v1/email/contacts/', {'email': 'dup@example.com', 'name': 'Dup'}, format='json')
        self.assertEqual(resp.status_code, 400)

    @override_settings(SMS_PROVIDER='mock')
    def test_send_sms_api_deduplicates_and_queues(self):
        with patch('sms.tasks.send_campaign_task.delay') as mock_delay, self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post('/api/v1/sms/send/', {
                'to': ['+256700000001', '+256700000001'],
                'message': 'Hello API',
            }, format='json')
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['recipients'], 1)
        mock_delay.assert_called_once()

    @override_settings(DEFAULT_FROM_EMAIL='noreply@wamz.site')
    def test_api_sender_domain_lifecycle_and_private_key_hidden(self):
        resp = self.client.post('/api/v1/email/domains/', {'domain': 'clientbrand.com'}, format='json')
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['domain'], 'clientbrand.com')
        self.assertEqual(resp.data['expected_spf'], 'v=spf1 include:wamz.site ~all')
        self.assertNotIn('dkim_private_key', resp.data)
        dom_id = resp.data['id']
        dkim_txt = resp.data['dkim_public_key_txt']

        def fake_txt(qname, resolver=None):
            if qname == 'clientbrand.com':
                return ['v=spf1 include:wamz.site ~all']
            if qname == f'wamz._domainkey.clientbrand.com':
                return [dkim_txt]
            return []

        with patch('email_app.domains._lookup_txt_records', side_effect=fake_txt):
            vresp = self.client.post(f'/api/v1/email/domains/{dom_id}/verify/', format='json')
        self.assertEqual(vresp.status_code, 200)
        self.assertTrue(vresp.data['is_verified'])

        dresp = self.client.delete(f'/api/v1/email/domains/{dom_id}/')
        self.assertEqual(dresp.status_code, 204)
        self.assertFalse(SenderDomain.objects.filter(pk=dom_id).exists())

    @override_settings(SMS_PROVIDER='mock')
    def test_product_app_key_defaults_pause_and_daily_limit(self):
        app = ProductApp.objects.create(
            user=self.user,
            name='SpotPay',
            default_sender_id='SpotPay',
            default_from_name='SpotPay Alerts',
            default_from_email='noreply@spotpay.ug',
            daily_credit_limit=2,
        )
        client = APIClient()
        client.credentials(HTTP_X_API_KEY=app.api_key)

        with patch('sms.tasks.send_campaign_task.delay'), self.captureOnCommitCallbacks(execute=True):
            resp = client.post('/api/v1/sms/send/', {
                'to': ['+256700000011'],
                'message': 'OTP 1234',
            }, format='json')
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['app'], 'spotpay')
        camp = SMSCampaign.objects.get(pk=resp.data['campaign_id'])
        self.assertEqual(camp.app_id, app.id)
        self.assertEqual(camp.sender_id, 'SpotPay')

        with patch('email_app.tasks.send_email_campaign_task.delay'), self.captureOnCommitCallbacks(execute=True):
            eresp = client.post('/api/v1/email/send/', {
                'to': ['user@spotpay.ug'],
                'subject': 'Receipt',
                'body_text': 'Paid 5000 UGX',
            }, format='json')
        self.assertEqual(eresp.status_code, 201)
        ecamp = EmailCampaign.objects.get(pk=eresp.data['campaign_id'])
        self.assertEqual(ecamp.app_id, app.id)
        self.assertEqual(ecamp.from_email, 'noreply@spotpay.ug')
        self.assertEqual(ecamp.from_name, 'SpotPay Alerts')

        # Daily limit reached once 2 credits were already logged today
        SMSLog.objects.create(user=self.user, app=app, phone='+256700000011', message='hi', credits_used=2, source='api')
        blocked = client.post('/api/v1/sms/send/', {'to': ['+256700000012'], 'message': 'Blocked'}, format='json')
        self.assertEqual(blocked.status_code, 429)

        # Pausing app blocks requests
        app.is_active = False
        app.save(update_fields=['is_active'])
        paused = client.post('/api/v1/sms/send/', {'to': ['+256700000012'], 'message': 'Paused'}, format='json')
        self.assertIn(paused.status_code, (401, 403))

    @override_settings(SMS_PROVIDER='mock')
    def test_template_rendering_and_signed_webhook_on_completion(self):
        app = ProductApp.objects.create(
            user=self.user,
            name='vjmovie.online',
            default_sender_id='VJMovie',
            webhook_url='https://vjmovie.online/hooks/wamz/',
            low_credit_threshold=9,
        )
        MessageTemplate.objects.create(
            user=self.user,
            app=app,
            name='OTP',
            slug='otp-code',
            channel='sms',
            body_text='Code {{code}} expires in {{mins}} mins.',
        )
        client = APIClient()
        client.credentials(HTTP_X_API_KEY=app.api_key)

        with patch('sms.tasks.send_campaign_task.delay'):
            resp = client.post('/api/v1/sms/send/', {
                'to': ['+256700000022'],
                'template': 'otp-code',
                'variables': {'code': '4829', 'mins': '5'},
            }, format='json')
        self.assertEqual(resp.status_code, 201)
        camp = SMSCampaign.objects.get(pk=resp.data['campaign_id'])
        self.assertEqual(camp.message, 'Code 4829 expires in 5 mins.')

        with patch('accounts.webhooks.dispatch_webhook_event.delay') as mock_hook:
            send_campaign_task(camp.id)
        log = SMSLog.objects.get(user=self.user, phone='+256700000022')
        self.assertEqual(log.app_id, app.id)
        events = [call.args[1] for call in mock_hook.call_args_list]
        self.assertIn('sms.completed', events)
        self.assertIn('credits.low', events)
        sig = app.sign_payload(b'{"hello":"world"}')
        self.assertTrue(sig.startswith('sha256='))
