from django.urls import path
from . import views

urlpatterns = [
    path('', views.buy_credits, name='buy_credits'),
    path('purchase/<int:pk>/', views.purchase_package, name='purchase_package'),
    path('transactions/', views.transaction_history, name='transactions'),
    path('admin-panel/', views.custom_admin_dashboard, name='custom_admin_dashboard'),
]
