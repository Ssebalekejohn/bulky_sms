from django.test import TestCase
from django.urls import reverse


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
