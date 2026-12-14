from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from flocks.models import Batch
from django.db.models import Sum

from flocks.permissions import OWNER, batches_for, can_access_batch, home_key, home_url, is_worker, role
from flocks.services import monday, snapshot

from . import history
from .forms import DailyForm, FeedForm, HouseForm, LightForm, NoteForm, WeeklyForm
from .models import DailyRecord, FeedRecord, LightRecord, Note, WeeklyRecord


def _wants_json(request):
    return request.headers.get('X-Requested-With') == 'fetch'


def _owns_today(record, user):
    return record.entered_by_id == user.id and timezone.localtime(record.entered_at).date() == date.today()


def _batch_or_403(request, pk):
    batch = get_object_or_404(Batch, pk=pk)
    return batch if can_access_batch(request.user, batch) else None


def weekly_due(today_=None):
    from django.conf import settings
    return (today_ or date.today()).weekday() >= settings.WEEKLY_DUE_WEEKDAY


@login_required
def home(request):
    """The bare address: send the person to their own home."""
    return redirect(home_url(request.user))


@login_required
def role_home(request, which):
    """/worker/, /supervisor/ and /owner/. Opening someone else's home sends you to your own."""
    if home_key(request.user) != which:
        return redirect(home_url(request.user))
    return today(request)


@login_required
def today(request):
    batches = batches_for(request.user)
    if is_worker(request.user):
        from django.urls import reverse

        from .vaccine_views import tasks_for
        td = date.today()
        cards, done_all, total_all = [], 0, 0
        for b in batches:
            rec = b.daily_records.filter(date=td).first()
            tasks = [{'kind': 'daily', 'label': 'Eggs', 'href': reverse('daily', args=[b.pk]), 'done': rec is not None, 'date': td.isoformat(),
                      'text': f'{rec.eggs_collected} eggs' if rec else 'Not done yet'}]
            if b.track_feed:
                fd = b.feed_records.filter(date=td).first()
                tasks.append({'kind': 'feed', 'label': 'Feed', 'href': reverse('feed', args=[b.pk]), 'done': fd is not None, 'date': td.isoformat(),
                              'text': f'{fd.feed_kg.normalize():f} kg' if fd else 'Not done yet'})
            if b.track_lights:
                lt = b.light_records.filter(date=td).first()
                tasks.append({'kind': 'lights', 'label': 'Lights', 'href': reverse('lights', args=[b.pk]), 'done': lt is not None, 'date': td.isoformat(),
                              'text': f'{lt.on_time:%-I:%M %p} to {lt.off_time:%-I:%M %p} ({lt.hours_text})'.lower() if lt else 'Not done yet'})
            if b.track_weights:
                wk = b.weekly_records.filter(week_start=monday(td)).first()
                if wk or weekly_due():
                    tasks.append({'kind': 'weekly', 'label': 'Weigh birds', 'href': reverse('weekly', args=[b.pk]), 'done': wk is not None,
                                  'date': monday(td).isoformat(),
                                  'text': f'{wk.avg_body_weight_g:,} g average' if wk else f'Weekly: weigh {b.weigh_sample} birds'})
            n_done = sum(t['done'] for t in tasks)
            done_all += n_done
            total_all += len(tasks)
            cards.append({'batch': b, 'tasks': tasks, 'done': n_done, 'total': len(tasks)})
        vac = tasks_for(request.user)
        vac_due = [t for t in vac if t.st in ('overdue', 'due')]
        open_notes = Note.objects.filter(created_by=request.user, resolved_at__isnull=True).count()
        from reminders import services as rem
        return render(request, 'farm/today.html', {
            'reminders': rem.overdue_jobs(batches), 'cards': cards, 'today': td, 'done': done_all, 'total': total_all,
            'vac_total': len(vac), 'vac_due': len(vac_due), 'vac_late': sum(t.st == 'overdue' for t in vac_due),
            'open_notes': open_notes})
    return _manager_today(request, batches)


def _manager_today(request, batches):
    """Supervisor / owner home: what needs attention, then one card per house with today's jobs."""
    from django.urls import reverse

    from .vaccine_views import tasks_for
    td = date.today()
    cards, done_all, total_all = [], 0, 0
    no_eggs, no_worker = [], []
    for b in batches:
        s = snapshot(b, td)
        jobs = [('Eggs', s['daily_done'])]
        if b.track_feed:
            jobs.append(('Feed', b.feed_records.filter(date=td).exists()))
        if b.track_lights:
            jobs.append(('Lights', b.light_records.filter(date=td).exists()))
        if b.track_weights and (s['weekly_done'] or weekly_due()):
            jobs.append(('Weigh birds', s['weekly_done']))
        n_done = sum(ok for _, ok in jobs)
        done_all += n_done
        total_all += len(jobs)
        from accounts.team import show_phone
        workers = [w.first_name or show_phone(w.username) for w in b.workers.filter(is_active=True)]
        if not s['daily_done']:
            no_eggs.append(b)
        if not workers:
            no_worker.append(b)
        cards.append({'batch': b, 's': s, 'jobs': jobs, 'done': n_done, 'total': len(jobs), 'workers': workers})
    vac = [t for t in tasks_for(request.user, td) if t.st in ('overdue', 'due')]
    open_notes = Note.objects.filter(resolved_at__isnull=True)
    attention = []
    urgent = open_notes.filter(urgent=True).count()
    if open_notes.count():
        attention.append({'level': 'bad' if urgent else 'warn', 'href': reverse('notes'), 'title': 'Problems reported',
                          'text': f'{open_notes.count()} open' + (f', {urgent} urgent' if urgent else ''), 'go': 'Read'})
    if vac:
        late = sum(t.st == 'overdue' for t in vac)
        attention.append({'level': 'bad' if late else 'warn', 'href': reverse('vaccines'), 'title': 'Vaccinations',
                          'text': f'{len(vac)} due now' + (f' ({late} late)' if late else ''), 'go': 'Open'})
    if no_worker:
        attention.append({'level': 'bad', 'href': reverse('team'), 'title': 'No worker assigned',
                          'text': ', '.join(b.short_name for b in no_worker), 'go': 'Assign'})
    from reminders import services as rem
    late = rem.for_role(rem.overdue_jobs(batches), role(request.user))
    if late:
        by_house = {}
        for j in late:
            by_house.setdefault(j['batch'].short_name, []).append(j['label'].lower())
        oldest = max(j['late'] for j in late)
        attention.insert(0, {'level': 'bad', 'href': '', 'title': 'Jobs not done on time',
                             'text': '; '.join(f"{h}: {', '.join(jobs)}" for h, jobs in by_house.items()) + f' (oldest {rem.late_text(oldest)})',
                             'go': ''})
    ctx = {'cards': cards, 'today': td, 'done': done_all, 'total': total_all, 'attention': attention,
           'houses': len(cards), 'birds': sum(c['s']['live'] for c in cards)}
    if role(request.user) == OWNER:
        ctx.update(_owner_figures(cards, td))
        return render(request, 'farm/owner_today.html', ctx)
    return render(request, 'farm/manager_today.html', ctx)


def _owner_figures(cards, td):
    """Farm-wide numbers for the owner: totals, 30-day eggs and laying charts, and a house comparison."""
    from . import charts
    since = td - timedelta(days=29)
    eggs, birds = {}, {}
    reported = sum(1 for c in cards if c['jobs'][0][1])
    today_complete = reported == len(cards)
    eggs_today = 0
    feed_kg7 = bird_days7 = deaths7 = 0
    for c in cards:
        b = c['batch']
        pre = b.daily_records.filter(date__lt=since).aggregate(t=Sum('deaths'))['t'] or 0
        gone = pre
        for r in b.daily_records.filter(date__gte=since, date__lte=td).order_by('date'):
            alive = b.placed_count - gone
            if r.date == td:
                eggs_today += r.eggs_collected
            if r.date == td and not today_complete:
                gone += r.deaths
                deaths7 += r.deaths
                continue                          # a half-reported day would show a false drop
            eggs[r.date] = eggs.get(r.date, 0) + r.eggs_collected
            birds[r.date] = birds.get(r.date, 0) + max(alive, 0)
            gone += r.deaths
            if r.date > td - timedelta(days=7):
                deaths7 += r.deaths
        for f in b.feed_records.filter(date__gt=td - timedelta(days=7), date__lte=td):
            feed_kg7 += float(f.feed_kg)
            bird_days7 += c['s']['live']
    days = [since + timedelta(days=i) for i in range(30)]
    days = [d_ for d_ in days if d_ in eggs]
    labels = [d_.strftime('%-d %b') for d_ in days]
    lay = [round(eggs[d_] / birds[d_] * 100, 1) if birds[d_] else None for d_ in days]
    live = sum(c['s']['live'] for c in cards)
    tgt = [(float(c['s']['target_lay']), c['s']['live']) for c in cards if c['s']['target_lay']]
    farm_target = round(sum(t * n for t, n in tgt) / sum(n for _, n in tgt), 1) if tgt else None
    latest = days[-1] if days else None
    rows = []
    for c in cards:
        st = c['s']
        rows.append({'c': c, 'tone': _tone(st['actual_lay'], st['target_lay'], 2, 5)})
    return {
        'kpi': {
            'eggs_today': eggs_today, 'reported': reported,
            'lay': lay[-1] if lay else None, 'lay_date': latest, 'lay_target': farm_target,
            'deaths7': deaths7, 'live': live,
            'feed_pb': round(feed_kg7 * 1000 / bird_days7) if bird_days7 else None},
        'chart_eggs': charts.line_chart(labels, [{'values': [eggs[d_] for d_ in days], 'color': charts.GREEN}], 'Eggs collected per day, whole farm, last 30 days', w=340, h=190),
        'chart_lay': charts.line_chart(labels, [{'values': lay, 'color': charts.GREEN}], 'Farm laying rate per day, last 30 days', w=340, h=190),
        'rows': rows}


@login_required
def daily_entry(request, pk):
    batch = _batch_or_403(request, pk)
    if batch is None:
        return HttpResponseForbidden('This batch is not assigned to you.')
    worker = is_worker(request.user)
    yesterday_mode = request.GET.get('day') == 'yesterday'
    entry_date = date.today() - timedelta(days=1) if yesterday_mode else date.today()
    prior = batch.daily_records.filter(date=entry_date).first()
    form = DailyForm(request.POST or None, initial={'date': entry_date})
    if request.method == 'POST':
        if form.is_valid():
            c = form.cleaned_data
            existing = DailyRecord.objects.filter(batch=batch, date=c['date']).first()
            error = None
            if worker and (date.today() - c['date']).days > 1:
                error = 'Workers can record today or yesterday only. Ask your supervisor.'
            elif worker and existing and not _owns_today(existing, request.user):
                error = 'This day was already recorded. Ask your supervisor to correct it.'
            if error:
                form.add_error(None, error)
            else:
                rec = existing or DailyRecord(batch=batch, date=c['date'])
                rec.eggs_collected, rec.avg_egg_weight_g, rec.deaths = c['eggs_collected'], c['avg_egg_weight_g'], c['deaths']
                if batch.track_egg_grades or not worker:
                    rec.cracked, rec.dirty, rec.rejected = c['cracked'], c['dirty'], c['rejected']
                rec.entered_by = request.user
                rec.save()
                msg = f'{batch.label}: {rec.eggs_collected} eggs, {rec.deaths} died'
                if not worker:
                    std = batch.standard(rec.date)
                    tgt = f' (target {std.target_lay_pct}%)' if std and std.target_lay_pct else ''
                    msg = f'{batch.name}: saved. Lay rate {rec.lay_pct()}%{tgt}.'
                if _wants_json(request):
                    return JsonResponse({'ok': True, 'message': msg})
                messages.success(request, msg)
                return redirect(home_url(request.user))
        if _wants_json(request):
            return JsonResponse({'ok': False, 'error': ' '.join(e for es in form.errors.values() for e in es)}, status=400)
    return render(request, 'farm/daily_entry.html', {
        'batch': batch, 'form': form, 'existing': prior, 'worker': worker, 'entry_date': entry_date,
        'is_yesterday': yesterday_mode, 'tray_size': 30,
        'start_weight': (prior or batch.daily_records.first() or None) and (prior or batch.daily_records.first()).avg_egg_weight_g,
        'prefill': {'trays': prior.eggs_collected // 30, 'loose': prior.eggs_collected % 30,
                    'deaths': prior.deaths, 'weight': prior.avg_egg_weight_g,
                    'cracked': prior.cracked, 'dirty': prior.dirty, 'rejected': prior.rejected} if prior else None})


@login_required
def weekly_entry(request, pk):
    batch = _batch_or_403(request, pk)
    if batch is None:
        return HttpResponseForbidden('This batch is not assigned to you.')
    worker = is_worker(request.user)
    if worker and not batch.track_weights:
        return HttpResponseForbidden('The weekly weigh-in is not turned on for this house. Ask your supervisor.')
    form = WeeklyForm(request.POST or None, initial={'week_start': monday(date.today())})
    if request.method == 'POST':
        if form.is_valid():
            c = form.cleaned_data
            existing = WeeklyRecord.objects.filter(batch=batch, week_start=c['week_start']).first()
            error = None
            if worker and (monday(date.today()) - c['week_start']).days > 7:
                error = 'Workers can record this week or last week only. Ask your supervisor.'
            elif worker and existing and not _owns_today(existing, request.user):
                error = 'This week was already recorded. Ask your supervisor to correct it.'
            if error:
                form.add_error(None, error)
            else:
                rec = existing or WeeklyRecord(batch=batch, week_start=c['week_start'])
                rec.avg_body_weight_g, rec.birds_weighed, rec.entered_by = c['avg_body_weight_g'], c.get('birds_weighed'), request.user
                rec.save()
                msg = f'{batch.label}: weekly check, birds weigh {rec.avg_body_weight_g} g'
                if _wants_json(request):
                    return JsonResponse({'ok': True, 'message': msg})
                messages.success(request, msg)
                return redirect(home_url(request.user))
        if _wants_json(request):
            return JsonResponse({'ok': False, 'error': ' '.join(e for es in form.errors.values() for e in es)}, status=400)
    last_w = batch.weekly_records.filter(week_start__lt=monday(date.today())).first()
    return render(request, 'farm/weekly_entry.html', {
        'start_weight': last_w.avg_body_weight_g if last_w else None, 'last_week': last_w,
        'sample': batch.weigh_sample,
        'batch': batch, 'form': form, 'worker': worker, 'week_start': monday(date.today()),
        'existing': batch.weekly_records.filter(week_start=monday(date.today())).first()})


def _int(raw, default=0):
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


@login_required
def recent(request):
    """My entries: a week per page (list) or a month calendar, showing what is filled and what is missing."""
    if not is_worker(request.user):
        return redirect(home_url(request.user))
    today_ = date.today()
    user, worker = request.user, is_worker(request.user)
    batches = list(batches_for(user))
    view = 'calendar' if request.GET.get('view') == 'calendar' else 'list'
    earliest = history.earliest_date(batches, today_)
    ctx = {'view': view, 'today': today_, 'has_batches': bool(batches), 'tray_size': settings.TRAY_SIZE}

    picked = None
    raw_day = request.GET.get('day')
    if raw_day:
        try:
            picked = date.fromisoformat(raw_day)
        except ValueError:
            picked = None
        if picked and not (earliest <= picked <= today_):
            picked = None
    if picked:
        ctx['picked'] = history.build_days(batches, [picked], today_, user.id, worker).get(picked)

    if view == 'list':
        week = history.clamp_week(_int(request.GET.get('week')), earliest, today_)
        days = history.week_days(week, today_)
        built = history.build_days(batches, days, today_, user.id, worker)
        start = monday(today_) - timedelta(days=7 * week)
        ctx.update({
            'days': [built[d] for d in days if built[d]['state'] != 'na'], 'week': week,
            'week_start': start, 'week_end': start + timedelta(days=6),
            'newer': week - 1 if week > 0 else None,
            'older': week + 1 if start > monday(earliest) else None,
            'weekly': history.weekly_rows(batches, start, today_, user.id, worker)})
    else:
        y, m = history.parse_month(request.GET.get('month'), today_)
        if (y, m) > (today_.year, today_.month):
            y, m = today_.year, today_.month
        if (y, m) < (earliest.year, earliest.month):
            y, m = earliest.year, earliest.month
        grid = history.month_grid(y, m)
        all_days = [d for wk in grid for d in wk if d.month == m and d <= today_]
        built = history.build_days(batches, all_days, today_, user.id, worker)
        weeks = [[{'date': d, 'in_month': d.month == m, 'day': built.get(d),
                   'state': built[d]['state'] if d in built else 'future', 'is_today': d == today_,
                   'selected': d == picked} for d in wk] for wk in grid]
        counted = [c for c in built.values() if c['state'] in ('done', 'partial', 'missing')]
        done = sum(c['state'] == 'done' for c in counted)
        missed = sum(c['state'] in ('missing', 'partial') for c in counted)
        py, pm = history.shift_month(y, m, -1)
        ny, nm = history.shift_month(y, m, 1)
        ctx.update({'weeks': weeks, 'month_name': date(y, m, 1).strftime('%B %Y'), 'month_key': f'{y}-{m:02d}',
                    'prev': f'{py}-{pm:02d}' if (py, pm) >= (earliest.year, earliest.month) else None,
                    'next': f'{ny}-{nm:02d}' if (ny, nm) <= (today_.year, today_.month) else None,
                    'done_days': done, 'counted_days': len(counted), 'missed_days': missed})
    ctx['weights'] = history.weight_history(batches)
    return render(request, 'farm/recent_entries.html', ctx)


def _tone(actual, target, amber, red, higher_is_bad=False):
    """Plain status for the scorecard: ok / watch / bad / none."""
    if actual is None or target is None:
        return 'none'
    gap = (float(actual) - float(target)) if higher_is_bad else (float(target) - float(actual))
    return 'ok' if gap <= amber else 'watch' if gap <= red else 'bad'


@login_required
def batch_detail(request, pk):
    """House page for supervisors and owners: scorecard against breed targets, charts and recent days."""
    from bisect import bisect_left

    from . import charts
    if is_worker(request.user):
        return HttpResponseForbidden('Charts and targets are for supervisors and owners.')
    batch = get_object_or_404(Batch, pk=pk)
    td = date.today()
    snap = snapshot(batch)
    since = td - timedelta(days=29)
    days = list(batch.daily_records.filter(date__gte=since).order_by('date'))
    # birds alive on each day, worked out once (not one query per day)
    all_deaths = list(batch.daily_records.order_by('date').values_list('date', 'deaths'))
    dates, run, cum = [], [], 0
    for d_, k in all_deaths:
        dates.append(d_); run.append(cum); cum += k
    alive = lambda d_: batch.placed_count - (run[bisect_left(dates, d_)] if bisect_left(dates, d_) < len(run) else cum)
    labels = [d_.date.strftime('%-d %b') for d_ in days]
    lay = [round(d_.eggs_collected / alive(d_.date) * 100, 1) if alive(d_.date) > 0 else None for d_ in days]
    stds = [batch.standard(d_.date) for d_ in days]
    feeds = {f.date: f for f in batch.feed_records.filter(date__gte=since)}
    gpb = [round(float(feeds[d_.date].feed_kg) * 1000 / alive(d_.date)) if d_.date in feeds and alive(d_.date) > 0 else None for d_ in days]
    wk = list(reversed(list(batch.weekly_records.all()[:12])))
    wk_std = [batch.standard(w.week_start) for w in wk]
    chart_set = [
        {'title': 'Laying rate', 'unit': '%', 'now': lay[-1] if lay else None,
         'target': float(snap['target_lay']) if snap['target_lay'] else None,
         'svg': charts.line_chart(labels, [
             {'values': [float(x.target_lay_pct) if x and x.target_lay_pct else None for x in stds], 'color': charts.GREY, 'dashed': True, 'dots': False},
             {'values': lay, 'color': charts.GREEN}], 'Laying rate against target, last 30 days')},
        {'title': 'Egg weight', 'unit': ' g', 'now': float(days[-1].avg_egg_weight_g) if days else None,
         'target': float(snap['target_egg_weight']) if snap['target_egg_weight'] else None,
         'svg': charts.line_chart(labels, [
             {'values': [float(x.target_egg_weight_g) if x and x.target_egg_weight_g else None for x in stds], 'color': charts.GREY, 'dashed': True, 'dots': False},
             {'values': [float(d_.avg_egg_weight_g) for d_ in days], 'color': charts.GREEN}], 'Egg weight against target, last 30 days')},
        {'title': 'Feed per bird', 'unit': ' g', 'now': next((v for v in reversed(gpb) if v is not None), None), 'target': None,
         'svg': charts.line_chart(labels, [{'values': gpb, 'color': charts.GREEN}], 'Grams of feed per bird per day, last 30 days')},
        {'title': 'Bird weight (weekly)', 'unit': ' g', 'now': wk[-1].avg_body_weight_g if wk else None,
         'target': snap['target_body_weight'],
         'svg': charts.line_chart([w.week_start.strftime('%-d %b') for w in wk], [
             {'values': [x.target_body_weight_g if x else None for x in wk_std], 'color': charts.GREY, 'dashed': True, 'dots': False},
             {'values': [w.avg_body_weight_g for w in wk], 'color': charts.GREEN}], 'Bird weight against target by week')},
    ]
    last7 = [d_ for d_ in days if d_.date > td - timedelta(days=7)]
    eggs7 = sum(d_.eggs_collected for d_ in last7)
    bad7 = sum(d_.bad_eggs for d_ in last7)
    g7 = [v for v, d_ in zip(gpb, days) if v is not None and d_.date > td - timedelta(days=7)]
    light = batch.light_records.first()
    mort_target = float(snap['target_mortality_pct']) if snap['target_mortality_pct'] is not None else None
    score = [
        {'label': 'Laying', 'now': f"{snap['actual_lay']}%" if snap['actual_lay'] is not None else None,
         'target': f"{snap['target_lay']}%" if snap['target_lay'] is not None else None,
         'tone': _tone(snap['actual_lay'], snap['target_lay'], 2, 5)},
        {'label': 'Egg weight', 'now': f"{snap['actual_egg_weight']} g" if snap['actual_egg_weight'] is not None else None,
         'target': f"{snap['target_egg_weight']} g" if snap['target_egg_weight'] is not None else None,
         'tone': _tone(snap['actual_egg_weight'], snap['target_egg_weight'], 1.5, 3)},
        {'label': 'Bird weight', 'now': f"{snap['actual_body_weight']} g" if snap['actual_body_weight'] is not None else None,
         'target': f"{snap['target_body_weight']} g" if snap['target_body_weight'] is not None else None,
         'tone': _tone(snap['actual_body_weight'], snap['target_body_weight'], (snap['target_body_weight'] or 0) * .03, (snap['target_body_weight'] or 0) * .06)},
        {'label': 'Deaths, 7 days', 'now': f"{snap['actual_deaths']} ({snap['actual_mortality_pct']}%)" if snap['actual_mortality_pct'] is not None else None,
         'target': f"{mort_target}%" if mort_target is not None else None,
         'tone': _tone(snap['actual_mortality_pct'], mort_target, (mort_target or 0) * 1.5, (mort_target or 0) * 3, higher_is_bad=True)},
    ]
    extras = [
        {'label': 'Feed per bird, 7 days', 'now': f'{round(sum(g7) / len(g7))} g a day' if g7 else None},
        {'label': 'Bad eggs, 7 days', 'now': f'{round(bad7 * 100 / eggs7, 1)}% of eggs' if eggs7 else None},
        {'label': 'Lights, latest', 'now': f'{light.hours_text} on {light.date:%-d %b}' if light else None},
    ]
    from accounts.team import show_phone
    workers = [w.first_name or show_phone(w.username) for w in batch.workers.filter(is_active=True)]
    return render(request, 'farm/batch.html', {
        'batch': batch, 's': snap, 'score': score, 'extras': extras, 'charts': chart_set, 'workers': workers,
        'recent': [{'d': d_, 'lay': lay[i], 'feed': gpb[i]} for i, d_ in reversed(list(enumerate(days)))][:10]})


def service_worker(request):
    from django.conf import settings
    js = (settings.BASE_DIR / 'static' / 'sw.js').read_text()
    resp = HttpResponse(js, content_type='application/javascript')
    resp['Cache-Control'] = 'no-cache'
    return resp


@login_required
def houses(request):
    """Supervisor/owner: set each house's name, number and how many birds are weighed."""
    if is_worker(request.user):
        return HttpResponseForbidden()
    items = [{'batch': b, 'form': HouseForm(instance=b, prefix=str(b.pk))} for b in Batch.objects.filter(active=True)]
    if request.method == 'POST':
        ok = True
        for it in items:
            f = HouseForm(request.POST, instance=it['batch'], prefix=str(it['batch'].pk))
            if f.is_valid():
                f.save()
            else:
                ok = False
            it['form'] = f
        if ok:
            messages.success(request, 'Saved. Workers see the changes now.')
            return redirect('houses')
    return render(request, 'farm/houses.html', {'items': items})


@login_required
def feed_entry(request, pk):
    batch = _batch_or_403(request, pk)
    if batch is None:
        return HttpResponseForbidden('This batch is not assigned to you.')
    worker = is_worker(request.user)
    if worker and not batch.track_feed:
        return HttpResponseForbidden('Feed is not turned on for this house. Ask your supervisor.')
    yesterday_mode = request.GET.get('day') == 'yesterday'
    entry_date = date.today() - timedelta(days=1) if yesterday_mode else date.today()
    prior = batch.feed_records.filter(date=entry_date).first()
    form = FeedForm(request.POST or None, initial={'date': entry_date})
    if request.method == 'POST':
        if form.is_valid():
            c = form.cleaned_data
            existing = FeedRecord.objects.filter(batch=batch, date=c['date']).first()
            error = None
            if worker and (date.today() - c['date']).days > 1:
                error = 'Workers can record today or yesterday only. Ask your supervisor.'
            elif worker and existing and not _owns_today(existing, request.user):
                error = 'This day was already recorded. Ask your supervisor to correct it.'
            if error:
                form.add_error(None, error)
            else:
                rec = existing or FeedRecord(batch=batch, date=c['date'])
                rec.feed_kg, rec.entered_by = c['feed_kg'], request.user
                rec.save()
                msg = f'{batch.label}: {rec.feed_kg} kg of feed'
                if _wants_json(request):
                    return JsonResponse({'ok': True, 'message': msg})
                messages.success(request, msg)
                return redirect(home_url(request.user))
        if _wants_json(request):
            return JsonResponse({'ok': False, 'error': ' '.join(e for es in form.errors.values() for e in es)}, status=400)
    last = prior or batch.feed_records.first()
    return render(request, 'farm/feed_entry.html', {
        'batch': batch, 'existing': prior, 'entry_date': entry_date, 'is_yesterday': yesterday_mode,
        'live': batch.live_birds(before=entry_date),
        'start_kg': last.feed_kg.normalize() if last else None,
        'value': prior.feed_kg.normalize() if prior else None})


@login_required
def waiting(request):
    """Entries saved on this phone but not yet sent. The list lives in the phone's own storage, so the page is generic."""
    return render(request, 'farm/waiting.html')


@login_required
def note_new(request):
    """Report a problem or leave a note for the supervisor. Safe to send twice (client_id)."""
    batches = batches_for(request.user)
    form = NoteForm(request.POST or None, batches=batches, initial={'client_id': ''})
    if request.method == 'POST':
        if form.is_valid():
            c = form.cleaned_data
            note, created = Note.objects.get_or_create(client_id=c['client_id'], defaults={
                'batch': c['batch'], 'category': c['category'], 'text': c['text'].strip(),
                'urgent': c['urgent'], 'created_by': request.user})
            msg = 'Problem reported. Your supervisor can see it now.'
            if _wants_json(request):
                return JsonResponse({'ok': True, 'message': msg})
            messages.success(request, msg)
            return redirect('notes')
        if _wants_json(request):
            return JsonResponse({'ok': False, 'error': ' '.join(e for es in form.errors.values() for e in es)}, status=400)
    return render(request, 'farm/note_new.html', {'batches': batches, 'categories': Note.CATEGORIES, 'form': form})


@login_required
def notes(request):
    """Workers see what they reported. Supervisors and owners see everything, open first."""
    manager = not is_worker(request.user)
    qs = Note.objects.select_related('batch', 'created_by', 'resolved_by')
    if not manager:
        qs = qs.filter(created_by=request.user)
    items = list(qs[:100])
    return render(request, 'farm/notes.html', {
        'manager': manager, 'open': [n for n in items if not n.resolved], 'done': [n for n in items if n.resolved]})


@login_required
@require_POST
def note_resolve(request, pk):
    if is_worker(request.user):
        return HttpResponseForbidden()
    note = get_object_or_404(Note, pk=pk)
    if not note.resolved:
        note.resolved_at, note.resolved_by = timezone.now(), request.user
        note.save(update_fields=['resolved_at', 'resolved_by'])
    return redirect('notes')


@login_required
def add_actions(request):
    """The big "+" screen: everything a worker can record, in one place."""
    if not is_worker(request.user):
        return redirect(home_url(request.user))
    from .vaccine_views import tasks_for
    batches = list(batches_for(request.user))
    return render(request, 'farm/add.html', {
        'batches': batches, 'feed_batches': [b for b in batches if b.track_feed],
        'weigh_batches': [b for b in batches if b.track_weights],
        'light_batches': [b for b in batches if b.track_lights],
        'vac_open': sum(1 for t in tasks_for(request.user) if t.st in ('overdue', 'due'))})


@login_required
def more(request):
    from flocks.permissions import role
    labels = {'worker': 'Worker', 'supervisor': 'Supervisor', 'owner': 'Owner', 'admin': 'Admin'}
    return render(request, 'farm/more.html', {'worker': is_worker(request.user), 'role_label': labels.get(role(request.user), ''),
                                                'is_owner': role(request.user) in (OWNER, 'admin')})


@login_required
def lights_entry(request, pk):
    batch = _batch_or_403(request, pk)
    if batch is None:
        return HttpResponseForbidden('This batch is not assigned to you.')
    worker = is_worker(request.user)
    if worker and not batch.track_lights:
        return HttpResponseForbidden('Lights are not turned on for this house. Ask your supervisor.')
    yesterday_mode = request.GET.get('day') == 'yesterday'
    entry_date = date.today() - timedelta(days=1) if yesterday_mode else date.today()
    prior = batch.light_records.filter(date=entry_date).first()
    form = LightForm(request.POST or None, initial={'date': entry_date})
    if request.method == 'POST':
        if form.is_valid():
            c = form.cleaned_data
            existing = LightRecord.objects.filter(batch=batch, date=c['date']).first()
            error = None
            if worker and (date.today() - c['date']).days > 1:
                error = 'Workers can record today or yesterday only. Ask your supervisor.'
            elif worker and existing and not _owns_today(existing, request.user):
                error = 'This day was already recorded. Ask your supervisor to correct it.'
            if error:
                form.add_error(None, error)
            else:
                rec = existing or LightRecord(batch=batch, date=c['date'])
                rec.on_time, rec.off_time, rec.entered_by = c['on_time'], c['off_time'], request.user
                rec.save()
                msg = f'{batch.label}: lights {rec.on_time:%H:%M} to {rec.off_time:%H:%M}'
                if _wants_json(request):
                    return JsonResponse({'ok': True, 'message': msg})
                messages.success(request, msg)
                return redirect(home_url(request.user))
        if _wants_json(request):
            return JsonResponse({'ok': False, 'error': ' '.join(e for es in form.errors.values() for e in es)}, status=400)
    last = prior or batch.light_records.first()
    on0 = (prior and prior.on_time) or batch.lights_on_plan or (last and last.on_time)
    off0 = (prior and prior.off_time) or batch.lights_off_plan or (last and last.off_time)
    return render(request, 'farm/lights_entry.html', {
        'batch': batch, 'existing': prior, 'entry_date': entry_date, 'is_yesterday': yesterday_mode,
        'on0': on0.strftime('%H:%M') if on0 else '', 'off0': off0.strftime('%H:%M') if off0 else '',
        'plan_on': batch.lights_on_plan.strftime('%H:%M') if batch.lights_on_plan else '',
        'plan_off': batch.lights_off_plan.strftime('%H:%M') if batch.lights_off_plan else ''})
