from django.db import models

from flocks.models import Batch


class ReminderLog(models.Model):
    DAILY, WEEKLY = 'daily', 'weekly'
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE)
    kind = models.CharField(max_length=10, choices=[(DAILY, 'Daily'), (WEEKLY, 'Weekly')])
    due_date = models.DateField()
    channel = models.CharField(max_length=20)  # in_app | whatsapp
    status = models.CharField(max_length=20, default='sent')
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('batch', 'kind', 'due_date', 'channel')
