from django.db import models
from django.conf import settings


class EmailCampaign(models.Model):
    STATUS = [
        ('draft', 'Draft'),
        ('scheduled', 'Scheduled'),
        ('sending', 'Sending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='email_campaigns')
    name = models.CharField(max_length=100)
    subject = models.CharField(max_length=255)
    body_text = models.TextField(help_text='Plain text version')
    body_html = models.TextField(blank=True, help_text='HTML version (optional)')
    from_name = models.CharField(max_length=100, blank=True)
    from_email = models.EmailField(blank=True)
    reply_to = models.EmailField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='draft')
    scheduled_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    total_recipients = models.PositiveIntegerField(default=0)
    sent_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    credits_used = models.PositiveIntegerField(default=0)
    source = models.CharField(max_length=20, default='web', choices=[('web', 'Web'), ('api', 'API')])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.name} ({self.status})'


class EmailRecipient(models.Model):
    STATUS = [('pending', 'Pending'), ('sent', 'Sent'), ('failed', 'Failed')]

    campaign = models.ForeignKey(EmailCampaign, on_delete=models.CASCADE, related_name='recipients')
    email = models.EmailField()
    name = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    error_message = models.CharField(max_length=255, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.email} - {self.status}'


class EmailLog(models.Model):
    STATUS = [('sent', 'Sent'), ('failed', 'Failed')]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='email_logs')
    to_email = models.EmailField()
    subject = models.CharField(max_length=255)
    body_text = models.TextField()
    from_email = models.EmailField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='sent')
    error_message = models.CharField(max_length=255, blank=True)
    credits_used = models.PositiveIntegerField(default=1)
    source = models.CharField(max_length=20, default='web', choices=[('web', 'Web'), ('api', 'API')])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class EmailContact(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='email_contacts')
    name = models.CharField(max_length=100, blank=True)
    email = models.EmailField()
    group = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'email')
        ordering = ['name']

    def __str__(self):
        return f'{self.name} <{self.email}>'
