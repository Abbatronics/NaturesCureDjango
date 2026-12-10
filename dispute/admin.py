from django.contrib import admin
from django.utils.html import format_html
from .models import Dispute, Wallet

@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ['user', 'balance', 'updated_at']
    search_fields = ['user__username', 'user__email']

@admin.register(Dispute)
class DisputeAdmin(admin.ModelAdmin):
    list_display = ['user', 'order_number', 'order_total', 'refund_method', 'status', 'refund_button']
    list_filter = ['status', 'refund_method', 'reason']
    search_fields = ['user__username', 'product_name', 'order_number']
    list_per_page = 20

    def refund_button(self, obj):
        if obj.status == 'refunded':
            return "✅ Refunded"
        url = f"/dispute/mark_refunded/{obj.id}/"
        return format_html(
            '<a href="{}" style="background:#28a745; color:white; padding:6px 10px; border-radius:5px; font-weight:bold; text-decoration:none; white-space:nowrap; display:inline-block;">💰 Refund</a>',
            url
        )
    refund_button.short_description = "Action"