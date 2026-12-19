import json
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.contrib import messages
from django.db.models import Count, Q, Sum
from .forms import RegisterForm, ProfileForm, ProductAppForm, MessageTemplateForm
from .models import ProductApp, MessageTemplate


def register(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Account created successfully!')
            return redirect('dashboard')
    else:
        form = RegisterForm()
    return render(request, 'accounts/register.html', {'form': form})


class CustomLoginView(LoginView):
    template_name = 'accounts/login.html'
    redirect_authenticated_user = True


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
