"""Role helpers. Roles are Django Groups; superusers are 'admin'. Unknown users fall back to the
least-privileged role (worker with no batches), so a missing group never grants access."""
from .models import Batch

WORKER, SUPERVISOR, OWNER, ADMIN = 'worker', 'supervisor', 'owner', 'admin'


def role(user):
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return ADMIN
    names = {n.lower() for n in user.groups.values_list('name', flat=True)}
    for r in (OWNER, SUPERVISOR, WORKER):
        if r in names:
            return r
    return WORKER


def is_worker(user):
    return role(user) == WORKER


def batches_for(user):
    if role(user) in (ADMIN, OWNER, SUPERVISOR):
        return Batch.objects.filter(active=True)
    return user.assigned_batches.filter(active=True)


def can_access_batch(user, batch):
    return batches_for(user).filter(pk=batch.pk).exists()
