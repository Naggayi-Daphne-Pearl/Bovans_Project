"""In-app reminders. Nothing is stored: a reminder is simply a job that is past its deadline and not done,
so it disappears the moment the job is recorded and can never go stale.

Escalation: the worker sees it when the deadline passes, the supervisor after SUPERVISOR_AFTER_MIN,
the owner after OWNER_AFTER_MIN. WhatsApp later reuses overdue_jobs() and ReminderLog (send once per job)."""
from datetime import datetime, time

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from flocks.services import monday

# deadlines (Africa/Kampala), tuned in settings.py with REMINDER_TIMES
DEFAULT_TIMES = {'daily': time(10, 0), 'feed': time(12, 0), 'lights': time(18, 30), 'weekly': time(10, 0)}
LABELS = {'daily': 'Eggs', 'feed': 'Feed', 'lights': 'Lights', 'weekly': 'Weigh birds'}
URLS = {'daily': 'daily', 'feed': 'feed', 'lights': 'lights', 'weekly': 'weekly'}


def now():
    return timezone.localtime()


def deadline(kind):
    return getattr(settings, 'REMINDER_TIMES', DEFAULT_TIMES).get(kind, DEFAULT_TIMES[kind])


def late_text(minutes):
    h, m = divmod(minutes, 60)
    return f'{h} h late' if h and not m else f'{h} h {m} min late' if h else f'{m} min late'


def overdue_jobs(batches, at=None):
    """Jobs past their deadline today and still not recorded. One query per record type, not per house."""
    from records.models import DailyRecord, FeedRecord, LightRecord, WeeklyRecord
    from records.views import weekly_due
    at = at or now()
    td = at.date()
    batches = list(batches)
    ids = [b.pk for b in batches]
    done = {
        'daily': set(DailyRecord.objects.filter(batch_id__in=ids, date=td).values_list('batch_id', flat=True)),
        'feed': set(FeedRecord.objects.filter(batch_id__in=ids, date=td).values_list('batch_id', flat=True)),
        'lights': set(LightRecord.objects.filter(batch_id__in=ids, date=td).values_list('batch_id', flat=True)),
        'weekly': set(WeeklyRecord.objects.filter(batch_id__in=ids, week_start=monday(td)).values_list('batch_id', flat=True)),
    }
    out = []
    for b in batches:
        wanted = [('daily', True), ('feed', b.track_feed), ('lights', b.track_lights),
                  ('weekly', b.track_weights and weekly_due(td))]
        for kind, on in wanted:
            if not on or b.pk in done[kind]:
                continue
            due = timezone.make_aware(datetime.combine(td, deadline(kind)), at.tzinfo)
            late = int((at - due).total_seconds() // 60)
            if late < 0:
                continue
            out.append({'kind': kind, 'label': LABELS[kind], 'batch': b, 'late': late, 'late_text': late_text(late),
                        'due_text': f'{deadline(kind):%-I:%M %p}'.lower(), 'date': (monday(td) if kind == 'weekly' else td).isoformat(),
                        'href': reverse(URLS[kind], args=[b.pk])})
    out.sort(key=lambda j: (-j['late'], j['batch'].pk))
    return out


def for_role(jobs, role_name):
    """Which of the overdue jobs this role is told about."""
    if role_name in ('worker',):
        return jobs
    after = settings.REMINDER_SUPERVISOR_AFTER_MIN if role_name == 'supervisor' else settings.REMINDER_OWNER_AFTER_MIN
    return [j for j in jobs if j['late'] >= after]
