from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from django.contrib.auth import get_user_model
from accounts.models import ProductApp

User = get_user_model()


class APIKeyAuthentication(BaseAuthentication):
    """Authenticate via X-API-Key header (supports both ProductApp keys and legacy User keys)."""

    def authenticate(self, request):
        api_key = request.headers.get('X-API-Key')
        if not api_key:
            return None

        app = ProductApp.objects.select_related('user').filter(api_key=api_key).first()
        if app is not None:
            if not app.is_active:
                raise AuthenticationFailed('App API key is paused/disabled.')
            return (app.user, app)

        try:
            user = User.objects.get(api_key=api_key)
            return (user, api_key)
        except User.DoesNotExist:
            raise AuthenticationFailed('Invalid API key')

    def authenticate_header(self, request):
        return 'X-API-Key'
