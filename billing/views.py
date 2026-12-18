from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from .models import CreditPackage, CreditBalance, Transaction


@login_required
def buy_credits(request):
    packages = CreditPackage.objects.filter(is_active=True)
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    return render(request, 'billing/buy_credits.html', {'packages': packages, 'balance': balance})


@login_required
def purchase_package(request, pk):
    package = get_object_or_404(CreditPackage, pk=pk, is_active=True)
    if request.method == 'POST':
        # In production, integrate a payment gateway (Stripe, PayPal, M-Pesa, etc.)
        # For now, simulate successful payment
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
    return render(request, 'billing/confirm_purchase.html', {'package': package})


@login_required
def transaction_history(request):
    transactions = Transaction.objects.filter(user=request.user)
    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    return render(request, 'billing/transactions.html', {'transactions': transactions, 'balance': balance})
