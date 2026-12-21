from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .credentials import PASSWORD_MIN, needs_password, secret_error
from .middleware import MUST_CHANGE
from .phone import normalize_phone


def _client_ip(request):
    return request.META.get('REMOTE_ADDR', '')


def login_view(request):
    """Phone number + PIN (workers) or password (supervisors and owners). Either is stored as the account
    password. A 4-digit PIN has only 10,000 possibilities, so repeated failures lock the number for a while."""
    if request.user.is_authenticated:
        return redirect('home')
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
                if needs_password(user) and len(pin) < PASSWORD_MIN:
                    request.session[MUST_CHANGE] = True
                    return redirect('password')
                nxt = request.POST.get('next') or request.GET.get('next') or ''
                if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
                    nxt = ''                                   # never send people to another website after login
                return redirect(nxt or 'home')
            cache.set(key, fails + 1, settings.LOGIN_LOCKOUT_SECONDS)
            error = 'Phone number, PIN or password is wrong. Try again.'
    return render(request, 'registration/login.html', {'error': error, 'next': request.GET.get('next', '')})


@login_required
def change_password(request):
    """Change your own PIN or password. Which one depends on your role."""
    user = request.user
    password = needs_password(user)
    word = 'password' if password else 'PIN'
    errors = {}
    if request.method == 'POST':
        current = request.POST.get('current', '')
        new = request.POST.get('new', '')
        key = f'login-fail:{user.username}'                    # same lockout as the login page
        fails = cache.get(key, 0)
        if fails >= settings.LOGIN_MAX_FAILURES:
            errors['current'] = 'Too many wrong tries. Wait 15 minutes.'
        elif not user.check_password(current):
            cache.set(key, fails + 1, settings.LOGIN_LOCKOUT_SECONDS)
            errors['current'] = 'That is not what you log in with now.'
        else:
            problem = secret_error(new, password=password, user=user)
            if problem:
                errors['new'] = problem
            elif new == current:
                errors['new'] = f'Choose a different {word} from the old one.'
            elif new != request.POST.get('again', ''):
                errors['again'] = 'The two do not match.'
        if not errors:
            user.set_password(new)
            user.save(update_fields=['password'])
            update_session_auth_hash(request, user)            # stay logged in here; other phones are logged out
            cache.delete(f'login-fail:{user.username}')
            request.session.pop(MUST_CHANGE, None)
            messages.success(request, f'Your {word} was changed.')
            return redirect('home')
    return render(request, 'registration/password.html', {
        'errors': errors, 'password': password, 'word': word, 'forced': bool(request.session.get(MUST_CHANGE))})
