from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils import timezone
from .domains import normalize_domain
from .models import EmailCampaign, EmailContact


def _validate_future_schedule(scheduled_at):
    if scheduled_at and scheduled_at <= timezone.now():
        raise forms.ValidationError('Scheduled time must be in the future.')
    return scheduled_at


class QuickEmailForm(forms.Form):
    recipients = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'Enter email addresses, one per line'}),
    )
    subject = forms.CharField(max_length=255)
    body_text = forms.CharField(widget=forms.Textarea(attrs={'rows': 5}), label='Message (Plain Text)')
    body_html = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 5, 'placeholder': '<h1>Hello</h1><p>Your message here...</p>'}),
        required=False, label='HTML Version (optional)'
    )
    from_name = forms.CharField(max_length=100, required=False)
    from_email = forms.EmailField(required=False)
    scheduled_at = forms.DateTimeField(required=False, widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}))

    def clean_recipients(self):
        emails = list(dict.fromkeys(
            e.strip() for e in self.cleaned_data['recipients'].splitlines() if e.strip()
        ))
        if not emails:
            raise forms.ValidationError('Enter at least one email address.')
        invalid = []
        for email in emails:
            try:
                validate_email(email)
            except ValidationError:
                invalid.append(email)
        if invalid:
            raise forms.ValidationError(f'Invalid email address(es): {", ".join(invalid[:5])}')
        return '\n'.join(emails)

    def clean_scheduled_at(self):
        return _validate_future_schedule(self.cleaned_data.get('scheduled_at'))


class EmailCampaignForm(forms.ModelForm):
    class Meta:
        model = EmailCampaign
        fields = ('name', 'subject', 'body_text', 'body_html', 'from_name', 'from_email', 'reply_to', 'scheduled_at')
        widgets = {
            'body_text': forms.Textarea(attrs={'rows': 5}),
            'body_html': forms.Textarea(attrs={'rows': 5}),
            'scheduled_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }

    def clean_scheduled_at(self):
        return _validate_future_schedule(self.cleaned_data.get('scheduled_at'))


class EmailCSVUploadForm(forms.Form):
    csv_file = forms.FileField(help_text='CSV with columns: email, name (optional), group (optional)')
    group = forms.CharField(max_length=50, required=False)


class EmailContactForm(forms.ModelForm):
    class Meta:
        model = EmailContact
        fields = ('name', 'email', 'group')


class SenderDomainForm(forms.Form):
    domain = forms.CharField(
        max_length=253,
        widget=forms.TextInput(attrs={'placeholder': 'hisdomain.com'}),
    )

    def clean_domain(self):
        return normalize_domain(self.cleaned_data.get('domain', ''))
