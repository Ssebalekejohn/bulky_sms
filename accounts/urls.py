from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('register/', views.register, name='register'),
    path('login/', views.CustomLoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('password-reset/', views.password_reset_request, name='password_reset'),
    path('password-reset/done/', views.password_reset_done, name='password_reset_done'),
    path('password-reset/resend/', views.password_reset_resend, name='password_reset_resend'),
    path(
        'reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(template_name='accounts/password_reset_confirm.html'),
        name='password_reset_confirm',
    ),
    path(
        'reset/done/',
        auth_views.PasswordResetCompleteView.as_view(template_name='accounts/password_reset_complete.html'),
        name='password_reset_complete',
    ),
    path('resend-email/', views.resend_auth_email, name='resend_auth_email'),
    path('verify-email/<uidb64>/<token>/', views.verify_email, name='verify_email'),
    path('profile/', views.profile, name='profile'),
    path('profile/regenerate-key/', views.regenerate_api_key, name='regenerate_api_key'),
    path('apps/', views.apps_dashboard, name='apps_dashboard'),
    path('apps/<int:pk>/toggle/', views.app_toggle, name='app_toggle'),
    path('apps/<int:pk>/rotate-key/', views.app_rotate_key, name='app_rotate_key'),
    path('apps/<int:pk>/update/', views.app_update, name='app_update'),
    path('apps/<int:pk>/delete/', views.app_delete, name='app_delete'),
    path('templates/<int:pk>/delete/', views.template_delete, name='template_delete'),
]
