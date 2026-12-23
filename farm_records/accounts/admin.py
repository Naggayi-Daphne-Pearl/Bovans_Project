"""The super admin creates owners here with a temporary 4-digit PIN. An owner who logs in with a PIN
has to choose a password before doing anything else (accounts.middleware)."""
from django import forms
from django.contrib import admin
from django.contrib.auth.models import Group
from django.core.cache import cache

from .credentials import PIN
from .models import Owner
from .phone import normalize_phone


class OwnerForm(forms.ModelForm):
    first_name = forms.CharField(label='Name', max_length=150)
    phone = forms.CharField(help_text='For example 0772 123 456. The owner logs in with this.')
    temp_pin = forms.CharField(label='Temporary PIN', required=False,
                               help_text='4 numbers. The owner must choose a password when they first log in.')

    class Meta:
        model = Owner
        fields = ['first_name', 'is_active']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial['phone'] = self.instance.username
            self.fields['temp_pin'].help_text = 'Leave empty to keep their password. Enter 4 numbers to reset it.'
        else:
            self.fields['temp_pin'].required = True

    def clean_phone(self):
        number = normalize_phone(self.cleaned_data['phone'])
        if not number:
            raise forms.ValidationError('Enter a phone number like 0772 123 456.')
        if Owner.objects.filter(username=number).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('That phone number is already used by someone else.')
        return number

    def clean_temp_pin(self):
        pin = self.cleaned_data['temp_pin'].strip()
        if pin and not PIN.match(pin):
            raise forms.ValidationError('The PIN must be exactly 4 numbers.')
        return pin


@admin.register(Owner)
class OwnerAdmin(admin.ModelAdmin):
    form = OwnerForm
    fields = ['first_name', 'phone', 'temp_pin', 'is_active']
    list_display = ['first_name', 'username', 'is_active', 'last_login']
    search_fields = ['first_name', 'username']

    def get_queryset(self, request):
        return super().get_queryset(request).filter(groups__name='Owner', is_superuser=False)

    def save_model(self, request, obj, form, change):
        obj.username = form.cleaned_data['phone']
        pin = form.cleaned_data['temp_pin']
        if pin:
            obj.set_password(pin)
            cache.delete(f'login-fail:{obj.username}')
        obj.save()
        obj.groups.add(Group.objects.get_or_create(name='Owner')[0])

    # Owners hold the farm's records, so only a superuser manages them. Switch one off instead of deleting.
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False
