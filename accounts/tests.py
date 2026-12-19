import re
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from accounts.models import ProductApp, MessageTemplate

User = get_user_model()


class LandingAndAuthTests(TestCase):
    def test_landing_page_renders(self):
        resp = self.client.get(reverse('landing'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Your messages matter.')
        self.assertContains(resp, 'Bulk Email')
        self.assertContains(resp, 'hero-phone-ui')

    def test_login_and_register_render(self):
        self.assertEqual(self.client.get(reverse('login')).status_code, 200)
        self.assertEqual(self.client.get(reverse('register')).status_code, 200)

    def test_invalid_login_displays_non_field_error(self):
        resp = self.client.post(reverse('login'), {'username': 'nobody', 'password': 'wrong'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Please enter a correct username and password')

    def test_register_creates_user_and_redirects(self):
        resp = self.client.post(reverse('register'), {
            'username': 'newuser99',
            'email': 'newuser99@example.com',
            'phone': '+256700000099',
            'company': 'Acme UG',
            'password1': 'Str0ngPass!99',
            'password2': 'Str0ngPass!99',
        })
        self.assertRedirects(resp, reverse('dashboard'))

    def test_apps_dashboard_create_toggle_rotate_and_template(self):
        user = User.objects.create_user(username='vicotech', email='v@vicotech.ug', password='pw123456')
        self.client.force_login(user)

        resp = self.client.get(reverse('apps_dashboard'))
        self.assertEqual(resp.status_code, 200)

        c_resp = self.client.post(reverse('apps_dashboard'), {
            'action': 'create_app',
            'name': 'costfly.online',
            'default_sender_id': 'Costfly',
            'default_from_email': 'noreply@costfly.online',
            'daily_credit_limit': 500,
            'low_credit_threshold': 50,
        })
        self.assertRedirects(c_resp, reverse('apps_dashboard'))
        app = ProductApp.objects.get(user=user, slug='costflyonline')
        old_key = app.api_key

        t_resp = self.client.post(reverse('apps_dashboard'), {
            'action': 'create_template',
            'name': 'Welcome',
            'slug': 'welcome-msg',
            'channel': 'email',
            'app': app.id,
            'subject': 'Welcome to {{brand}}',
            'body_text': 'Hi {{name}}!',
        })
        self.assertRedirects(t_resp, reverse('apps_dashboard'))
        self.assertTrue(MessageTemplate.objects.filter(user=user, slug='welcome-msg', channel='email').exists())

        self.client.post(reverse('app_toggle', args=[app.id]))
        app.refresh_from_db()
        self.assertFalse(app.is_active)

        self.client.post(reverse('app_rotate_key', args=[app.id]))
        app.refresh_from_db()
        self.assertNotEqual(app.api_key, old_key)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', DEFAULT_FROM_EMAIL='noreply@wamz.site')
    def test_forgot_password_and_resend_reset_email(self):
        user = User.objects.create_user(username='resetuser', email='reset@example.com', password='OldPassword123!')
        login_page = self.client.get(reverse('login'))
        self.assertContains(login_page, reverse('password_reset'))
        self.assertContains(login_page, reverse('resend_auth_email'))

        resp = self.client.post(reverse('password_reset'), {'identifier': 'reset@example.com'})
        self.assertRedirects(resp, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('reset', mail.outbox[0].subject.lower())

        resend_resp = self.client.post(reverse('password_reset_resend'))
        self.assertRedirects(resend_resp, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 2)

        match = re.search(r'/accounts/reset/[^/\s]+/[^/\s]+/', mail.outbox[1].body)
        self.assertIsNotNone(match)
        confirm_url = match.group(0)
        c_get = self.client.get(confirm_url, follow=True)
        self.assertEqual(c_get.status_code, 200)
        # PasswordResetConfirmView redirects to /accounts/reset/<uid>/set-password/
        set_url = c_get.redirect_chain[-1][0]
        c_post = self.client.post(set_url, {
            'new_password1': 'NewStrongPass99!',
            'new_password2': 'NewStrongPass99!',
        })
        self.assertRedirects(c_post, reverse('password_reset_complete'))
        user.refresh_from_db()
        self.assertTrue(user.check_password('NewStrongPass99!'))

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', DEFAULT_FROM_EMAIL='noreply@wamz.site')
    def test_resend_verification_email_and_verify_link(self):
        reg_resp = self.client.post(reverse('register'), {
            'username': 'verifyme',
            'email': 'verifyme@example.com',
            'phone': '+256700000088',
            'company': 'Vicotech',
            'password1': 'Str0ngPass!88',
            'password2': 'Str0ngPass!88',
        })
        self.assertRedirects(reg_resp, reverse('dashboard'))
        user = User.objects.get(username='verifyme')
        self.assertFalse(user.email_verified)
        self.assertEqual(len(mail.outbox), 1)

        self.client.logout()
        resend_resp = self.client.post(reverse('resend_auth_email'), {
            'identifier': 'verifyme@example.com',
            'email_type': 'verify',
        })
        self.assertEqual(resend_resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 2)

        match = re.search(r'/accounts/verify-email/[^/\s]+/[^/\s]+/', mail.outbox[1].body)
        self.assertIsNotNone(match)
        v_resp = self.client.get(match.group(0))
        self.assertRedirects(v_resp, reverse('login'))
        user.refresh_from_db()
        self.assertTrue(user.email_verified)
