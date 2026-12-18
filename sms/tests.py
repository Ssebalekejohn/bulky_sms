from datetime import timedelta
from unittest.mock import patch, MagicMock
import requests
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from billing.models import CreditBalance, Transaction
from .gateway import UGSMSGateway, AfricasTalkingGateway, MockGateway, get_gateway
from .models import SMSCampaign, SMSRecipient, Contact, SMSLog
from .tasks import send_campaign_task, send_single_sms_task

User = get_user_model()


class GatewayTests(TestCase):
    @override_settings(SMS_PROVIDER='ugsms')
    def test_get_gateway_returns_ugsms(self):
        self.assertIsInstance(get_gateway(), UGSMSGateway)

    @override_settings(SMS_PROVIDER='mock')
    def test_get_gateway_returns_mock(self):
        self.assertIsInstance(get_gateway(), MockGateway)

    @override_settings(SMS_PROVIDER='ugsms', UGSMS_API_KEY='', UGSMS_API_URL='https://ugsms.com/api/v1/send')
    def test_ugsms_requires_api_key(self):
        res = UGSMSGateway().send('+256700000000', 'Hello')
        self.assertFalse(res['success'])
        self.assertIn('UGSMS_API_KEY', res['error'])

    @override_settings(
        SMS_PROVIDER='ugsms',
        UGSMS_API_KEY='secret-key',
        UGSMS_API_URL='https://ugsms.com/api/v2/sms/send',
        UGSMS_SENDER_ID='Vicotech',
    )
    @patch('sms.gateway.requests.post')
    def test_ugsms_send_success(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.ok = True
        mock_resp.json.return_value = {'success': True, 'data': {'message_id': 'ug_123'}}
        mock_post.return_value = mock_resp

        res = UGSMSGateway().send('+256700000000', 'Hello Uganda')
        self.assertTrue(res['success'])
        self.assertEqual(res['message_id'], 'ug_123')
        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs['headers']['X-API-Key'], 'secret-key')
        self.assertEqual(kwargs['json']['numbers'], '0700000000')
        self.assertEqual(kwargs['json']['message_body'], 'Hello Uganda')
        self.assertEqual(kwargs['json']['sender_id'], 'Vicotech')

    @override_settings(SMS_PROVIDER='ugsms', UGSMS_API_KEY='secret-key', UGSMS_API_URL='https://ugsms.com/api/v2/sms/send')
    @patch('sms.gateway.requests.post')
    def test_ugsms_http_error(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.ok = False
        mock_resp.status_code = 401
        mock_resp.json.return_value = {'success': False, 'message': 'Unauthorized'}
        mock_post.return_value = mock_resp

        res = UGSMSGateway().send('+256700000000', 'Hello')
        self.assertFalse(res['success'])
        self.assertEqual(res['error'], 'Unauthorized')

    @override_settings(SMS_PROVIDER='ugsms', UGSMS_API_KEY='secret-key', UGSMS_API_URL='https://ugsms.com/api/v2/sms/send')
    @patch('sms.gateway.requests.post', side_effect=requests.Timeout('timed out'))
    def test_ugsms_network_exception(self, _mock_post):
        res = UGSMSGateway().send('+256700000000', 'Hello')
        self.assertFalse(res['success'])
        self.assertIn('timed out', res['error'])

    def test_africastalking_empty_recipients_safe(self):
        gw = object.__new__(AfricasTalkingGateway)
        gw.sms = MagicMock()
        gw.sms.send.return_value = {'SMSMessageData': {'Recipients': []}}
        res = gw.send('+256700000000', 'Test')
        self.assertFalse(res['success'])
        self.assertIn('No recipients', res['error'])


class SMSFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='alice', email='alice@example.com', password='pw123456')
        self.balance = CreditBalance.objects.create(user=self.user, credits=5)
        self.client.force_login(self.user)

    def test_dashboard_renders_stats_and_recent_activity(self):
        SMSLog.objects.create(user=self.user, phone='+256700000001', message='Hi there', status='sent', source='web')
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Messaging Dashboard')
        self.assertContains(resp, 'Recent SMS Activity')
        self.assertContains(resp, '+256700000001')

    def test_create_campaign_checks_credits(self):
        Contact.objects.create(user=self.user, phone='+256700000001', name='A', group='VIP')
        Contact.objects.create(user=self.user, phone='+256700000002', name='B', group='VIP')
        # 2 recipients x 2 SMS parts (161 chars) = 4 credits ok; make message 321 chars -> 3 parts -> 6 credits > 5
        resp = self.client.post(reverse('create_campaign'), {
            'name': 'Big Campaign',
            'message': 'x' * 321,
            'groups': ['VIP'],
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(SMSCampaign.objects.count(), 0)

    def test_quick_send_rejects_past_schedule(self):
        past = (timezone.now() - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
        resp = self.client.post(reverse('quick_send'), {
            'recipients': '+256700000001',
            'message': 'Hello',
            'scheduled_at': past,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(SMSCampaign.objects.count(), 0)

    def test_upload_contacts_handles_bom_and_default_group(self):
        csv_bytes = '\ufeffphone,name,group\n+256700000001,John,\n+256700000002,Jane,VIP\n'.encode('utf-8')
        file_obj = SimpleUploadedFile('contacts.csv', csv_bytes, content_type='text/csv')
        resp = self.client.post(reverse('upload_contacts'), {'csv_file': file_obj, 'group': 'DefaultGrp'})
        self.assertRedirects(resp, reverse('contact_list'))
        c1 = Contact.objects.get(user=self.user, phone='+256700000001')
        c2 = Contact.objects.get(user=self.user, phone='+256700000002')
        self.assertEqual(c1.group, 'DefaultGrp')
        self.assertEqual(c2.group, 'VIP')

    @override_settings(SMS_PROVIDER='mock')
    def test_send_campaign_task_partial_failure_refunds_and_logs(self):
        campaign = SMSCampaign.objects.create(
            user=self.user,
            name='Partial Test',
            message='Hello',
            total_recipients=2,
            status='sending',
            source='web',
        )
        SMSRecipient.objects.create(campaign=campaign, phone='+256700000001')
        SMSRecipient.objects.create(campaign=campaign, phone='+256700000002')

        with patch('sms.gateway.MockGateway.send', side_effect=[
            {'success': True, 'message_id': 'm1'},
            {'success': False, 'error': 'Invalid number'},
        ]):
            send_campaign_task(campaign.id)

        campaign.refresh_from_db()
        self.balance.refresh_from_db()
        self.assertEqual(campaign.status, 'completed')
        self.assertEqual(campaign.sent_count, 1)
        self.assertEqual(campaign.failed_count, 1)
        self.assertEqual(campaign.credits_used, 1)
        self.assertEqual(self.balance.credits, 4)
        self.assertEqual(SMSLog.objects.filter(user=self.user).count(), 2)
        self.assertEqual(Transaction.objects.filter(user=self.user, transaction_type='deduction').first().credits, -1)

    @override_settings(SMS_PROVIDER='mock')
    def test_send_single_sms_task_charges_sms_parts(self):
        res = send_single_sms_task(self.user.id, '+256700000001', 'a' * 161, source='api')
        self.assertTrue(res['success'])
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.credits, 3)  # 5 - 2 parts
        log = SMSLog.objects.get(pk=res['log_id'])
        self.assertEqual(log.credits_used, 2)

    def test_contact_add_filter_and_delete(self):
        resp = self.client.post(reverse('contact_list'), {'phone': '+256700000010', 'name': 'Sam', 'group': 'VIP'})
        self.assertRedirects(resp, reverse('contact_list'))
        c = Contact.objects.get(user=self.user, phone='+256700000010')
        resp_filter = self.client.get(reverse('contact_list') + '?group=VIP&q=Sam')
        self.assertContains(resp_filter, '+256700000010')
        resp_del = self.client.post(reverse('delete_contact', args=[c.pk]))
        self.assertRedirects(resp_del, reverse('contact_list'))
        self.assertFalse(Contact.objects.filter(pk=c.pk).exists())

    def test_cancel_scheduled_sms_campaign(self):
        future = timezone.now() + timedelta(hours=2)
        c = SMSCampaign.objects.create(
            user=self.user, name='Later', message='Hi', total_recipients=1,
            scheduled_at=future, status='scheduled',
        )
        resp = self.client.post(reverse('cancel_campaign', args=[c.pk]))
        self.assertRedirects(resp, reverse('campaign_detail', args=[c.pk]))
        c.refresh_from_db()
        self.assertEqual(c.status, 'draft')
        self.assertIsNone(c.scheduled_at)
