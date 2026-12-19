from decimal import Decimal, InvalidOperation
from django.contrib.auth import get_user_model
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponseForbidden
from .analytics import build_system_admin_analytics
from .models import CreditPackage, CreditBalance, Transaction, SMSPricingSettings


@login_required
def buy_credits(request):
    packages = CreditPackage.objects.filter(is_active=True)
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    pricing = SMSPricingSettings.get_solo()
    return render(request, 'billing/buy_credits.html', {
        'packages': packages,
        'balance': balance,
        'pricing': pricing,
    })


@login_required
def purchase_package(request, pk):
    package = get_object_or_404(CreditPackage, pk=pk, is_active=True)
    pricing = SMSPricingSettings.get_solo()
    if request.method == 'POST':
        with transaction.atomic():
            balance, _ = CreditBalance.objects.get_or_create(user=request.user)
            balance.add(package.credits)
            Transaction.objects.create(
                user=request.user,
                transaction_type='purchase',
                credits=package.credits,
                amount=package.price,
                status='completed',
                description=f'Purchased {package.name} package',
            )
        messages.success(request, f'{package.credits} credits added to your account!')
        return redirect('dashboard')
    return render(request, 'billing/confirm_purchase.html', {'package': package, 'pricing': pricing})


@login_required
def transaction_history(request):
    transactions = Transaction.objects.filter(user=request.user)
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    pricing = SMSPricingSettings.get_solo()
    return render(request, 'billing/transactions.html', {
        'transactions': transactions,
        'balance': balance,
        'pricing': pricing,
    })


@login_required
def custom_admin_dashboard(request):
    if not request.user.is_staff:
        return HttpResponseForbidden('Staff access required.')

    from sms.models import SMSCampaign
    from email_app.models import EmailCampaign

    pricing = SMSPricingSettings.get_solo()

    if request.method == 'POST':
        action = request.POST.get('action', '').strip()

        if action == 'update_sms_settings':
            try:
                chars = int(request.POST.get('chars_per_sms', pricing.chars_per_sms))
                rate = Decimal(str(request.POST.get('default_price_per_sms', pricing.default_price_per_sms)).strip())
                currency = (request.POST.get('currency') or pricing.currency).strip().upper()[:10]
                if chars < 1 or rate < 0 or not currency:
                    raise ValueError('Invalid values')
                pricing.chars_per_sms = chars
                pricing.default_price_per_sms = rate
                pricing.currency = currency
                pricing.save()
                messages.success(
                    request,
                    f'SMS settings updated: {chars} chars = 1 SMS, default {rate} {currency}/SMS.',
                )
            except (ValueError, InvalidOperation):
                messages.error(request, 'Enter valid positive numbers for character length and price per SMS.')
            return redirect('custom_admin_dashboard')

        if action == 'create_package':
            try:
                name = (request.POST.get('name') or '').strip()
                credits_val = int(request.POST.get('credits', 0))
                rate = Decimal(str(request.POST.get('price_per_sms', pricing.default_price_per_sms)).strip())
                if not name or credits_val < 1 or rate < 0:
                    raise ValueError('Invalid package fields')
                pkg = CreditPackage.objects.create(
                    name=name,
                    credits=credits_val,
                    price_per_sms=rate,
                    is_active=request.POST.get('is_active') == 'on',
                )
                messages.success(
                    request,
                    f'Package "{pkg.name}" created: {pkg.credits} SMS @ {pkg.price_per_sms} {pricing.currency}/SMS = {pkg.price} {pricing.currency}.',
                )
            except (ValueError, InvalidOperation):
                messages.error(request, 'Provide valid package name, SMS count (>= 1), and price per SMS.')
            return redirect('custom_admin_dashboard')

        if action == 'update_package':
            pkg = get_object_or_404(CreditPackage, pk=request.POST.get('package_id'))
            try:
                name = (request.POST.get('name') or '').strip()
                credits_val = int(request.POST.get('credits', pkg.credits))
                rate = Decimal(str(request.POST.get('price_per_sms', pkg.price_per_credit)).strip())
                if not name or credits_val < 1 or rate < 0:
                    raise ValueError('Invalid package values')
                pkg.name = name
                pkg.credits = credits_val
                pkg.price_per_sms = rate
                pkg.is_active = request.POST.get('is_active') == 'on'
                pkg.save()
                messages.success(request, f'Updated package "{pkg.name}" ({pkg.credits} SMS @ {pkg.price_per_sms}/SMS = {pkg.price} {pricing.currency}).')
            except (ValueError, InvalidOperation):
                messages.error(request, 'Invalid package values.')
            return redirect('custom_admin_dashboard')

        if action == 'delete_package':
            pkg = get_object_or_404(CreditPackage, pk=request.POST.get('package_id'))
            pkg_name = pkg.name
            pkg.delete()
            messages.success(request, f'Deleted package "{pkg_name}".')
            return redirect('custom_admin_dashboard')

        if action == 'adjust_credits':
            User = get_user_model()
            target_user = get_object_or_404(User, pk=request.POST.get('user_id'))
            try:
                delta = int(request.POST.get('credits_delta', 0))
                if delta == 0:
                    raise ValueError('Zero delta')
                with transaction.atomic():
                    bal, _ = CreditBalance.objects.select_for_update().get_or_create(user=target_user)
                    if delta > 0:
                        bal.add(delta)
                        tx_type = 'purchase'
                    else:
                        if bal.credits < abs(delta):
                            messages.error(request, f'{target_user.username} only has {bal.credits} credits.')
                            return redirect('custom_admin_dashboard')
                        bal.deduct(abs(delta))
                        tx_type = 'deduction'
                    Transaction.objects.create(
                        user=target_user,
                        transaction_type=tx_type,
                        credits=delta,
                        status='completed',
                        description=f'Admin adjustment by {request.user.username}',
                    )
                messages.success(request, f'Updated {target_user.username} credits by {delta:+d}.')
            except (ValueError, TypeError):
                messages.error(request, 'Enter a valid non-zero credit adjustment.')
            return redirect('custom_admin_dashboard')

    metrics, charts = build_system_admin_analytics()
    packages = CreditPackage.objects.all()
    User = get_user_model()
    clients = (
        User.objects.select_related('balance')
        .order_by('-date_joined')[:20]
    )
    recent_sms_campaigns = SMSCampaign.objects.select_related('user').all()[:8]
    recent_email_campaigns = EmailCampaign.objects.select_related('user').all()[:8]

    return render(request, 'billing/custom_admin.html', {
        'pricing': pricing,
        'metrics': metrics,
        'charts': charts,
        'packages': packages,
        'clients': clients,
        'recent_sms_campaigns': recent_sms_campaigns,
        'recent_email_campaigns': recent_email_campaigns,
    })
