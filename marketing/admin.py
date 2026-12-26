import threading

from django.contrib import admin, messages
from .models import Customer, MarketingMessage
from .tasks import send_marketing_message

def _send_in_background(campaign_id):
    try:
        send_marketing_message(campaign_id)
    except Exception as e:
        print(f"Marketing send failed {campaign_id}: {e}")

@admin.register(MarketingMessage)
class MarketingMessageAdmin(admin.ModelAdmin):
    list_display = ('subject', 'send_at', 'is_sent', 'sent_to_count', 'created_at')
    filter_horizontal = ('products',)
    actions = ['send_now', 'schedule_it']

    def send_now(self, request, queryset):
        for obj in queryset:
            threading.Thread(
                target=_send_in_background,
                args=(obj.id,),
                daemon=True,
            ).start()
        self.message_user(request, f"{queryset.count()} campaign(s) sending now!")
    send_now.short_description = "Send Now to All Users"

    def schedule_it(self, request, queryset):
        for obj in queryset:
            if obj.send_at:
                # Cron job go pick am when time reach
                obj.is_sent = False
                obj.save(update_fields=['is_sent'])
                self.message_user(request, f"Scheduled for {obj.send_at}")
            else:
                self.message_user(
                    request,
                    "Pick send_at date/time first!",
                    level=messages.ERROR,
                )
    schedule_it.short_description = "Schedule for send_at time"

@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('email', 'name', 'created_at')
    search_fields = ('email', 'name')