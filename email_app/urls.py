from django.urls import path
from . import views

urlpatterns = [
    path('', views.email_dashboard, name='email_dashboard'),
    path('send/', views.quick_email, name='quick_email'),
    path('campaigns/', views.email_campaign_list, name='email_campaign_list'),
    path('campaigns/create/', views.create_email_campaign, name='create_email_campaign'),
    path('campaigns/<int:pk>/', views.email_campaign_detail, name='email_campaign_detail'),
    path('contacts/', views.email_contact_list, name='email_contact_list'),
    path('contacts/upload/', views.upload_email_contacts, name='upload_email_contacts'),
    path('history/', views.email_history, name='email_history'),
]
