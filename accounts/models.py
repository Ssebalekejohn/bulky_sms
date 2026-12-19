import hashlib
import hmac
import re
import secrets
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Sum
from django.utils import timezone
from django.utils.text import slugify


class User(AbstractUser):
    phone = models.CharField(max_length=20, blank=True)
    company = models.CharField(max_length=100, blank=True)
    sender_id = models.CharField(max_length=11, blank=True, help_text='Custom SMS sender name (max 11 chars)')
    api_key = models.CharField(max_length=64, blank=True, unique=True, null=True)
    email_verified = models.BooleanField(default=False)

    def __str__(self):
        return self.email or self.username

    def generate_api_key(self):
        self.api_key = secrets.token_hex(32)
        self.save(update_fields=['api_key'])
        return self.api_key


class ProductApp(models.Model):
    """Named product/project key sharing the owner's wallet with per-app defaults, limits & webhooks."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='product_apps')
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=80, blank=True)
    api_key = models.CharField(max_length=64, unique=True, blank=True)
    default_sender_id = models.CharField(max_length=11, blank=True, help_text='Default SMS Sender ID (max 11 chars)')
    default_from_name = models.CharField(max_length=100, blank=True)
    default_from_email = models.EmailField(blank=True)
    daily_credit_limit = models.PositiveIntegerField(
        default=0,
        help_text='Max credits this app can consume per day (0 = unlimited).',
    )
    low_credit_threshold = models.PositiveIntegerField(
        default=0,
        help_text='Fire credits.low webhook when shared balance drops to/below this (0 = off).',
    )
    webhook_url = models.URLField(blank=True)
    webhook_secret = models.CharField(max_length=64, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'slug')
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.user.username})'

    def _build_unique_slug(self):
        base = slugify(self.name) or 'app'
        candidate = base[:80]
        counter = 2
        while ProductApp.objects.filter(user=self.user, slug=candidate).exclude(pk=self.pk).exists():
            suffix = f'-{counter}'
            candidate = f'{base[:80 - len(suffix)]}{suffix}'
            counter += 1
        return candidate

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._build_unique_slug()
        if not self.api_key:
            self.api_key = secrets.token_hex(32)
        if self.webhook_url and not self.webhook_secret:
            self.webhook_secret = secrets.token_hex(24)
        super().save(*args, **kwargs)

    def rotate_api_key(self):
        self.api_key = secrets.token_hex(32)
        self.save(update_fields=['api_key'])
        return self.api_key

    def sign_payload(self, body_bytes):
        if not self.webhook_secret:
            return ''
        digest = hmac.new(self.webhook_secret.encode('utf-8'), body_bytes, hashlib.sha256).hexdigest()
        return f'sha256={digest}'

    def credits_used_today(self):
        from sms.models import SMSLog
        from email_app.models import EmailLog
        today = timezone.localdate()
        sms_used = SMSLog.objects.filter(app=self, created_at__date=today).aggregate(s=Sum('credits_used'))['s'] or 0
        email_used = EmailLog.objects.filter(app=self, created_at__date=today).aggregate(s=Sum('credits_used'))['s'] or 0
        return int(sms_used) + int(email_used)


class MessageTemplate(models.Model):
    """Reusable SMS or Email template with {{variable}} placeholders."""
    CHANNEL_CHOICES = [('sms', 'SMS'), ('email', 'Email')]
    _VAR_PATTERN = re.compile(r'\{\{\s*([a-zA-Z0-9_]+)\s*\}\}')

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='message_templates')
    app = models.ForeignKey(ProductApp, null=True, blank=True, on_delete=models.SET_NULL, related_name='templates')
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=80)
    channel = models.CharField(max_length=10, choices=CHANNEL_CHOICES, default='sms')
    subject = models.CharField(max_length=255, blank=True)
    body_text = models.TextField()
    body_html = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'channel', 'slug')
        ordering = ['channel', 'name']

    def __str__(self):
        return f'{self.slug} [{self.channel}]'

    def _substitute(self, text, variables):
        if not text:
            return ''
        mapping = variables or {}
        return self._VAR_PATTERN.sub(lambda m: str(mapping.get(m.group(1), m.group(0))), text)

    def render(self, variables=None):
        return {
            'subject': self._substitute(self.subject, variables),
            'body_text': self._substitute(self.body_text, variables),
            'body_html': self._substitute(self.body_html, variables),
        }
