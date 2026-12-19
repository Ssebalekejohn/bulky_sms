import json
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import LoginView
from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from .forms import RegisterForm, ProfileForm, ProductAppForm, MessageTemplateForm
from .models import ProductApp, MessageTemplate

User = get_user_model()


def _send_password_reset_email(request, user):
    from email_app.gateway import send_email
    if not user.email:
        return {'success': False, 'error': 'No email on account'}
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    reset_url = request.build_absolute_uri(
        reverse('password_reset_confirm', kwargs={'uidb64': uid, 'token': token})
    )
    body_text = (
        f'Hi {user.username},\n\n'
        f'Use the link below to reset your Wamz BulkSMS & Email password:\n'
        f'{reset_url}\n\n'
        f'If you did not request this, you can safely ignore this message.\n'
    )
    body_html = (
        f'<div style="font-family:sans-serif;max-width:520px;margin:auto;padding:24px;border:1px solid #e2eaee;border-radius:12px;">'
        f'<h2 style="color:#06353d;margin-top:0;">Reset Your Password</h2>'
        f'<p>Hi <strong>{user.username}</strong>,</p>'
        f'<p>Click the button below to choose a new password for your Wamz account:</p>'
        f'<p style="margin:24px 0;"><a href="{reset_url}" style="background:#ff5c1b;color:#fff;padding:12px 24px;border-radius:999px;text-decoration:none;font-weight:700;">Reset Password</a></p>'
        f'<p style="color:#64748b;font-size:13px;">Or copy this link:<br>{reset_url}</p>'
        f'</div>'
    )
    return send_email(
        to_email=user.email,
        subject='Reset your Wamz password',
        body_text=body_text,
        body_html=body_html,
        from_email=settings.DEFAULT_FROM_EMAIL,
        from_name='Wamz BulkSMS & Email',
    )


def _send_verification_email(request, user):
    from email_app.gateway import send_email
    if not user.email:
        return {'success': False, 'error': 'No email on account'}
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    verify_url = request.build_absolute_uri(
        reverse('verify_email', kwargs={'uidb64': uid, 'token': token})
    )
    body_text = (
        f'Hi {user.username},\n\n'
        f'Confirm your email address for Wamz BulkSMS & Email by visiting:\n'
        f'{verify_url}\n'
    )
    body_html = (
        f'<div style="font-family:sans-serif;max-width:520px;margin:auto;padding:24px;border:1px solid #e2eaee;border-radius:12px;">'
        f'<h2 style="color:#06353d;margin-top:0;">Verify Your Email</h2>'
        f'<p>Hi <strong>{user.username}</strong>,</p>'
        f'<p>Please confirm your email address so you always receive account alerts and password resets:</p>'
        f'<p style="margin:24px 0;"><a href="{verify_url}" style="background:#0e7c86;color:#fff;padding:12px 24px;border-radius:999px;text-decoration:none;font-weight:700;">Verify Email Address</a></p>'
        f'<p style="color:#64748b;font-size:13px;">Or copy this link:<br>{verify_url}</p>'
        f'</div>'
    )
    return send_email(
        to_email=user.email,
        subject='Verify your Wamz email address',
        body_text=body_text,
        body_html=body_html,
        from_email=settings.DEFAULT_FROM_EMAIL,
        from_name='Wamz BulkSMS & Email',
    )


def _find_active_users(identifier):
    val = (identifier or '').strip()
    if not val:
        return User.objects.none()
    return User.objects.filter(
        Q(email__iexact=val) | Q(username__iexact=val),
        is_active=True,
    ).exclude(email='')


def register(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            _send_verification_email(request, user)
            messages.success(request, 'Account created successfully! Check your email for a verification link.')
            return redirect('dashboard')
    else:
        form = RegisterForm()
    return render(request, 'accounts/register.html', {'form': form})


class CustomLoginView(LoginView):
    template_name = 'accounts/login.html'
    redirect_authenticated_user = True


def password_reset_request(request):
    if request.method == 'POST':
        identifier = (request.POST.get('identifier') or '').strip()
        if not identifier:
            messages.error(request, 'Please enter your email address or username.')
            return render(request, 'accounts/password_reset.html', {'identifier': ''})
        request.session['last_reset_identifier'] = identifier
        for u in _find_active_users(identifier):
            _send_password_reset_email(request, u)
        return redirect('password_reset_done')
    return render(request, 'accounts/password_reset.html', {
        'identifier': request.session.get('last_reset_identifier', ''),
    })


def password_reset_done(request):
    return render(request, 'accounts/password_reset_done.html', {
        'last_identifier': request.session.get('last_reset_identifier', ''),
    })


def password_reset_resend(request):
    if request.method == 'POST':
        identifier = (
            request.POST.get('identifier')
            or request.session.get('last_reset_identifier')
            or ''
        ).strip()
        if not identifier:
            messages.error(request, 'Enter your email or username first to resend a reset link.')
            return redirect('password_reset')
        request.session['last_reset_identifier'] = identifier
        for u in _find_active_users(identifier):
            _send_password_reset_email(request, u)
        messages.success(request, 'Reset email resent! Check your inbox or spam folder.')
    return redirect('password_reset_done')


def resend_auth_email(request):
    default_ident = request.user.email if request.user.is_authenticated else request.session.get('last_reset_identifier', '')
    selected_type = request.POST.get('email_type') or request.GET.get('type') or 'verify'
    sent_done = False

    if request.method == 'POST':
        identifier = (request.POST.get('identifier') or default_ident or '').strip()
        if not identifier:
            messages.error(request, 'Please enter your email address or username.')
        else:
            request.session['last_reset_identifier'] = identifier
            for u in _find_active_users(identifier):
                if selected_type == 'reset':
                    _send_password_reset_email(request, u)
                else:
                    _send_verification_email(request, u)
            sent_done = True
            label = 'password reset' if selected_type == 'reset' else 'verification'
            messages.success(
                request,
                f'If an account matches "{identifier}", we sent a fresh {label} email. Please check your inbox and spam folder.',
            )
            default_ident = identifier

    return render(request, 'accounts/resend_email.html', {
        'identifier': default_ident,
        'email_type': selected_type,
        'sent_done': sent_done,
    })


def verify_email(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is not None and default_token_generator.check_token(user, token):
        if not user.email_verified:
            user.email_verified = True
            user.save(update_fields=['email_verified'])
        messages.success(request, f'Email {user.email} verified successfully!')
        return redirect('dashboard' if request.user.is_authenticated else 'login')

    messages.error(request, 'This verification link is invalid or has expired. You can request a fresh email below.')
    return redirect('resend_auth_email')


@login_required
def profile(request):
    if request.method == 'POST':
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile updated!')
    else:
        form = ProfileForm(instance=request.user)
    return render(request, 'accounts/profile.html', {'form': form})


@login_required
def regenerate_api_key(request):
    if request.method == 'POST':
        key = request.user.generate_api_key()
        messages.success(request, f'New API key generated: {key}')
    return redirect('profile')


@login_required
def apps_dashboard(request):
    from sms.models import SMSLog
    from email_app.models import EmailLog, SenderDomain
    from billing.models import CreditBalance

    app_form = ProductAppForm()
    template_form = MessageTemplateForm(user=request.user)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create_app':
            app_form = ProductAppForm(request.POST)
            if app_form.is_valid():
                app = app_form.save(commit=False)
                app.user = request.user
                app.save()
                messages.success(request, f'App "{app.name}" created with its own API key.')
                return redirect('apps_dashboard')
        elif action == 'create_template':
            template_form = MessageTemplateForm(request.POST, user=request.user)
            if template_form.is_valid():
                tpl = template_form.save(commit=False)
                tpl.user = request.user
                tpl.save()
                messages.success(request, f'Template "{tpl.slug}" saved.')
                return redirect('apps_dashboard')

    apps = list(ProductApp.objects.filter(user=request.user).order_by('name'))
    sms_by_app = {
        row['app_id']: row
        for row in SMSLog.objects.filter(user=request.user, app__isnull=False).values('app_id').annotate(
            sent=Count('id', filter=Q(status__in=['sent', 'delivered'])),
            failed=Count('id', filter=Q(status='failed')),
            credits=Sum('credits_used'),
        )
    }
    email_by_app = {
        row['app_id']: row
        for row in EmailLog.objects.filter(user=request.user, app__isnull=False).values('app_id').annotate(
            sent=Count('id', filter=Q(status='sent')),
            failed=Count('id', filter=Q(status='failed')),
            credits=Sum('credits_used'),
        )
    }

    app_rows = []
    total_app_messages = 0
    for app in apps:
        s = sms_by_app.get(app.id) or {}
        e = email_by_app.get(app.id) or {}
        sms_sent = int(s.get('sent') or 0)
        email_sent = int(e.get('sent') or 0)
        credits_used = int(s.get('credits') or 0) + int(e.get('credits') or 0)
        used_today = app.credits_used_today()
        total_app_messages += sms_sent + email_sent
        app_rows.append({
            'app': app,
            'sms_sent': sms_sent,
            'email_sent': email_sent,
            'credits_used': credits_used,
            'used_today': used_today,
        })

    app_charts = {
        'labels': [r['app'].name for r in app_rows] or ['No Apps Yet'],
        'sms_sent': [r['sms_sent'] for r in app_rows] or [0],
        'email_sent': [r['email_sent'] for r in app_rows] or [0],
        'credits_used': [r['credits_used'] for r in app_rows] or [0],
    }

    balance, _ = CreditBalance.objects.get_or_create(user=request.user)
    templates = MessageTemplate.objects.filter(user=request.user).select_related('app')
    verified_domains = SenderDomain.objects.filter(user=request.user, is_verified=True).order_by('domain')

    return render(request, 'accounts/apps.html', {
        'app_form': app_form,
        'template_form': template_form,
        'app_rows': app_rows,
        'templates': templates,
        'verified_domains': verified_domains,
        'balance': balance,
        'active_apps_count': sum(1 for a in apps if a.is_active),
        'total_app_messages': total_app_messages,
        'app_charts_json': json.dumps(app_charts),
    })


@login_required
def app_toggle(request, pk):
    app = get_object_or_404(ProductApp, pk=pk, user=request.user)
    if request.method == 'POST':
        app.is_active = not app.is_active
        app.save(update_fields=['is_active'])
        state = 'activated' if app.is_active else 'paused'
        messages.success(request, f'App "{app.name}" {state}.')
    return redirect('apps_dashboard')


@login_required
def app_rotate_key(request, pk):
    app = get_object_or_404(ProductApp, pk=pk, user=request.user)
    if request.method == 'POST':
        app.rotate_api_key()
        messages.success(request, f'Rotated API key for "{app.name}". Update your app env vars.')
    return redirect('apps_dashboard')


@login_required
def app_update(request, pk):
    app = get_object_or_404(ProductApp, pk=pk, user=request.user)
    if request.method == 'POST':
        form = ProductAppForm(request.POST, instance=app)
        if form.is_valid():
            form.save()
            messages.success(request, f'Updated settings for "{app.name}".')
        else:
            messages.error(request, 'Could not update app settings — check your input values.')
    return redirect('apps_dashboard')


@login_required
def app_delete(request, pk):
    app = get_object_or_404(ProductApp, pk=pk, user=request.user)
    if request.method == 'POST':
        name = app.name
        app.delete()
        messages.success(request, f'Removed app "{name}". Historical logs remain preserved.')
    return redirect('apps_dashboard')


@login_required
def template_delete(request, pk):
    tpl = get_object_or_404(MessageTemplate, pk=pk, user=request.user)
    if request.method == 'POST':
        slug = tpl.slug
        tpl.delete()
        messages.success(request, f'Deleted template "{slug}".')
    return redirect('apps_dashboard')
