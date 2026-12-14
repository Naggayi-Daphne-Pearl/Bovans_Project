"""Excel export of the farm's records for the owner."""
from datetime import date, timedelta
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from flocks.models import Batch
from flocks.permissions import ADMIN, OWNER, role
from flocks.services import snapshot

from .models import DailyRecord, FeedRecord, LightRecord, Note, VaccineTask, WeeklyRecord

HEAD = PatternFill('solid', fgColor='16794A')
MAX_DAYS = 366


def safe(v):
    """Text typed by workers must never run as an Excel formula."""
    if isinstance(v, str) and v[:1] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + v
    return v


def _name(u):
    from accounts.team import show_phone
    return safe((u.first_name or show_phone(u.username)) if u else '')


def _sheet(wb, title, header, rows, widths=None):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = HEAD
        c.alignment = Alignment(vertical='center', wrap_text=True)
    for r in rows:
        ws.append([safe(v) for v in r])
    ws.freeze_panes = 'A2'
    for i, h in enumerate(header, 1):
        longest = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:200] if r[i - 1] is not None])
        ws.column_dimensions[get_column_letter(i)].width = min(max(11, longest + 2), 45)
    return ws


def parse_range(request):
    today = date.today()
    try:
        end = date.fromisoformat(request.GET.get('to', ''))
    except ValueError:
        end = today
    try:
        start = date.fromisoformat(request.GET.get('from', ''))
    except ValueError:
        start = end - timedelta(days=29)
    end = min(end, today)
    if start > end:
        start = end
    start = max(start, end - timedelta(days=MAX_DAYS - 1))
    return start, end


def build_workbook(start, end):
    from accounts.team import show_phone
    batches = list(Batch.objects.filter(active=True).order_by('house_number', 'name'))
    wb = Workbook()
    wb.remove(wb.active)
    today = date.today()

    summary = []
    for b in batches:
        s = snapshot(b, today)
        summary.append([b.short_name, b.breed_label, b.arrival_date, s['age_week'], b.placed_count, s['live'],
                        s['actual_lay'], float(s['target_lay']) if s['target_lay'] is not None else None,
                        float(s['actual_egg_weight']) if s['actual_egg_weight'] is not None else None,
                        float(s['target_egg_weight']) if s['target_egg_weight'] is not None else None,
                        s['actual_body_weight'], s['target_body_weight'], s['actual_deaths'],
                        ', '.join(w.first_name or show_phone(w.username) for w in b.workers.filter(is_active=True))])
    _sheet(wb, 'Summary', ['House', 'Breed', 'Arrived', 'Week', 'Birds placed', 'Birds alive', 'Laying % (latest)', 'Laying % target',
                           'Egg weight g (latest)', 'Egg weight g target', 'Bird weight g (latest)', 'Bird weight g target',
                           'Deaths, last 7 days', 'Workers'], summary)

    daily = []
    for b in batches:
        gone = sum(DailyRecord.objects.filter(batch=b, date__lt=start).values_list('deaths', flat=True))
        feeds = {f.date: f for f in FeedRecord.objects.filter(batch=b, date__range=(start, end))}
        lights = {x.date: x for x in LightRecord.objects.filter(batch=b, date__range=(start, end))}
        for r in DailyRecord.objects.filter(batch=b, date__range=(start, end)).select_related('entered_by').order_by('date'):
            alive = b.placed_count - gone
            gone += r.deaths
            f, lt = feeds.get(r.date), lights.get(r.date)
            daily.append([r.date, b.short_name, r.eggs_collected, round(r.eggs_collected / alive * 100, 1) if alive > 0 else None,
                          float(r.avg_egg_weight_g), r.cracked, r.dirty, r.rejected, r.good_eggs, r.deaths, alive,
                          float(f.feed_kg) if f else None, round(float(f.feed_kg) * 1000 / alive) if f and alive > 0 else None,
                          lt.hours_text if lt else None, _name(r.entered_by)])
    ws = _sheet(wb, 'Daily', ['Date', 'House', 'Eggs', 'Laying %', 'Egg weight g', 'Cracked', 'Dirty', 'Soft/odd', 'Good eggs', 'Deaths',
                              'Birds alive', 'Feed kg', 'Feed g per bird', 'Light hours', 'Entered by'], daily)
    for row in ws.iter_rows(min_row=2, max_col=1):
        row[0].number_format = 'yyyy-mm-dd'

    weekly = [[w.week_start, w.batch.short_name, w.avg_body_weight_g, w.birds_weighed, _name(w.entered_by)]
              for w in WeeklyRecord.objects.filter(batch__in=batches, week_start__range=(start - timedelta(days=6), end))
              .select_related('batch', 'entered_by').order_by('week_start', 'batch__house_number')]
    ws = _sheet(wb, 'Bird weights', ['Week of', 'House', 'Average weight g', 'Birds weighed', 'Entered by'], weekly)
    for row in ws.iter_rows(min_row=2, max_col=1):
        row[0].number_format = 'yyyy-mm-dd'

    vac = []
    for t in VaccineTask.objects.filter(batch__in=batches).select_related('batch', 'record').order_by('batch__house_number', 'due_age_days'):
        rec = getattr(t, 'record', None)
        vac.append([t.batch.short_name, t.name, t.get_kind_display() if t.kind else '', t.get_route_display() if t.route else '',
                    t.due_date(), t.status(today), rec.given_date if rec else None, rec.expiry_date if rec else None])
    ws = _sheet(wb, 'Vaccinations', ['House', 'Vaccine', 'Type', 'Route', 'Due', 'Status', 'Given on', 'Batch expiry'], vac)
    for row in ws.iter_rows(min_row=2, min_col=5, max_col=8):
        for c in row:
            c.number_format = 'yyyy-mm-dd'

    notes = [[n.created_at.date(), n.where, n.get_category_display(), 'Yes' if n.urgent else '', n.text, _name(n.created_by),
              'Resolved' if n.resolved_at else 'Open'] for n in
             Note.objects.filter(created_at__date__range=(start, end)).select_related('batch', 'created_by').order_by('-created_at')]
    ws = _sheet(wb, 'Problems', ['Date', 'Where', 'Type', 'Urgent', 'Details', 'Reported by', 'Status'], notes)
    for row in ws.iter_rows(min_row=2, max_col=1):
        row[0].number_format = 'yyyy-mm-dd'
    return wb


@login_required
def export_page(request):
    if role(request.user) not in (OWNER, ADMIN):
        return HttpResponseForbidden('Only the owner can export the farm records.')
    start, end = parse_range(request)
    if request.GET.get('download'):
        buf = BytesIO()
        build_workbook(start, end).save(buf)
        resp = HttpResponse(buf.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp['Content-Disposition'] = f'attachment; filename="farm-records-{start}-to-{end}.xlsx"'
        resp['Cache-Control'] = 'no-store'
        return resp
    return render(request, 'farm/export.html', {'start': start, 'end': end, 'today': date.today(),
                                                'days': (end - start).days + 1})
