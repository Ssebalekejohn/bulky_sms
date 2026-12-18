from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import TemplateView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('dashboard/', include('sms.urls')),
    path('billing/', include('billing.urls')),
    path('api/v1/', include('api.urls')),
    path('email/', include('email_app.urls')),
    path('', TemplateView.as_view(template_name='landing.html'), name='landing'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
