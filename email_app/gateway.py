from email.utils import formataddr, make_msgid, parseaddr
from django.core.mail import EmailMultiAlternatives
from django.conf import settings


def send_email(to_email, subject, body_text, body_html=None, from_email=None, from_name=None, reply_to=None):
    """
    Send a single email via configured SMTP backend.
    Returns dict with success bool and error message.
    """
    try:
        raw_from = from_email or settings.DEFAULT_FROM_EMAIL
        _, parsed_addr = parseaddr(raw_from)
        from_addr = parsed_addr or raw_from
        sender = formataddr((from_name, from_addr)) if from_name else from_addr

        headers = {}
        domain = from_addr.rsplit('@', 1)[1].strip() if '@' in from_addr else ''
        if domain:
            headers['Message-ID'] = make_msgid(domain=domain)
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
