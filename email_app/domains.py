import base64
import re
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import dns.exception
import dns.resolver


DOMAIN_RE = re.compile(
    r'^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$'
)


def normalize_domain(raw: str) -> str:
    """Normalize and validate a bare domain name (e.g. 'example.com')."""
    value = (raw or '').strip().lower()
    if '://' in value:
        value = value.split('://', 1)[1]
    value = value.split('/', 1)[0].split(':', 1)[0].strip('.')
    if '@' in value:
        value = value.rsplit('@', 1)[1]
    if not value or not DOMAIN_RE.match(value):
        raise ValidationError('Enter a valid domain name such as example.com.')
    return value


def expected_spf_include() -> str:
    """Return the platform sending domain used in customer SPF include directives."""
    configured = getattr(settings, 'EMAIL_SPF_INCLUDE', '') or ''
    if configured:
        return configured.strip().lower()
    default_from = getattr(settings, 'DEFAULT_FROM_EMAIL', '') or ''
    if '@' in default_from:
        dom = default_from.rsplit('@', 1)[1].strip().lower()
        if dom and dom != 'yourdomain.com':
            return dom
    return 'wamz.site'


def spf_record_value() -> str:
    return f'v=spf1 include:{expected_spf_include()} ~all'


def generate_dkim_keypair():
    """Generate a 2048-bit RSA DKIM keypair and DNS TXT string."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode('ascii')

    public_der = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    pub_b64 = base64.b64encode(public_der).decode('ascii')
    public_txt = f'v=DKIM1; h=sha256; k=rsa; p={pub_b64}'
    return private_pem, public_txt


def extract_dkim_pubkey_b64(txt_value: str) -> str:
    """Extract base64 p= key material from a DKIM TXT record."""
    compact = ''.join((txt_value or '').split())
    match = re.search(r'(?:^|;)p=([A-Za-z0-9+/=]+)', compact)
    return match.group(1) if match else ''


def _lookup_txt_records(qname: str, resolver=None):
    res = resolver or dns.resolver.Resolver()
    res.lifetime = 8.0
    answers = res.resolve(qname, 'TXT')
    records = []
    for rdata in answers:
        chunks = []
        for s in getattr(rdata, 'strings', []):
            chunks.append(s.decode('utf-8', errors='ignore') if isinstance(s, bytes) else str(s))
        records.append(''.join(chunks) if chunks else rdata.to_text().strip('"'))
    return records


def verify_domain_dns(sender_domain, resolver=None):
    """
    Verify customer's SPF include and DKIM TXT DNS records, updating model fields.
    Returns (is_verified, details_dict).
    """
    spf_include = expected_spf_include()
    expected_pub = extract_dkim_pubkey_b64(sender_domain.dkim_public_key_txt)
    errors = []
    spf_ok = False
    dkim_ok = False

    # 1. Check SPF TXT on root domain
    try:
        root_txts = _lookup_txt_records(sender_domain.domain, resolver=resolver)
        for rec in root_txts:
            low = rec.lower()
            if low.startswith('v=spf1') and (
                f'include:{spf_include}' in low or f'domain:{spf_include}' in low
            ):
                spf_ok = True
                break
        if not spf_ok:
            errors.append(f'SPF record missing include:{spf_include} on {sender_domain.domain}')
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers, dns.exception.Timeout) as exc:
        errors.append(f'SPF lookup failed ({type(exc).__name__})')

    # 2. Check DKIM TXT on <selector>._domainkey.<domain>
    try:
        dkim_txts = _lookup_txt_records(sender_domain.dkim_fqdn, resolver=resolver)
        for rec in dkim_txts:
            found_pub = extract_dkim_pubkey_b64(rec)
            if expected_pub and found_pub and found_pub == expected_pub:
                dkim_ok = True
                break
        if not dkim_ok:
            errors.append(f'DKIM key mismatch or missing on {sender_domain.dkim_fqdn}')
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers, dns.exception.Timeout) as exc:
        errors.append(f'DKIM lookup failed ({type(exc).__name__})')

    sender_domain.spf_verified = spf_ok
    sender_domain.dkim_verified = dkim_ok
    sender_domain.is_verified = spf_ok and dkim_ok
    sender_domain.last_checked_at = timezone.now()
    sender_domain.last_error = '; '.join(errors)[:255]
    sender_domain.save(update_fields=[
        'spf_verified', 'dkim_verified', 'is_verified', 'last_checked_at', 'last_error'
    ])
    return sender_domain.is_verified, {
        'spf_verified': spf_ok,
        'dkim_verified': dkim_ok,
        'is_verified': sender_domain.is_verified,
        'errors': errors,
    }
