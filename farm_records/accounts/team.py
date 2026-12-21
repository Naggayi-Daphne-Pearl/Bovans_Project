"""Supervisor/owner screen: who works in which house. Workers are added, edited and switched off here,
so nobody needs the admin site. The owner (and admin) can also add and edit supervisors. Nobody can add or
edit an owner or admin from this screen, and a supervisor can never touch another supervisor."""
import re

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.db import transaction
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from flocks.models import Batch
from flocks.permissions import ADMIN, OWNER, is_worker, role

from .credentials import secret_error
from .phone import normalize_phone

User = get_user_model()


def show_phone(username):
    return '0' + username[3:] if re.fullmatch(r'256\d{9}', username or '') else username


def _workers():
    """Everyone who is not a supervisor, owner or admin."""
    managers = User.objects.filter(is_superuser=True) | User.objects.filter(groups__name__in=['Supervisor', 'Owner'])
    return User.objects.exclude(pk__in=managers.values('pk')).order_by('first_name', 'username')


def _supervisors():
    return User.objects.filter(groups__name='Supervisor', is_superuser=False).exclude(groups__name='Owner').distinct().order_by('first_name', 'username')


def _is_boss(user):
    """Only the owner (and admin) may add or change supervisors."""
    return role(user) in (OWNER, ADMIN)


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
    sup_rows = [{'u': u, 'phone': show_phone(u.username)} for u in _supervisors()] if _is_boss(request.user) else []
    return render(request, 'farm/team.html', {'rows': rows, 'uncovered': uncovered, 'sup_rows': sup_rows, 'boss': _is_boss(request.user)})


def _form(request, user=None, kind='worker'):
    """Validate and save one worker or supervisor. Returns (ok, context)."""
    batches = list(Batch.objects.filter(active=True))
    chosen = {int(x) for x in request.POST.getlist('houses') if x.isdigit()} if request.method == 'POST' else (
        {b.pk for b in user.assigned_batches.all()} if user else set())
    data = {'first_name': (request.POST.get('first_name') if request.method == 'POST' else user.first_name if user else '') or '',
            'phone': (request.POST.get('phone') if request.method == 'POST' else show_phone(user.username) if user else '') or '',
            'is_active': request.POST.get('is_active') == 'on' if request.method == 'POST' else (user.is_active if user else True)}
    ctx = {'u': user, 'kind': kind, 'data': data, 'houses': [{'b': b, 'on': b.pk in chosen} for b in batches]}
    if request.method != 'POST':
        return False, ctx
    errors = {}
    name = data['first_name'].strip()
    who = 'supervisor' if kind == 'supervisor' else 'worker'
    phone = normalize_phone(data['phone'])
    secret = kind == 'supervisor'                                # supervisors need a password, workers a PIN
    pin = request.POST.get('pin', '')
    if not secret:
        pin = pin.strip()
    if not name:
        errors['first_name'] = f'Enter the {who}\'s name.'
    if not phone:
        errors['phone'] = 'Enter a phone number like 0772 123 456.'
    elif User.objects.filter(username=phone).exclude(pk=user.pk if user else None).exists():
        errors['phone'] = 'That phone number is already used by someone else.'
    if pin or user is None:
        problem = secret_error(pin, password=secret, user=user or User(username=phone or '', first_name=name))
        if problem:
            errors['pin'] = problem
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
        group = 'Supervisor' if kind == 'supervisor' else 'Worker'
        if not user.groups.filter(name=group).exists():
            user.groups.add(Group.objects.get_or_create(name=group)[0])
        if kind == 'worker':                                     # supervisors see every house, so they are never assigned
            user.assigned_batches.set([valid[i] for i in chosen if i in valid])
    ctx['saved'] = user
    return True, ctx


@login_required
def team_new(request):
    denied = _guard(request)
    if denied:
        return denied
    kind = (request.POST.get('kind') or request.GET.get('kind') or 'worker')
    kind = 'supervisor' if kind == 'supervisor' else 'worker'
    if kind == 'supervisor' and not _is_boss(request.user):
        return HttpResponseForbidden('Only the owner can add a supervisor.')
    ok, ctx = _form(request, kind=kind)
    if ok:
        word = 'password' if kind == 'supervisor' else 'PIN'
        messages.success(request, f"{ctx['saved'].first_name} was added. Give them the phone number and the {word}.")
        return redirect('team')
    return render(request, 'farm/team_edit.html', ctx)


@login_required
def team_edit(request, pk):
    denied = _guard(request)
    if denied:
        return denied
    kind = 'worker'
    user = _workers().filter(pk=pk).first()
    if user is None and _is_boss(request.user):
        user, kind = get_object_or_404(_supervisors(), pk=pk), 'supervisor'
    if user is None:
        raise Http404
    ok, ctx = _form(request, user, kind)
    if ok:
        messages.success(request, f"{ctx['saved'].first_name}: saved.")
        return redirect('team')
    return render(request, 'farm/team_edit.html', ctx)
