from django.contrib import admin
from .models import Customer, MarketingMessage

from django.contrib import admin
from django.utils import timezone
from .models import MarketingMessage, Customer
from .tasks import send_marketing_message

@admin.register(MarketingMessage)
class MarketingMessageAdmin(admin.ModelAdmin):
    list_display = ('subject', 'send_at', 'is_sent', 'sent_to_count', 'created_at')
    filter_horizontal = ('products',)
    actions = ['send_now', 'schedule_it']

    def send_now(self, request, queryset):
        for obj in queryset:
            send_marketing_message.delay(obj.id)
        self.message_user(request, f"{queryset.count()} campaign(s) sending now!")
    send_now.short_description = "Send Now to All Users"

    def schedule_it(self, request, queryset):
        for obj in queryset:
            if obj.send_at:
                send_marketing_message.apply_async(args=[obj.id], eta=obj.send_at)
                self.message_user(request, f"Scheduled for {obj.send_at}")
            else:
                self.message_user(request, "Pick send_at date/time first!", level='error')
    schedule_it.short_description = "Schedule for send_at time"

@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('email', 'name', 'created_at')
    search_fields = ('email', 'name')