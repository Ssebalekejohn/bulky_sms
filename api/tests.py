from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from billing.models import CreditBalance
from sms.models import Contact, SMSLog
from email_app.models import EmailContact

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
