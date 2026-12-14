from django.conf import settings
from django.contrib.auth import authenticate, login
from django.core.cache import cache
from django.shortcuts import redirect, render

from .phone import normalize_phone


def _client_ip(request):
    return request.META.get('REMOTE_ADDR', '')


def login_view(request):
    """Phone number + 4-digit PIN. The PIN is the account password. A 4-digit PIN has only 10,000
    possibilities, so repeated failures lock the number for a while."""
    if request.user.is_authenticated:
        return redirect('today')
    error = None
    if request.method == 'POST':
        raw = request.POST.get('phone', '').strip()
        pin = request.POST.get('pin', '')
        username = normalize_phone(raw) or raw
        key = f'login-fail:{username}'
        fails = cache.get(key, 0)
        if fails >= settings.LOGIN_MAX_FAILURES:
            error = 'Too many wrong tries. Wait 15 minutes, or ask your supervisor.'
        else:
            user = authenticate(request, username=username, password=pin)
            if user is not None and user.is_active:
                cache.delete(key)
                login(request, user)  # session lasts SESSION_COOKIE_AGE: stays logged in
                return redirect(request.POST.get('next') or request.GET.get('next') or 'today')
            cache.set(key, fails + 1, settings.LOGIN_LOCKOUT_SECONDS)
            error = 'Phone number or PIN is wrong. Try again.'
    return render(request, 'registration/login.html', {'error': error, 'next': request.GET.get('next', '')})
