from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    phone = models.CharField(max_length=20, blank=True)
    company = models.CharField(max_length=100, blank=True)
    sender_id = models.CharField(max_length=11, blank=True, help_text='Custom SMS sender name (max 11 chars)')
    api_key = models.CharField(max_length=64, blank=True, unique=True, null=True)

    def __str__(self):
        return self.email or self.username

    def generate_api_key(self):
        import secrets
        self.api_key = secrets.token_hex(32)
        self.save(update_fields=['api_key'])
        return self.api_key
