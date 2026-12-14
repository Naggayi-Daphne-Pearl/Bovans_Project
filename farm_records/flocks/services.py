"""Computes the 10 tracked parameters for a batch (see plan)."""
from datetime import date, timedelta

from django.db.models import Sum


def monday(d):
    return d - timedelta(days=d.weekday())


def status(actual, target, amber=2, red=5):
    """Colour for a value where lower than target is bad (lay %, weights)."""
    if actual is None or target is None:
        return 'secondary'
    gap = float(target) - float(actual)
    return 'success' if gap <= amber else 'warning' if gap <= red else 'danger'


def snapshot(batch, today=None):
    today = today or date.today()
    std = batch.standard(today)
    daily = batch.daily_records.filter(date__lte=today).first()
    weekly = batch.weekly_records.filter(week_start__lte=today).first()
    live = batch.live_birds()
    week_ago = today - timedelta(days=7)
    deaths_7d = batch.daily_records.filter(date__gt=week_ago, date__lte=today).aggregate(t=Sum('deaths'))['t'] or 0
    mort_pct = round(deaths_7d / (live + deaths_7d) * 100, 2) if live + deaths_7d else None
    lay = daily.lay_pct() if daily else None
    return {
        'age_days': batch.age_days(today), 'age_week': batch.age_week(today),
        'phase': batch.phase(today), 'live': live,
        'actual_body_weight': weekly.avg_body_weight_g if weekly else None,
        'target_body_weight': std.target_body_weight_g if std else None,
        'target_lay': std.target_lay_pct if std else None,
        'actual_lay': lay, 'lay_date': daily.date if daily else None,
        'actual_mortality_pct': mort_pct, 'actual_deaths': deaths_7d,
        'target_mortality_pct': std.target_weekly_mortality_pct if std else None,
        'target_egg_weight': std.target_egg_weight_g if std else None,
        'actual_egg_weight': daily.avg_egg_weight_g if daily else None,
        'lay_status': status(lay, std.target_lay_pct if std else None),
        'daily_done': batch.daily_records.filter(date=today).exists(),
        'weekly_done': batch.weekly_records.filter(week_start=monday(today)).exists(),
    }
