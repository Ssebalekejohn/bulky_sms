from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.utils.text import slugify
from .models import User, ProductApp, MessageTemplate


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True, widget=forms.EmailInput(attrs={'placeholder': 'you@company.com'}))
    phone = forms.CharField(max_length=20, required=False, widget=forms.TextInput(attrs={'placeholder': '+256700000000'}))
    company = forms.CharField(max_length=100, required=False, widget=forms.TextInput(attrs={'placeholder': 'Your Business Ltd'}))

    class Meta:
        model = User
        fields = ('username', 'email', 'phone', 'company', 'password1', 'password2')


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email', 'phone', 'company', 'sender_id')


class ProductAppForm(forms.ModelForm):
    class Meta:
        model = ProductApp
        fields = (
            'name', 'default_sender_id', 'default_from_name', 'default_from_email',
            'daily_credit_limit', 'low_credit_threshold', 'webhook_url',
        )
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. SpotPay, vjmovie.online, costfly.online'}),
            'default_sender_id': forms.TextInput(attrs={'placeholder': 'e.g. SpotPay (max 11 chars)'}),
            'default_from_name': forms.TextInput(attrs={'placeholder': 'e.g. SpotPay Alerts'}),
            'default_from_email': forms.EmailInput(attrs={'placeholder': 'e.g. noreply@spotpay.ug'}),
            'daily_credit_limit': forms.NumberInput(attrs={'min': 0}),
            'low_credit_threshold': forms.NumberInput(attrs={'min': 0}),
            'webhook_url': forms.URLInput(attrs={'placeholder': 'https://yourapp.com/webhooks/wamz/ (optional)'}),
        }


class MessageTemplateForm(forms.ModelForm):
    class Meta:
        model = MessageTemplate
        fields = ('name', 'slug', 'channel', 'app', 'subject', 'body_text', 'body_html')
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. OTP Verification'}),
            'slug': forms.TextInput(attrs={'placeholder': 'e.g. otp-verification'}),
            'subject': forms.TextInput(attrs={'placeholder': 'Email subject (e.g. Your {{app_name}} code)'}),
            'body_text': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Your verification code is {{code}}. Valid for {{minutes}} mins.'}),
            'body_html': forms.Textarea(attrs={'rows': 3, 'placeholder': '<p>Your code is <strong>{{code}}</strong></p> (Email only)'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields['slug'].required = False
        if user is not None:
            self.fields['app'].queryset = ProductApp.objects.filter(user=user)
        self.fields['app'].empty_label = 'All Apps (Global)'
        self.fields['app'].widget.attrs['class'] = 'form-select form-select-sm'

    def clean(self):
        cleaned = super().clean()
        slug = slugify(cleaned.get('slug') or cleaned.get('name') or '')
        if not slug:
            raise forms.ValidationError('Provide a template name or slug.')
        cleaned['slug'] = slug[:80]
        channel = cleaned.get('channel') or 'sms'
        if channel == 'email' and not (cleaned.get('subject') or '').strip():
            self.add_error('subject', 'Subject is required for Email templates.')
        if self.user is not None:
            qs = MessageTemplate.objects.filter(user=self.user, channel=channel, slug=cleaned['slug'])
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error('slug', f'A {channel.upper()} template with slug "{cleaned["slug"]}" already exists.')
        return cleaned
