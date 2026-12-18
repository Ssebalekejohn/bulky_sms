import requests
from django.conf import settings


def get_gateway():
    provider = (settings.SMS_PROVIDER or 'mock').lower()
    if provider == 'ugsms':
        return UGSMSGateway()
    elif provider == 'africastalking':
        return AfricasTalkingGateway()
    elif provider == 'twilio':
        return TwilioGateway()
    return MockGateway()


class UGSMSGateway:
    """UGSMS REST API v2 gateway."""

    def __init__(self):
        self.api_url = settings.UGSMS_API_URL
        self.api_key = settings.UGSMS_API_KEY
        self.default_sender_id = settings.UGSMS_SENDER_ID
        self.timeout = settings.UGSMS_TIMEOUT

    @staticmethod
    def format_phone(phone):
        """UGSMS accepts 07XXXXXXXX or +256XXXXXXXXX; normalize +256/256 to 07XXXXXXXX."""
        phone = (phone or '').strip()
        if phone.startswith('+256'):
            return '0' + phone[4:]
        if phone.startswith('256') and len(phone) == 12:
            return '0' + phone[3:]
        return phone

    def send(self, phone, message, sender_id=None):
        if not self.api_key or self.api_key == 'your-ugsms-api-key':
            return {'success': False, 'error': 'UGSMS_API_KEY is not configured'}
        if not self.api_url:
            return {'success': False, 'error': 'UGSMS_API_URL is not configured'}

        headers = {
            'X-API-Key': self.api_key,
            'Content-Type': 'application/json',
            'Accept': 'application/json',
        }
        payload = {
            'numbers': self.format_phone(phone),
            'message_body': message,
        }
        resolved_sender = sender_id or self.default_sender_id
        if resolved_sender:
            payload['sender_id'] = resolved_sender

        try:
            response = requests.post(
                self.api_url,
                json=payload,
                headers=headers,
                timeout=self.timeout,
            )
            try:
                data = response.json()
            except ValueError:
                data = {}

            if not response.ok or not isinstance(data, dict) or not data.get('success'):
                error_msg = (
                    (data.get('message') or data.get('error') or data.get('details') if isinstance(data, dict) else '')
                    or response.text[:200]
                    or f'HTTP {response.status_code}'
                )
                return {'success': False, 'error': str(error_msg)}

            nested = data.get('data') or {}
            if not isinstance(nested, dict):
                nested = {}
            message_id = (
                data.get('message_id')
                or data.get('id')
                or nested.get('message_id')
                or nested.get('id')
                or ''
            )
            return {'success': True, 'message_id': str(message_id)}
        except requests.RequestException as e:
            return {'success': False, 'error': str(e)}


class AfricasTalkingGateway:
    def __init__(self):
        import africastalking
        africastalking.initialize(settings.AT_USERNAME, settings.AT_API_KEY)
        self.sms = africastalking.SMS

    def send(self, phone, message, sender_id=None):
        try:
            response = self.sms.send(message, [phone], sender_id=sender_id or None)
            recipients = response.get('SMSMessageData', {}).get('Recipients', [])
            if not recipients:
                return {'success': False, 'error': 'No recipients returned by gateway'}
            first = recipients[0]
            if first.get('statusCode') in (100, 101, 102):
                return {'success': True, 'message_id': first.get('messageId', '')}
            return {'success': False, 'error': first.get('status', 'Unknown error')}
        except Exception as e:
            return {'success': False, 'error': str(e)}


class TwilioGateway:
    def __init__(self):
        from twilio.rest import Client
        self.client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        self.from_number = settings.TWILIO_FROM_NUMBER

    def send(self, phone, message, sender_id=None):
        try:
            msg = self.client.messages.create(body=message, from_=self.from_number, to=phone)
            return {'success': True, 'message_id': msg.sid}
        except Exception as e:
            return {'success': False, 'error': str(e)}


class MockGateway:
    """For development/testing without a real SMS provider"""
    def send(self, phone, message, sender_id=None):
        print(f'[MOCK SMS] To: {phone} | Message: {message[:50]}...')
        return {'success': True, 'message_id': f'mock_{phone}_{id(message)}'}
