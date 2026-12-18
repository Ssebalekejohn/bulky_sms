from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from billing.models import CreditBalance
from .models import EmailCampaign, EmailRecipient, EmailContact, EmailLog
from .tasks import send_email_campaign_task

User = get_user_model()


class EmailFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='bob', email='bob@example.com', password='pw123456')
        self.balance = CreditBalance.objects.create(user=self.user, credits=2)
        self.client.force_login(self.user)

    def test_email_dashboard_renders_stats_and_recent_activity(self):
        EmailLog.objects.create(user=self.user, to_email='u@example.com', subject='Welcome', body_text='Hi', status='sent', source='web')
        resp = self.client.get(reverse('email_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Email Dashboard')
        self.assertContains(resp, 'Recent Email Activity')
        self.assertContains(resp, 'u@example.com')

    def test_create_email_campaign_checks_credits(self):
        resp = self.client.post(reverse('create_email_campaign'), {
            'name': 'Promo',
            'subject': 'Hi',
            'body_text': 'Body',
            'manual_emails': 'a@example.com\nb@example.com\nc@example.com',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(EmailCampaign.objects.count(), 0)

    def test_upload_email_contacts_skips_invalid_emails(self):
        csv_bytes = '\ufeffemail,name,group\nvalid@example.com,Valid,\nbad-email,Bad,News\n'.encode('utf-8')
        file_obj = SimpleUploadedFile('emails.csv', csv_bytes, content_type='text/csv')
        resp = self.client.post(reverse('upload_email_contacts'), {'csv_file': file_obj, 'group': 'Newsletter'})
        self.assertRedirects(resp, reverse('email_contact_list'))
        self.assertEqual(EmailContact.objects.filter(user=self.user).count(), 1)
        contact = EmailContact.objects.get(user=self.user)
        self.assertEqual(contact.group, 'Newsletter')

    def test_send_email_campaign_task_refunds_failures_and_creates_logs(self):
        campaign = EmailCampaign.objects.create(
            user=self.user,
            name='Email Blast',
            subject='Hello',
            body_text='Body',
            total_recipients=2,
            status='sending',
            source='web',
        )
        EmailRecipient.objects.create(campaign=campaign, email='a@example.com')
        EmailRecipient.objects.create(campaign=campaign, email='b@example.com')

        with patch('email_app.gateway.send_email', side_effect=[
            {'success': True},
            {'success': False, 'error': 'SMTP error'},
        ]) as mock_send:
            send_email_campaign_task(campaign.id)

        campaign.refresh_from_db()
        self.balance.refresh_from_db()
        self.assertEqual(campaign.status, 'completed')
        self.assertEqual(campaign.sent_count, 1)
        self.assertEqual(campaign.failed_count, 1)
        self.assertEqual(self.balance.credits, 1)
        self.assertEqual(EmailLog.objects.filter(user=self.user).count(), 2)
        _, kwargs = mock_send.call_args
        self.assertEqual(kwargs['from_email'], 'noreply@yourdomain.com')
        self.assertEqual(kwargs['reply_to'], 'bob@example.com')

    def test_email_contact_add_filter_and_delete(self):
        resp = self.client.post(reverse('email_contact_list'), {'email': 'sam@example.com', 'name': 'Sam', 'group': 'News'})
        self.assertRedirects(resp, reverse('email_contact_list'))
        c = EmailContact.objects.get(user=self.user, email='sam@example.com')
        resp_filter = self.client.get(reverse('email_contact_list') + '?group=News&q=Sam')
        self.assertContains(resp_filter, 'sam@example.com')
        resp_del = self.client.post(reverse('delete_email_contact', args=[c.pk]))
        self.assertRedirects(resp_del, reverse('email_contact_list'))
        self.assertFalse(EmailContact.objects.filter(pk=c.pk).exists())

    def test_cancel_scheduled_email_campaign(self):
        from datetime import timedelta
        from django.utils import timezone
        c = EmailCampaign.objects.create(
            user=self.user, name='Later', subject='Subj', body_text='Hi',
            total_recipients=1, scheduled_at=timezone.now() + timedelta(hours=2), status='scheduled',
        )
        resp = self.client.post(reverse('cancel_email_campaign', args=[c.pk]))
        self.assertRedirects(resp, reverse('email_campaign_detail', args=[c.pk]))
        c.refresh_from_db()
        self.assertEqual(c.status, 'draft')
        self.assertIsNone(c.scheduled_at)

    def test_send_email_sets_sender_domain_msgid_and_quoted_display_name(self):
        from django.core import mail
        from django.test import override_settings
        from .gateway import send_email

        with override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            res = send_email(
                to_email='user@example.com',
                subject='Hello',
                body_text='World',
                from_email='noreply@wamz.site',
                from_name='BulkSMS (wamz.site)',
                reply_to='support@wamz.site',
            )
        self.assertTrue(res['success'])
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.from_email, '"BulkSMS (wamz.site)" <noreply@wamz.site>')
        self.assertIn('@wamz.site>', msg.extra_headers['Message-ID'])
        self.assertEqual(msg.extra_headers['Reply-To'], 'support@wamz.site')
