"""Supervisor/owner screen: who works in which house. Workers are added, edited and switched off here,
so nobody needs the admin site. Supervisors, owners and admins can never be edited from this screen."""
import re

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from flocks.models import Batch
from flocks.permissions import is_worker

from .phone import normalize_phone

User = get_user_model()
PIN = re.compile(r'^\d{4}$')


def show_phone(username):
    return '0' + username[3:] if re.fullmatch(r'256\d{9}', username or '') else username


def _workers():
    """Everyone who is not a supervisor, owner or admin."""
    managers = User.objects.filter(is_superuser=True) | User.objects.filter(groups__name__in=['Supervisor', 'Owner'])
    return User.objects.exclude(pk__in=managers.values('pk')).order_by('first_name', 'username')


def _guard(request):
    return None if not is_worker(request.user) else HttpResponseForbidden('Only a supervisor or owner can do this.')


@login_required
def team(request):
    denied = _guard(request)
    if denied:
        return denied
    batches = list(Batch.objects.filter(active=True))
    workers = list(_workers().prefetch_related('assigned_batches'))
    rows = [{'u': w, 'phone': show_phone(w.username), 'houses': [b for b in w.assigned_batches.all() if b.active]} for w in workers]
    uncovered = [b for b in batches if not any(b in r['houses'] for r in rows if r['u'].is_active)]
    return render(request, 'farm/team.html', {'rows': rows, 'uncovered': uncovered})


def _form(request, user=None):
    """Validate and save one worker. Returns (ok, context)."""
    batches = list(Batch.objects.filter(active=True))
    chosen = {int(x) for x in request.POST.getlist('houses') if x.isdigit()} if request.method == 'POST' else (
        {b.pk for b in user.assigned_batches.all()} if user else set())
    data = {'first_name': (request.POST.get('first_name') if request.method == 'POST' else user.first_name if user else '') or '',
            'phone': (request.POST.get('phone') if request.method == 'POST' else show_phone(user.username) if user else '') or '',
            'is_active': request.POST.get('is_active') == 'on' if request.method == 'POST' else (user.is_active if user else True)}
    ctx = {'u': user, 'data': data, 'houses': [{'b': b, 'on': b.pk in chosen} for b in batches]}
    if request.method != 'POST':
        return False, ctx
    errors = {}
    name = data['first_name'].strip()
    phone = normalize_phone(data['phone'])
    pin = request.POST.get('pin', '').strip()
    if not name:
        errors['first_name'] = 'Enter the worker\'s name.'
    if not phone:
        errors['phone'] = 'Enter a phone number like 0772 123 456.'
    elif User.objects.filter(username=phone).exclude(pk=user.pk if user else None).exists():
        errors['phone'] = 'That phone number is already used by someone else.'
    if user is None and not PIN.match(pin):
        errors['pin'] = 'Choose a PIN of exactly 4 numbers.'
    elif pin and not PIN.match(pin):
        errors['pin'] = 'The PIN must be exactly 4 numbers, or leave it empty to keep the old one.'
    ctx['errors'] = errors
    if errors:
        return False, ctx
    valid = {b.pk: b for b in batches}
    with transaction.atomic():
        if user is None:
            user = User(username=phone)
        user.username, user.first_name, user.is_active = phone, name, data['is_active'] if ctx['u'] else True
        if pin:
            user.set_password(pin)
        elif user.pk is None:
            user.set_unusable_password()
        user.save()
        if not user.groups.filter(name='Worker').exists():
            user.groups.add(Group.objects.get_or_create(name='Worker')[0])
        user.assigned_batches.set([valid[i] for i in chosen if i in valid])
    ctx['saved'] = user
    return True, ctx


@login_required
def team_new(request):
    denied = _guard(request)
    if denied:
        return denied
    ok, ctx = _form(request)
    if ok:
        messages.success(request, f"{ctx['saved'].first_name} was added. Give them the phone number and the PIN.")
        return redirect('team')
    return render(request, 'farm/team_edit.html', ctx)


@login_required
def team_edit(request, pk):
    denied = _guard(request)
    if denied:
        return denied
    user = get_object_or_404(_workers(), pk=pk)
    ok, ctx = _form(request, user)
    if ok:
        messages.success(request, f"{ctx['saved'].first_name}: saved.")
        return redirect('team')
    return render(request, 'farm/team_edit.html', ctx)
