from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django_celery_beat.models import PeriodicTask
from .models import CreditPackage, SMSPricingSettings

User = get_user_model()


class BillingTests(TestCase):
    def test_price_per_credit_calculation(self):
        pkg = CreditPackage.objects.create(name='Test', credits=100, price=Decimal('2.00'))
        self.assertEqual(pkg.price_per_credit, Decimal('0.0200'))

    def test_package_price_from_price_per_sms(self):
        pkg = CreditPackage.objects.create(
            name='Starter',
            credits=5000,
            price_per_sms=Decimal('35.00'),
        )
        self.assertEqual(pkg.price, Decimal('175000.00'))
        self.assertEqual(pkg.price_per_credit, Decimal('35.00'))

    def test_setup_tasks_registers_both_sms_and_email(self):
        call_command('setup_tasks')
        tasks = set(PeriodicTask.objects.values_list('task', flat=True))
        self.assertIn('sms.tasks.process_scheduled_campaigns', tasks)
        self.assertIn('email_app.tasks.process_scheduled_email_campaigns', tasks)

    def test_custom_admin_requires_staff_and_updates_settings_and_packages(self):
        regular = User.objects.create_user(username='client1', password='pw123456')
        self.client.force_login(regular)
        resp_forbidden = self.client.get(reverse('custom_admin_dashboard'))
        self.assertEqual(resp_forbidden.status_code, 403)

        staff = User.objects.create_user(username='admin1', password='pw123456', is_staff=True, is_superuser=True)
        self.client.force_login(staff)
        resp = self.client.get(reverse('custom_admin_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'adminTrafficBar')
        self.assertContains(resp, 'adminHealthDonut')

        resp_settings = self.client.post(reverse('custom_admin_dashboard'), {
            'action': 'update_sms_settings',
            'chars_per_sms': '140',
            'default_price_per_sms': '35',
            'currency': 'UGX',
        })
        self.assertRedirects(resp_settings, reverse('custom_admin_dashboard'))
        pricing = SMSPricingSettings.get_solo()
        self.assertEqual(pricing.chars_per_sms, 140)
        self.assertEqual(pricing.default_price_per_sms, Decimal('35.00'))

        resp_pkg = self.client.post(reverse('custom_admin_dashboard'), {
            'action': 'create_package',
            'name': 'Starter',
            'credits': '5000',
            'price_per_sms': '35',
            'is_active': 'on',
        })
        self.assertRedirects(resp_pkg, reverse('custom_admin_dashboard'))
        created = CreditPackage.objects.get(name='Starter')
        self.assertEqual(created.credits, 5000)
        self.assertEqual(created.price, Decimal('175000.00'))

    def test_dynamic_chars_per_sms_changes_sms_part_calculation(self):
        SMSPricingSettings.objects.update_or_create(pk=1, defaults={'chars_per_sms': 70})
        self.assertEqual(SMSPricingSettings.calculate_sms_parts('a' * 70), 1)
        self.assertEqual(SMSPricingSettings.calculate_sms_parts('a' * 71), 2)

    def test_client_dashboards_render_performance_charts(self):
        client_user = User.objects.create_user(username='chartuser', password='pw123456')
        self.client.force_login(client_user)
        sms_resp = self.client.get(reverse('dashboard'))
        self.assertEqual(sms_resp.status_code, 200)
        self.assertContains(sms_resp, 'clientSmsBar')
        self.assertContains(sms_resp, 'clientSmsDonut')

        email_resp = self.client.get(reverse('email_dashboard'))
        self.assertEqual(email_resp.status_code, 200)
        self.assertContains(email_resp, 'clientEmailBar')
        self.assertContains(email_resp, 'clientEmailDonut')

    def test_seed_packages_handles_duplicate_package_names(self):
        CreditPackage.objects.create(name='Starter', credits=100, price=Decimal('2.00'))
        CreditPackage.objects.create(name='Starter', credits=5000, price=Decimal('175000.00'))
        call_command('seed_packages')
        self.assertEqual(CreditPackage.objects.filter(name='Starter').count(), 2)
