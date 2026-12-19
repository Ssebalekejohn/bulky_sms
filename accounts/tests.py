from django.contrib.auth import get_user_model
from django.test import TestCase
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
