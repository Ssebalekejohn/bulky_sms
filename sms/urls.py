from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('send/', views.quick_send, name='quick_send'),
    path('campaigns/', views.campaign_list, name='campaign_list'),
    path('campaigns/create/', views.create_campaign, name='create_campaign'),
    path('campaigns/<int:pk>/', views.campaign_detail, name='campaign_detail'),
    path('contacts/', views.contact_list, name='contact_list'),
    path('contacts/upload/', views.upload_contacts, name='upload_contacts'),
    path('history/', views.sms_history, name='sms_history'),
]
