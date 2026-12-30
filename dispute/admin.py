from django.contrib import admin
from django.utils.html import format_html
from .models import Dispute, Wallet, WalletTransaction

@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ['user', 'balance', 'updated_at']
    search_fields = ['user__email', 'user__full_name', 'user__phone']
    readonly_fields = ['balance', 'updated_at']

@admin.register(WalletTransaction)
class WalletTransactionAdmin(admin.ModelAdmin):
    list_display = ['user', 'transaction_type', 'amount', 'description', 'order', 'created_at']
    list_filter = ['transaction_type', 'created_at']
    search_fields = ['user__email', 'user__full_name', 'description', 'order__order_number']
    readonly_fields = ['user', 'amount', 'transaction_type', 'description', 'order', 'created_at']
    list_per_page = 30

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(Dispute)
class DisputeAdmin(admin.ModelAdmin):
    list_display = ['user', 'order_number', 'order_total', 'refund_method', 'status', 'refund_button']
    list_filter = ['status', 'refund_method', 'reason']
    search_fields = ['user__email', 'user__full_name', 'product_name', 'order_number']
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