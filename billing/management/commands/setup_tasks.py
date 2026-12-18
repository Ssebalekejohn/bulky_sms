from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask, IntervalSchedule


class Command(BaseCommand):
    help = 'Register Celery Beat periodic tasks'

    def handle(self, *args, **kwargs):
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=1,
            period=IntervalSchedule.MINUTES,
        )
        tasks = [
            ('Process Scheduled SMS Campaigns', 'sms.tasks.process_scheduled_campaigns'),
            ('Process Scheduled Email Campaigns', 'email_app.tasks.process_scheduled_email_campaigns'),
        ]
        for name, task_path in tasks:
            task, created = PeriodicTask.objects.get_or_create(
                name=name,
                defaults={
                    'interval': schedule,
                    'task': task_path,
                }
            )
            if not created:
                task.interval = schedule
                task.task = task_path
                task.save()
            status = 'Created' if created else 'Updated'
            self.stdout.write(self.style.SUCCESS(f'{status}: {name} (every 1 min)'))
