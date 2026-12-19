from django.contrib import admin
from .models import CreditPackage, CreditBalance, Transaction, SMSPricingSettings


@admin.register(SMSPricingSettings)
class SMSPricingSettingsAdmin(admin.ModelAdmin):
    list_display = ('chars_per_sms', 'default_price_per_sms', 'currency', 'updated_at')

    def has_add_permission(self, request):
        return not SMSPricingSettings.objects.exists()


@admin.register(CreditPackage)
class CreditPackageAdmin(admin.ModelAdmin):
    list_display = ('name', 'credits', 'price_per_sms', 'price', 'is_active')
    list_editable = ('price_per_sms', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name',)


@admin.register(CreditBalance)
class CreditBalanceAdmin(admin.ModelAdmin):
    list_display = ('user', 'credits', 'updated_at')
    search_fields = ('user__username', 'user__email')


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ('user', 'transaction_type', 'credits', 'amount', 'status', 'created_at')
    list_filter = ('transaction_type', 'status')
    search_fields = ('user__username', 'description', 'reference')
