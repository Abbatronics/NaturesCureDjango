from django.urls import path
from . import views

urlpatterns = [
    path('send/', views.send_message_page, name='send_message'),
    path('cron/send-scheduled/', views.cron_send_scheduled, name='cron_send_scheduled'),
]