from django.urls import path
from . import views

urlpatterns = [
    # SMS
    path('sms/send/', views.SendSMSView.as_view(), name='api_send_sms'),
    path('sms/campaigns/', views.CampaignListView.as_view(), name='api_campaign_list'),
    path('sms/campaigns/<int:pk>/', views.CampaignDetailView.as_view(), name='api_campaign_detail'),
    path('sms/logs/', views.SMSLogListView.as_view(), name='api_sms_logs'),
    path('contacts/', views.ContactListCreateView.as_view(), name='api_contacts'),
    path('contacts/<int:pk>/', views.ContactDetailView.as_view(), name='api_contact_detail'),
    # Email
    path('email/send/', views.SendEmailView.as_view(), name='api_send_email'),
    path('email/campaigns/', views.EmailCampaignListView.as_view(), name='api_email_campaign_list'),
    path('email/campaigns/<int:pk>/', views.EmailCampaignDetailView.as_view(), name='api_email_campaign_detail'),
    path('email/contacts/', views.EmailContactListCreateView.as_view(), name='api_email_contacts'),
    path('email/contacts/<int:pk>/', views.EmailContactDetailView.as_view(), name='api_email_contact_detail'),
    path('email/logs/', views.EmailLogListView.as_view(), name='api_email_logs'),
    path('email/domains/', views.SenderDomainListCreateView.as_view(), name='api_email_domains'),
    path('email/domains/<int:pk>/', views.SenderDomainDetailView.as_view(), name='api_email_domain_detail'),
    path('email/domains/<int:pk>/verify/', views.VerifySenderDomainView.as_view(), name='api_email_domain_verify'),
    # Billing & Multi-App
    path('billing/balance/', views.CreditBalanceView.as_view(), name='api_balance'),
    path('billing/transactions/', views.TransactionListView.as_view(), name='api_transactions'),
    path('apps/', views.AppStatsView.as_view(), name='api_apps'),
    path('templates/', views.MessageTemplateListView.as_view(), name='api_templates'),
]
