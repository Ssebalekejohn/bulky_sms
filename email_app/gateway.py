from django.core.mail import EmailMultiAlternatives
from django.conf import settings


def send_email(to_email, subject, body_text, body_html=None, from_email=None, from_name=None, reply_to=None):
    """
    Send a single email via configured SMTP backend.
    Returns dict with success bool and error message.
    """
    try:
        sender = f'{from_name} <{from_email}>' if from_name and from_email else (
            from_email or settings.DEFAULT_FROM_EMAIL
        )
        headers = {}
        if reply_to:
            headers['Reply-To'] = reply_to

        msg = EmailMultiAlternatives(
            subject=subject,
            body=body_text,
            from_email=sender,
            to=[to_email],
            headers=headers,
        )
        if body_html:
            msg.attach_alternative(body_html, 'text/html')

        msg.send()
        return {'success': True}
    except Exception as e:
        return {'success': False, 'error': str(e)}
