from email.utils import formataddr, make_msgid, parseaddr
import dkim
from django.core.mail import EmailMultiAlternatives
from django.conf import settings


class _SignedMIMEWrapper:
    """MIME wrapper preserving exact DKIM-signed bytes during SMTP serialization."""

    def __init__(self, inner_msg, signed_bytes):
        self._inner = inner_msg
        self._signed_bytes = signed_bytes

    def as_bytes(self, unixfrom=False, linesep='\n'):
        if linesep == '\n':
            return self._signed_bytes.replace(b'\r\n', b'\n')
        return self._signed_bytes

    def as_string(self, unixfrom=False, maxheaderlen=None, linesep='\n'):
        return self.as_bytes(unixfrom=unixfrom, linesep=linesep).decode('utf-8', errors='replace')

    def __getitem__(self, name):
        if name.lower() == 'dkim-signature':
            first = self._signed_bytes.split(b'\r\n\r\n', 1)[0].decode('ascii', errors='ignore')
            if first.lower().startswith('dkim-signature:'):
                return first.split(':', 1)[1].strip()
        return self._inner[name]

    def __contains__(self, name):
        return name.lower() == 'dkim-signature' or (name in self._inner)

    def get(self, name, failobj=None):
        try:
            val = self[name]
            return val if val is not None else failobj
        except KeyError:
            return failobj

    def get_all(self, name, failobj=None):
        if name.lower() == 'dkim-signature':
            val = self['DKIM-Signature']
            return [val] if val else (failobj or [])
        return self._inner.get_all(name, failobj)

    def __getattr__(self, item):
        return getattr(self._inner, item)


class _SignedEmailMessage(EmailMultiAlternatives):
    """EmailMultiAlternatives subclass that emits exact DKIM-signed bytes."""

    def __init__(self, *args, dkim_domain=None, dkim_selector='wamz', dkim_private_key=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._dkim_domain = dkim_domain
        self._dkim_selector = dkim_selector or 'wamz'
        self._dkim_private_key = dkim_private_key
        self._cached_signed_wrapper = None

    def message(self):
        if self._cached_signed_wrapper is not None:
            return self._cached_signed_wrapper

        base_mime = super().message()
        if not (self._dkim_domain and self._dkim_private_key):
            return base_mime

        raw_bytes = base_mime.as_bytes(linesep='\r\n')
        include_headers = [
            b'from', b'to', b'subject', b'date',
            b'message-id', b'mime-version', b'content-type',
        ]
        if any(k.lower() == 'reply-to' for k in self.extra_headers):
            include_headers.append(b'reply-to')

        sig_line = dkim.sign(
            message=raw_bytes,
            selector=self._dkim_selector.encode('ascii'),
            domain=self._dkim_domain.encode('ascii'),
            privkey=self._dkim_private_key.encode('ascii'),
            canonicalize=(b'relaxed', b'relaxed'),
            include_headers=include_headers,
        )
        self._cached_signed_wrapper = _SignedMIMEWrapper(base_mime, sig_line + raw_bytes)
        return self._cached_signed_wrapper


def send_email(
    to_email,
    subject,
    body_text,
    body_html=None,
    from_email=None,
    from_name=None,
    reply_to=None,
    dkim_domain=None,
    dkim_selector=None,
    dkim_private_key=None,
):
    """
    Send a single email via configured SMTP backend, signing with per-domain DKIM when provided.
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

        msg = _SignedEmailMessage(
            subject=subject,
            body=body_text,
            from_email=sender,
            to=[to_email],
            headers=headers,
            dkim_domain=dkim_domain,
            dkim_selector=dkim_selector,
            dkim_private_key=dkim_private_key,
        )
        if body_html:
            msg.attach_alternative(body_html, 'text/html')

        msg.send()
        return {'success': True}
    except Exception as e:
        return {'success': False, 'error': str(e)}
