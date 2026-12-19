from django.urls import path
from django.contrib.auth.views import LogoutView
from . import views

urlpatterns = [
    path('register/', views.register, name='register'),
    path('login/', views.CustomLoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('profile/', views.profile, name='profile'),
    path('profile/regenerate-key/', views.regenerate_api_key, name='regenerate_api_key'),
    path('apps/', views.apps_dashboard, name='apps_dashboard'),
    path('apps/<int:pk>/toggle/', views.app_toggle, name='app_toggle'),
    path('apps/<int:pk>/rotate-key/', views.app_rotate_key, name='app_rotate_key'),
    path('apps/<int:pk>/update/', views.app_update, name='app_update'),
    path('apps/<int:pk>/delete/', views.app_delete, name='app_delete'),
    path('templates/<int:pk>/delete/', views.template_delete, name='template_delete'),
]
