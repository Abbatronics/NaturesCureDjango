import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

app = Celery('config')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()

# Check every 1 minute for scheduled campaigns
app.conf.beat_schedule = {
    'check-scheduled-campaigns-every-minute': {
        'task': 'marketing.tasks.check_scheduled_campaigns',
        'schedule': 60.0,
    },
}

@app.task(bind=True)
def debug_task(self):
    print(f'Request: {self.request!r}')