from django.db import models
from django.conf import settings


class CreditPackage(models.Model):
    name = models.CharField(max_length=50)
    credits = models.PositiveIntegerField()
    price = models.DecimalField(max_digits=8, decimal_places=2)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f'{self.name} - {self.credits} credits @ ${self.price}'

    @property
    def price_per_credit(self):
        if not self.credits:
            return 0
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
    amount = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    reference = models.CharField(max_length=100, blank=True)
    description = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user.username} - {self.transaction_type} - {self.credits} credits'
