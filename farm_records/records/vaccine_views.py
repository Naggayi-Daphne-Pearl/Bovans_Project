"""Vaccinations. Supervisors and owners make the plan for each house; workers mark items as given."""
from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from flocks.permissions import batches_for, can_access_batch, is_worker

from .forms import VaccineGivenForm, VaccineTaskForm
from .models import VaccineRecord, VaccineTask
from .views import _owns_today, _wants_json

ORDER = {'overdue': 0, 'due': 1, 'soon': 2, 'later': 3, 'given': 4}


def tasks_for(user, today=None):
    """Tasks the user may see, with status, soonest first. Workers only see houses that have vaccines turned on."""
    today = today or date.today()
    qs = VaccineTask.objects.select_related('batch', 'record').filter(batch__in=batches_for(user))
    if is_worker(user):
        qs = qs.filter(batch__track_vaccines=True)
    out = []
    for t in qs:
        t.st = t.status(today)
        t.due = t.due_date()
        t.late = (today - t.due).days
        t.inn = (t.due - today).days
        out.append(t)
    out.sort(key=lambda t: (ORDER[t.st], t.due, t.batch.name))
    return out


@login_required
def vaccines(request):
    today = date.today()
    tasks = tasks_for(request.user, today)
    return render(request, 'farm/vaccines.html', {
        'manager': not is_worker(request.user), 'today': today,
        'now': [t for t in tasks if t.st in ('overdue', 'due')],
        'coming': [t for t in tasks if t.st in ('soon', 'later')][:8],
        'given': sorted([t for t in tasks if t.st == 'given'], key=lambda t: t.record.given_date, reverse=True)[:10]})


@login_required
def vaccine_given(request, pk):
    task = get_object_or_404(VaccineTask.objects.select_related('batch'), pk=pk)
    worker = is_worker(request.user)
    if not can_access_batch(request.user, task.batch):
        return HttpResponseForbidden('This house is not assigned to you.')
    if worker and not task.batch.track_vaccines:
        return HttpResponseForbidden('Vaccinations are not turned on for this house. Ask your supervisor.')
    today = date.today()
    form = VaccineGivenForm(request.POST or None)
    existing = VaccineRecord.objects.filter(task=task).first()
    if request.method == 'POST':
        if form.is_valid():
            c = form.cleaned_data
            error = None
            if worker and (today - c['given_date']).days > settings.WORKER_BACKFILL_DAYS:
                error = 'Workers can record today or yesterday only. Ask your supervisor.'
            elif worker and existing and not _owns_today(existing, request.user):
                error = 'This was already recorded. Ask your supervisor to correct it.'
            if error:
                form.add_error(None, error)
            else:
                rec = existing or VaccineRecord(task=task)
                rec.given_date, rec.expiry_date, rec.entered_by = c['given_date'], c['expiry_date'], request.user
                rec.save()
                msg = f'{task.batch.label}: {task.name} given'
                if _wants_json(request):
                    return JsonResponse({'ok': True, 'message': msg})
                messages.success(request, msg)
                return redirect('vaccines')
        if _wants_json(request):
            return JsonResponse({'ok': False, 'error': ' '.join(e for es in form.errors.values() for e in es)}, status=400)
    return render(request, 'farm/vaccine_given.html', {
        'task': task, 'form': form, 'today': today, 'yesterday': today - timedelta(days=1), 'existing': existing,
        'due': task.due_date()})


@login_required
def vaccine_plan(request):
    """Supervisor/owner: the vaccination plan for each house."""
    if is_worker(request.user):
        return HttpResponseForbidden()
    houses = list(batches_for(request.user))
    form = VaccineTaskForm(request.POST or None)
    picked = {int(x) for x in request.POST.getlist('houses') if x.isdigit()} if request.method == 'POST' else {b.pk for b in houses}
    if request.method == 'POST':
        chosen = [b for b in houses if b.pk in picked]
        if form.is_valid() and not chosen:
            form.add_error(None, 'Choose at least one house.')
        elif form.is_valid():
            c = form.cleaned_data
            for b in chosen:
                VaccineTask.objects.get_or_create(batch=b, name=c['name'].strip(), due_age_days=c['due_age_days'],
                                                  defaults={'kind': c['kind'], 'route': c['route'], 'note': c['note'].strip()})
            messages.success(request, f"{c['name']} added to {len(chosen)} house{'s' if len(chosen) != 1 else ''}.")
            return redirect('vaccine_plan')
    tasks = VaccineTask.objects.select_related('batch', 'record').filter(batch__in=houses)
    return render(request, 'farm/vaccine_plan.html', {
        'form': form, 'houses': [{'b': b, 'on': b.pk in picked} for b in houses], 'tasks': tasks,
        'kinds': VaccineTask.KINDS[1:], 'routes': VaccineTask.ROUTES[1:]})


@login_required
@require_POST
def vaccine_remove(request, pk):
    """Remove a planned item, or undo a wrong 'given' mark. Supervisor and owner only."""
    if is_worker(request.user):
        return HttpResponseForbidden()
    task = get_object_or_404(VaccineTask, pk=pk, batch__in=batches_for(request.user))
    if request.POST.get('undo') and hasattr(task, 'record'):
        task.record.delete()
        messages.success(request, f'{task.name}: marked as not given.')
        return redirect('vaccines')
    task.delete()
    messages.success(request, f'{task.name} removed from the plan.')
    return redirect('vaccine_plan')
