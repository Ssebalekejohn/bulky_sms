from django.shortcuts import render
from billing.models import CreditPackage, SMSPricingSettings


def landing_page(request):
    packages = list(CreditPackage.objects.filter(is_active=True)[:4])
    pricing = SMSPricingSettings.get_solo()
    return render(request, 'landing.html', {
        'packages': packages,
        'pricing': pricing,
    })
