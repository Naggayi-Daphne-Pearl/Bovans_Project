"""Pure helpers for the My entries page: week and month windows, and what is filled or missing per day."""
import calendar
from datetime import date, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from flocks.services import monday

from .models import DailyRecord, FeedRecord, LightRecord, Note, WeeklyRecord

STATE_TEXT = {'done': 'All done', 'missing': 'Missing', 'notyet': 'Not yet', 'future': '', 'na': ''}


def earliest_date(batches, today):
    dates = [b.arrival_date for b in batches]
    return min(dates) if dates else today


def clamp_week(offset, earliest, today):
    most = max(0, (monday(today) - monday(earliest)).days // 7)
    return min(max(offset, 0), most)


def week_days(offset, today):
    """Days of the chosen week up to today, newest first."""
    start = monday(today) - timedelta(days=7 * offset)
    return [d for d in sorted((start + timedelta(days=i) for i in range(7)), reverse=True) if d <= today]


def month_grid(year, month):
    return calendar.Calendar(0).monthdatescalendar(year, month)


def day_label(d, today):
    if d == today:
        return 'Today'
    if d == today - timedelta(days=1):
        return 'Yesterday'
    return d.strftime('%A')


def build_days(batches, days, today, user_id, worker):
    """One query for all records in the window. Returns {date: day dict}."""
    batches = list(batches)
    if not days or not batches:
        return {}
    recs = {(r.batch_id, r.date): r for r in
            DailyRecord.objects.filter(batch__in=batches, date__gte=min(days), date__lte=max(days))}
    feeds = {(r.batch_id, r.date): r for r in
             FeedRecord.objects.filter(batch__in=batches, date__gte=min(days), date__lte=max(days))}
    lights = {(r.batch_id, r.date): r for r in
              LightRecord.objects.filter(batch__in=batches, date__gte=min(days), date__lte=max(days))}
    nq = Note.objects.filter(created_at__date__gte=min(days), created_at__date__lte=max(days)).filter(
        Q(batch__in=batches) | Q(batch__isnull=True)).select_related('batch')
    if worker:
        nq = nq.filter(created_by_id=user_id)
    notes = {}
    for n in nq:
        notes.setdefault(timezone.localtime(n.created_at).date(), []).append(n)
    out = {}
    for d in days:
        rows, n_done, n_app = [], 0, 0
        age = (today - d).days
        for b in batches:
            if d < b.arrival_date:
                continue
            n_app += 1
            rec = recs.get((b.pk, d))
            owns = bool(rec and rec.entered_by_id == user_id and rec.date == today)
            allowed_day = age <= settings.WORKER_BACKFILL_DAYS  # same catch-up window for everyone in this view
            row = {'batch': b, 'rec': rec, 'state': 'done' if rec else 'missing',
                   'can_change': bool(rec and d == today and (owns or not worker)),
                   'can_enter': bool(not rec and 0 <= age and allowed_day),
                   'yesterday': age == 1, 'feed': feeds.get((b.pk, d)),
                   'can_feed': b.track_feed and 0 <= age <= settings.WORKER_BACKFILL_DAYS,
                   'show_feed': b.track_feed or bool(feeds.get((b.pk, d))),
                   'light': lights.get((b.pk, d)),
                   'can_light': b.track_lights and 0 <= age <= settings.WORKER_BACKFILL_DAYS}
            if rec:
                n_done += 1
                row['trays'], row['loose'] = divmod(rec.eggs_collected, settings.TRAY_SIZE)
            rows.append(row)
        if d > today or not n_app:
            state = 'future' if d > today else 'na'
        elif n_done == n_app:
            state = 'done'
        elif n_done == 0:
            state = 'notyet' if d == today else 'missing'
        else:
            state = 'partial'
        text = STATE_TEXT.get(state, '')
        if state == 'partial':
            text = f'{n_app - n_done} missing'
        out[d] = {'date': d, 'label': day_label(d, today), 'rows': rows, 'state': state, 'text': text,
                  'missing': n_app - n_done if n_app else 0, 'notes': notes.get(d, [])}
    return out


def weekly_rows(batches, week_start, today, user_id, worker):
    """Per house: the weekly weight record for that week, or missing."""
    from django.utils import timezone
    batches = list(batches)
    recs = {r.batch_id: r for r in WeeklyRecord.objects.filter(batch__in=batches, week_start=week_start)}
    current = week_start == monday(today)
    rows = []
    for b in batches:
        if week_start + timedelta(days=6) < b.arrival_date or not b.track_weights:
            continue
        rec = recs.get(b.pk)
        mine_today = bool(rec and rec.entered_by_id == user_id and timezone.localtime(rec.entered_at).date() == today)
        rows.append({'batch': b, 'rec': rec, 'current': current,
                     'can_change': bool(rec and current and (mine_today or not worker)),
                     'can_enter': bool(not rec and current)})
    return rows


def weight_history(batches, per_house=8):
    batches = list(batches)
    qs = WeeklyRecord.objects.filter(batch__in=batches).order_by('-week_start')[:per_house * max(1, len(batches))]
    by = {b.pk: [] for b in batches}
    for r in qs:
        if len(by[r.batch_id]) < per_house:
            by[r.batch_id].append(r)
    return [{'batch': b, 'rows': by[b.pk]} for b in batches if by[b.pk]]


def parse_month(raw, today):
    try:
        y, m = (int(x) for x in raw.split('-'))
        date(y, m, 1)
        return y, m
    except (ValueError, AttributeError):
        return today.year, today.month


def shift_month(y, m, delta):
    n = y * 12 + (m - 1) + delta
    return n // 12, n % 12 + 1
