from django.utils import timezone
from rest_framework import serializers
from accounts.models import ProductApp, MessageTemplate
from sms.models import SMSCampaign, SMSRecipient, Contact, SMSLog
from email_app.domains import normalize_domain
from email_app.models import EmailCampaign, EmailRecipient, EmailContact, EmailLog, SenderDomain
from billing.models import CreditBalance, Transaction


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = ('id', 'name', 'phone', 'group', 'created_at')
        read_only_fields = ('id', 'created_at')

    def validate_phone(self, value):
        phone = value.strip()
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            qs = Contact.objects.filter(user=request.user, phone=phone)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError('Contact with this phone number already exists.')
        return phone


class SMSRecipientSerializer(serializers.ModelSerializer):
    class Meta:
        model = SMSRecipient
        fields = ('phone', 'name', 'status', 'message_id', 'sent_at')


class SMSCampaignSerializer(serializers.ModelSerializer):
    recipients_detail = SMSRecipientSerializer(source='recipients', many=True, read_only=True)

    class Meta:
        model = SMSCampaign
        fields = ('id', 'name', 'message', 'sender_id', 'status', 'scheduled_at',
                  'total_recipients', 'sent_count', 'failed_count', 'credits_used',
                  'created_at', 'recipients_detail')
        read_only_fields = ('id', 'status', 'sent_count', 'failed_count', 'credits_used', 'created_at')


class SendSMSSerializer(serializers.Serializer):
    to = serializers.ListField(child=serializers.CharField(), min_length=1)
    message = serializers.CharField(max_length=1600, required=False, allow_blank=True)
    template = serializers.CharField(max_length=80, required=False, allow_blank=True)
    variables = serializers.DictField(required=False, default=dict)
    sender_id = serializers.CharField(max_length=11, required=False, allow_blank=True)
    scheduled_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate_to(self, value):
        phones = list(dict.fromkeys(p.strip() for p in value if p and p.strip()))
        if not phones:
            raise serializers.ValidationError('At least one non-empty phone number is required.')
        return phones

    def validate_scheduled_at(self, value):
        if value and value <= timezone.now():
            raise serializers.ValidationError('scheduled_at must be in the future.')
        return value

    def validate(self, attrs):
        if not (attrs.get('message') or '').strip() and not (attrs.get('template') or '').strip():
            raise serializers.ValidationError('Provide either "message" or a "template" slug.')
        return attrs


class SMSLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = SMSLog
        fields = ('id', 'phone', 'message', 'sender_id', 'status', 'message_id', 'credits_used', 'source', 'created_at')


class CreditBalanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditBalance
        fields = ('credits', 'updated_at')


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = ('id', 'transaction_type', 'credits', 'amount', 'status', 'description', 'created_at')


# Email serializers
class SendEmailSerializer(serializers.Serializer):
    to = serializers.ListField(child=serializers.EmailField(), min_length=1)
    subject = serializers.CharField(max_length=255, required=False, allow_blank=True)
    body_text = serializers.CharField(required=False, allow_blank=True)
    body_html = serializers.CharField(required=False, allow_blank=True)
    template = serializers.CharField(max_length=80, required=False, allow_blank=True)
    variables = serializers.DictField(required=False, default=dict)
    from_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    from_email = serializers.EmailField(required=False, allow_blank=True)
    reply_to = serializers.EmailField(required=False, allow_blank=True)
    scheduled_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate_to(self, value):
        return list(dict.fromkeys(e.strip() for e in value if e and e.strip()))

    def validate_scheduled_at(self, value):
        if value and value <= timezone.now():
            raise serializers.ValidationError('scheduled_at must be in the future.')
        return value

    def validate(self, attrs):
        has_template = bool((attrs.get('template') or '').strip())
        if not has_template and (not (attrs.get('subject') or '').strip() or not (attrs.get('body_text') or '').strip()):
            raise serializers.ValidationError('Provide "subject" and "body_text", or a "template" slug.')
        return attrs


class EmailRecipientSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmailRecipient
        fields = ('email', 'name', 'status', 'sent_at')


class EmailCampaignSerializer(serializers.ModelSerializer):
    recipients_detail = EmailRecipientSerializer(source='recipients', many=True, read_only=True)

    class Meta:
        model = EmailCampaign
        fields = ('id', 'name', 'subject', 'status', 'scheduled_at', 'total_recipients',
                  'sent_count', 'failed_count', 'credits_used', 'created_at', 'recipients_detail')
        read_only_fields = ('id', 'status', 'sent_count', 'failed_count', 'credits_used', 'created_at')


class EmailContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmailContact
        fields = ('id', 'name', 'email', 'group', 'created_at')
        read_only_fields = ('id', 'created_at')

    def validate_email(self, value):
        email = value.strip()
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            qs = EmailContact.objects.filter(user=request.user, email=email)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError('Contact with this email already exists.')
        return email


class EmailLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmailLog
        fields = ('id', 'to_email', 'subject', 'status', 'credits_used', 'source', 'created_at')


class SenderDomainSerializer(serializers.ModelSerializer):
    dkim_host = serializers.ReadOnlyField()
    dkim_fqdn = serializers.ReadOnlyField()
    expected_spf = serializers.ReadOnlyField()

    class Meta:
        model = SenderDomain
        fields = (
            'id', 'domain', 'dkim_selector', 'dkim_host', 'dkim_fqdn',
            'dkim_public_key_txt', 'expected_spf', 'spf_verified',
            'dkim_verified', 'is_verified', 'last_checked_at', 'last_error', 'created_at',
        )
        read_only_fields = (
            'id', 'dkim_selector', 'dkim_host', 'dkim_fqdn', 'dkim_public_key_txt',
            'expected_spf', 'spf_verified', 'dkim_verified', 'is_verified',
            'last_checked_at', 'last_error', 'created_at',
        )

    def validate_domain(self, value):
        try:
            domain = normalize_domain(value)
        except Exception as exc:
            raise serializers.ValidationError(getattr(exc, 'message', str(exc)))
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            if SenderDomain.objects.filter(user=request.user, domain=domain).exists():
                raise serializers.ValidationError('Domain already exists on your account.')
            if SenderDomain.objects.filter(domain=domain, is_verified=True).exclude(user=request.user).exists():
                raise serializers.ValidationError('This domain is already verified by another account.')
        return domain


class MessageTemplateSerializer(serializers.ModelSerializer):
    app_slug = serializers.CharField(source='app.slug', read_only=True, default=None)

    class Meta:
        model = MessageTemplate
        fields = ('id', 'name', 'slug', 'channel', 'app_slug', 'subject', 'body_text', 'body_html', 'updated_at')


class ProductAppSummarySerializer(serializers.ModelSerializer):
    credits_used_today = serializers.SerializerMethodField()

    class Meta:
        model = ProductApp
        fields = (
            'id', 'name', 'slug', 'default_sender_id', 'default_from_name',
            'default_from_email', 'daily_credit_limit', 'low_credit_threshold',
            'webhook_url', 'is_active', 'credits_used_today', 'created_at',
        )

    def get_credits_used_today(self, obj):
        return obj.credits_used_today()
