from django import template
from billing.models import CreditBalance

register = template.Library()


@register.simple_tag
def get_balance(user):
    balance, _ = CreditBalance.objects.get_or_create(user=user)
    return balance.credits
