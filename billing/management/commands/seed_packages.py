from django.core.management.base import BaseCommand
from billing.models import CreditPackage


class Command(BaseCommand):
    help = 'Seed initial SMS credit packages'

    def handle(self, *args, **kwargs):
        packages = [
            {'name': 'Starter', 'credits': 100, 'price': '2.00'},
            {'name': 'Basic', 'credits': 500, 'price': '8.00'},
            {'name': 'Pro', 'credits': 1000, 'price': '14.00'},
            {'name': 'Business', 'credits': 5000, 'price': '60.00'},
        ]
        for p in packages:
            obj, created = CreditPackage.objects.get_or_create(name=p['name'], defaults=p)
            status = 'Created' if created else 'Already exists'
            self.stdout.write(f"{status}: {obj}")
        self.stdout.write(self.style.SUCCESS('Credit packages seeded!'))
