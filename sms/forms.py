from django import forms
from django.utils import timezone
from .models import SMSCampaign, Contact


def _validate_future_schedule(scheduled_at):
    if scheduled_at and scheduled_at <= timezone.now():
        raise forms.ValidationError('Scheduled time must be in the future.')
    return scheduled_at


class QuickSMSForm(forms.Form):
    recipients = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'Enter phone numbers, one per line'}),
        help_text='One phone number per line e.g. +256700000000'
    )
    message = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}), max_length=1600)
    sender_id = forms.CharField(max_length=11, required=False)
    scheduled_at = forms.DateTimeField(required=False, widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}))

    def clean_recipients(self):
        phones = list(dict.fromkeys(
            p.strip() for p in self.cleaned_data['recipients'].splitlines() if p.strip()
        ))
        if not phones:
            raise forms.ValidationError('Enter at least one phone number.')
        return '\n'.join(phones)

    def clean_scheduled_at(self):
        return _validate_future_schedule(self.cleaned_data.get('scheduled_at'))


class CampaignForm(forms.ModelForm):
    class Meta:
        model = SMSCampaign
        fields = ('name', 'message', 'sender_id', 'scheduled_at')
        widgets = {
            'message': forms.Textarea(attrs={'rows': 4}),
            'scheduled_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }

    def clean_scheduled_at(self):
        return _validate_future_schedule(self.cleaned_data.get('scheduled_at'))


class CSVUploadForm(forms.Form):
    csv_file = forms.FileField(help_text='CSV with columns: phone, name (optional), group (optional)')
    group = forms.CharField(max_length=50, required=False, help_text='Assign all contacts to this group')


class ContactForm(forms.ModelForm):
    class Meta:
        model = Contact
        fields = ('name', 'phone', 'group')
