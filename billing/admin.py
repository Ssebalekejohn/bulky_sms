from django.contrib import admin
from .models import CreditPackage, CreditBalance, Transaction


@admin.register(CreditPackage)
class CreditPackageAdmin(admin.ModelAdmin):
    list_display = ('name', 'credits', 'price', 'is_active')


@admin.register(CreditBalance)
class CreditBalanceAdmin(admin.ModelAdmin):
    list_display = ('user', 'credits', 'updated_at')


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ('user', 'transaction_type', 'credits', 'amount', 'status', 'created_at')
    list_filter = ('transaction_type', 'status')
