from .permissions import home_url, is_worker

TABS = {
    'worker_home': 'today', 'supervisor_home': 'today', 'owner_home': 'today', 'batch': 'today', 'vaccines': 'vaccines', 'vaccine_given': 'vaccines', 'vaccine_plan': 'vaccines',
    'add': 'add', 'recent': 'entries', 'notes': 'notes', 'note_new': 'notes', 'team': 'team', 'team_new': 'team', 'team_edit': 'team',
}


def nav(request):
    """Which bottom tabs to show and which one is active."""
    u = getattr(request, 'user', None)
    if not u or not u.is_authenticated:
        return {}
    name = getattr(getattr(request, 'resolver_match', None), 'url_name', '') or ''
    return {'nav_worker': is_worker(u), 'nav_active': TABS.get(name, 'more'), 'home_url': home_url(u)}
