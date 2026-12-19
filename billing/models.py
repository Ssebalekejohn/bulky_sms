from decimal import Decimal
from django.core.validators import MinValueValidator
from django.db import models
from django.conf import settings


class SMSPricingSettings(models.Model):
    chars_per_sms = models.PositiveIntegerField(
        default=160,
        validators=[MinValueValidator(1)],
        help_text='Number of characters that equal 1 SMS part',
    )
    default_price_per_sms = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('35.00'),
        help_text='Default price per single SMS credit',
    )
    currency = models.CharField(max_length=10, default='UGX')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'SMS Pricing Setting'
        verbose_name_plural = 'SMS Pricing Settings'

    def __str__(self):
        return f'{self.chars_per_sms} chars = 1 SMS | {self.default_price_per_sms} {self.currency}/SMS'

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                'chars_per_sms': 160,
                'default_price_per_sms': Decimal('35.00'),
                'currency': 'UGX',
            },
        )
        return obj

    @classmethod
    def get_chars_per_sms(cls):
        try:
            return max(1, int(cls.get_solo().chars_per_sms))
        except Exception:
            return 160

    @classmethod
    def calculate_sms_parts(cls, message):
        chars = cls.get_chars_per_sms()
        return max(1, (len(message or '') + chars - 1) // chars)


class CreditPackage(models.Model):
    name = models.CharField(max_length=50)
    credits = models.PositiveIntegerField()
    price_per_sms = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Rate per SMS; if set, total price = credits x price_per_sms',
    )
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['credits', 'id']

    def save(self, *args, **kwargs):
        if self.price_per_sms is not None and self.credits:
            self.price = (Decimal(self.credits) * Decimal(self.price_per_sms)).quantize(Decimal('0.01'))
        elif self.price is None:
            self.price = Decimal('0.00')
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} - {self.credits} SMS @ {self.price}'

    @property
    def price_per_credit(self):
        if not self.credits or self.price is None:
            return Decimal('0.00')
        if self.price_per_sms is not None:
            return self.price_per_sms
        return self.price / self.credits


class CreditBalance(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='balance')
    credits = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user.username}: {self.credits} credits'

    def deduct(self, amount):
        if amount <= 0:
            return
        if self.credits < amount:
            raise ValueError('Insufficient credits')
        self.credits -= amount
        self.save(update_fields=['credits', 'updated_at'])

    def add(self, amount):
        if amount <= 0:
            return
        self.credits += amount
        self.save(update_fields=['credits', 'updated_at'])


class Transaction(models.Model):
    TYPES = [('purchase', 'Purchase'), ('deduction', 'Deduction'), ('refund', 'Refund')]
    STATUS = [('pending', 'Pending'), ('completed', 'Completed'), ('failed', 'Failed')]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='transactions')
    transaction_type = models.CharField(max_length=20, choices=TYPES)
    credits = models.IntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    reference = models.CharField(max_length=100, blank=True)
    description = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user.username} - {self.transaction_type} - {self.credits} credits'
