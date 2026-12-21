from django.shortcuts import redirect
from django.urls import reverse

MUST_CHANGE = 'must_change_password'


class RequirePasswordMiddleware:
    """A supervisor or owner who logged in with a short PIN can do nothing until they choose a password."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.session.get(MUST_CHANGE) and request.user.is_authenticated:
            allowed = {reverse('password'), reverse('logout'), reverse('healthz'), reverse('sw')}
            if request.path not in allowed:
                return redirect('password')
        return self.get_response(request)
