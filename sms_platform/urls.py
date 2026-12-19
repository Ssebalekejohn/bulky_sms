from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from billing import views as billing_views
from . import views as root_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('admin-panel/', billing_views.custom_admin_dashboard, name='admin_panel_shortcut'),
    path('accounts/', include('accounts.urls')),
    path('dashboard/', include('sms.urls')),
    path('billing/', include('billing.urls')),
    path('api/v1/', include('api.urls')),
    path('email/', include('email_app.urls')),
    path('', root_views.landing_page, name='landing'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
