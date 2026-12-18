from django.urls import path
from . import views

urlpatterns = [
    path('', views.email_dashboard, name='email_dashboard'),
    path('send/', views.quick_email, name='quick_email'),
    path('campaigns/', views.email_campaign_list, name='email_campaign_list'),
    path('campaigns/create/', views.create_email_campaign, name='create_email_campaign'),
    path('campaigns/<int:pk>/', views.email_campaign_detail, name='email_campaign_detail'),
    path('campaigns/<int:pk>/cancel/', views.cancel_email_campaign, name='cancel_email_campaign'),
    path('contacts/', views.email_contact_list, name='email_contact_list'),
    path('contacts/<int:pk>/delete/', views.delete_email_contact, name='delete_email_contact'),
    path('contacts/upload/', views.upload_email_contacts, name='upload_email_contacts'),
    path('domains/', views.sender_domains, name='sender_domains'),
    path('domains/<int:pk>/verify/', views.verify_sender_domain, name='verify_sender_domain'),
    path('domains/<int:pk>/delete/', views.delete_sender_domain, name='delete_sender_domain'),
    path('history/', views.email_history, name='email_history'),
]
