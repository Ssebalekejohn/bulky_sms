from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django.utils import timezone
from .authentication import APIKeyAuthentication
from accounts.models import ProductApp, MessageTemplate
from sms.models import SMSCampaign, SMSRecipient, Contact, SMSLog
from email_app.domains import generate_dkim_keypair, verify_domain_dns
from email_app.models import EmailCampaign, EmailRecipient, EmailContact, EmailLog, SenderDomain
from billing.models import CreditBalance, Transaction, SMSPricingSettings
from .serializers import (
    SendSMSSerializer, SMSCampaignSerializer, ContactSerializer,
    SMSLogSerializer, CreditBalanceSerializer, TransactionSerializer,
    SendEmailSerializer, EmailCampaignSerializer, EmailContactSerializer, EmailLogSerializer,
    SenderDomainSerializer, MessageTemplateSerializer, ProductAppSummarySerializer,
)


API_AUTH = [APIKeyAuthentication]


def _get_auth_app(request):
    return request.auth if isinstance(request.auth, ProductApp) else None


def _resolve_template(user, app, channel, slug):
    qs = MessageTemplate.objects.filter(user=user, channel=channel, slug=slug)
    if app is not None:
        match = qs.filter(app=app).first()
        if match:
            return match
    return qs.filter(app__isnull=True).first() or qs.first()


def _check_app_daily_limit(app, required_credits):
    if app is None or app.daily_credit_limit <= 0:
        return None
    used_today = app.credits_used_today()
    if used_today + required_credits > app.daily_credit_limit:
        return Response(
            {
                'error': (
                    f'Daily credit limit reached for app "{app.name}" '
                    f'({used_today}/{app.daily_credit_limit} used today, need {required_credits}).'
                )
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    return None


class SendSMSView(APIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = SendSMSSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        app = _get_auth_app(request)
        data = serializer.validated_data
        phones = data['to']
        message = (data.get('message') or '').strip()
        tpl_slug = (data.get('template') or '').strip()
        if tpl_slug:
            tpl = _resolve_template(request.user, app, 'sms', tpl_slug)
            if not tpl:
                return Response({'error': f'SMS template "{tpl_slug}" not found.'}, status=status.HTTP_404_NOT_FOUND)
            rendered = tpl.render(data.get('variables') or {})
            message = message or rendered['body_text']
        if not message:
            return Response({'error': 'SMS message body cannot be empty.'}, status=status.HTTP_400_BAD_REQUEST)

        sender_id = (data.get('sender_id') or '').strip() or (app.default_sender_id if app else '') or request.user.sender_id
        scheduled_at = data.get('scheduled_at')

        sms_parts = SMSPricingSettings.calculate_sms_parts(message)
        required_credits = len(phones) * sms_parts

        limit_resp = _check_app_daily_limit(app, required_credits)
        if limit_resp is not None:
            return limit_resp

        balance, _ = CreditBalance.objects.get_or_create(user=request.user)
        if balance.credits < required_credits:
            return Response(
                {'error': f'Insufficient credits. Need {required_credits}, have {balance.credits}.'},
                status=status.HTTP_402_PAYMENT_REQUIRED
            )

        with transaction.atomic():
            campaign_prefix = f'[{app.name}] ' if app else ''
            campaign = SMSCampaign.objects.create(
                user=request.user,
                app=app,
                name=f'{campaign_prefix}API Send {timezone.now().strftime("%Y-%m-%d %H:%M")}'[:100],
                message=message,
                sender_id=sender_id,
                total_recipients=len(phones),
                scheduled_at=scheduled_at,
                status='scheduled' if scheduled_at else 'sending',
                source='api',
            )
            SMSRecipient.objects.bulk_create([SMSRecipient(campaign=campaign, phone=p) for p in phones])

            if not scheduled_at:
                from sms.tasks import send_campaign_task
                transaction.on_commit(lambda cid=campaign.id: send_campaign_task.delay(cid))

        payload = {
            'campaign_id': campaign.id,
            'status': campaign.status,
            'recipients': len(phones),
            'estimated_credits': required_credits,
        }
        if app:
            payload['app'] = app.slug
        return Response(payload, status=status.HTTP_201_CREATED)


class CampaignListView(generics.ListAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = SMSCampaignSerializer

    def get_queryset(self):
        return SMSCampaign.objects.filter(user=self.request.user)


class CampaignDetailView(generics.RetrieveAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = SMSCampaignSerializer

    def get_queryset(self):
        return SMSCampaign.objects.filter(user=self.request.user)


class ContactListCreateView(generics.ListCreateAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = ContactSerializer

    def get_queryset(self):
        return Contact.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class ContactDetailView(generics.RetrieveUpdateDestroyAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = ContactSerializer

    def get_queryset(self):
        return Contact.objects.filter(user=self.request.user)


class SMSLogListView(generics.ListAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = SMSLogSerializer

    def get_queryset(self):
        return SMSLog.objects.filter(user=self.request.user)


class CreditBalanceView(APIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]

    def get(self, request):
        balance, _ = CreditBalance.objects.get_or_create(user=request.user)
        return Response(CreditBalanceSerializer(balance).data)


class TransactionListView(generics.ListAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = TransactionSerializer

    def get_queryset(self):
        return Transaction.objects.filter(user=self.request.user)


# ── Email API Views ──────────────────────────────────────────────────────────

class SendEmailView(APIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = SendEmailSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        app = _get_auth_app(request)
        data = serializer.validated_data
        emails = data['to']
        scheduled_at = data.get('scheduled_at')

        subject = (data.get('subject') or '').strip()
        body_text = (data.get('body_text') or '').strip()
        body_html = (data.get('body_html') or '').strip()
        tpl_slug = (data.get('template') or '').strip()
        if tpl_slug:
            tpl = _resolve_template(request.user, app, 'email', tpl_slug)
            if not tpl:
                return Response({'error': f'Email template "{tpl_slug}" not found.'}, status=status.HTTP_404_NOT_FOUND)
            rendered = tpl.render(data.get('variables') or {})
            subject = subject or rendered['subject']
            body_text = body_text or rendered['body_text']
            body_html = body_html or rendered['body_html']
        if not subject or not body_text:
            return Response({'error': 'Email subject and body_text cannot be empty.'}, status=status.HTTP_400_BAD_REQUEST)

        from_name = (data.get('from_name') or '').strip() or (app.default_from_name if app else '')
        from_email = (data.get('from_email') or '').strip() or (app.default_from_email if app else '')

        limit_resp = _check_app_daily_limit(app, len(emails))
        if limit_resp is not None:
            return limit_resp

        balance, _ = CreditBalance.objects.get_or_create(user=request.user)
        if balance.credits < len(emails):
            return Response(
                {'error': f'Insufficient credits. Need {len(emails)}, have {balance.credits}.'},
                status=status.HTTP_402_PAYMENT_REQUIRED
            )

        with transaction.atomic():
            campaign_prefix = f'[{app.name}] ' if app else ''
            campaign = EmailCampaign.objects.create(
                user=request.user,
                app=app,
                name=f'{campaign_prefix}API Email {timezone.now().strftime("%Y-%m-%d %H:%M")}'[:100],
                subject=subject,
                body_text=body_text,
                body_html=body_html,
                from_name=from_name,
                from_email=from_email,
                reply_to=data.get('reply_to', ''),
                total_recipients=len(emails),
                scheduled_at=scheduled_at,
                status='scheduled' if scheduled_at else 'sending',
                source='api',
            )
            EmailRecipient.objects.bulk_create([EmailRecipient(campaign=campaign, email=e) for e in emails])

            if not scheduled_at:
                from email_app.tasks import send_email_campaign_task
                transaction.on_commit(lambda cid=campaign.id: send_email_campaign_task.delay(cid))

        payload = {
            'campaign_id': campaign.id,
            'status': campaign.status,
            'recipients': len(emails),
            'estimated_credits': len(emails),
        }
        if app:
            payload['app'] = app.slug
        return Response(payload, status=status.HTTP_201_CREATED)


class EmailCampaignListView(generics.ListAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = EmailCampaignSerializer

    def get_queryset(self):
        return EmailCampaign.objects.filter(user=self.request.user)


class EmailCampaignDetailView(generics.RetrieveAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = EmailCampaignSerializer

    def get_queryset(self):
        return EmailCampaign.objects.filter(user=self.request.user)


class EmailContactListCreateView(generics.ListCreateAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = EmailContactSerializer

    def get_queryset(self):
        return EmailContact.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class EmailContactDetailView(generics.RetrieveUpdateDestroyAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = EmailContactSerializer

    def get_queryset(self):
        return EmailContact.objects.filter(user=self.request.user)


class EmailLogListView(generics.ListAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = EmailLogSerializer

    def get_queryset(self):
        return EmailLog.objects.filter(user=self.request.user)


class SenderDomainListCreateView(generics.ListCreateAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = SenderDomainSerializer

    def get_queryset(self):
        return SenderDomain.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        private_pem, public_txt = generate_dkim_keypair()
        serializer.save(
            user=self.request.user,
            dkim_private_key=private_pem,
            dkim_public_key_txt=public_txt,
        )


class SenderDomainDetailView(generics.RetrieveDestroyAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = SenderDomainSerializer

    def get_queryset(self):
        return SenderDomain.objects.filter(user=self.request.user)


class VerifySenderDomainView(APIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            domain_obj = SenderDomain.objects.get(pk=pk, user=request.user)
        except SenderDomain.DoesNotExist:
            return Response({'error': 'Sending domain not found.'}, status=status.HTTP_404_NOT_FOUND)

        if SenderDomain.objects.filter(domain=domain_obj.domain, is_verified=True).exclude(pk=domain_obj.pk).exists():
            return Response(
                {'error': 'This domain is already verified by another account.'},
                status=status.HTTP_409_CONFLICT,
            )

        ok, details = verify_domain_dns(domain_obj)
        payload = SenderDomainSerializer(domain_obj).data
        payload['errors'] = details['errors']
        return Response(payload, status=status.HTTP_200_OK if ok else status.HTTP_200_OK)


class AppStatsView(generics.ListAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = ProductAppSummarySerializer

    def get_queryset(self):
        return ProductApp.objects.filter(user=self.request.user)


class MessageTemplateListView(generics.ListAPIView):
    authentication_classes = API_AUTH
    permission_classes = [IsAuthenticated]
    serializer_class = MessageTemplateSerializer

    def get_queryset(self):
        return MessageTemplate.objects.filter(user=self.request.user)
