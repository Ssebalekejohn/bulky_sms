from decimal import Decimal
from django.core.management import call_command
from django.test import TestCase
from django_celery_beat.models import PeriodicTask
from .models import CreditPackage


class BillingTests(TestCase):
    def test_price_per_credit_calculation(self):
        pkg = CreditPackage.objects.create(name='Test', credits=100, price=Decimal('2.00'))
        self.assertEqual(pkg.price_per_credit, Decimal('0.0200'))

    def test_setup_tasks_registers_both_sms_and_email(self):
        call_command('setup_tasks')
        tasks = set(PeriodicTask.objects.values_list('task', flat=True))
        self.assertIn('sms.tasks.process_scheduled_campaigns', tasks)
        self.assertIn('email_app.tasks.process_scheduled_email_campaigns', tasks)
