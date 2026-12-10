from django.contrib import admin
from django.utils.html import format_html
from .models import WholesaleProduct

@admin.register(WholesaleProduct)
class WholesaleProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'carton_price', 'sold_count', 'is_new', 'is_best_seller', 'is_active']
    list_filter = ['category', 'is_active', 'is_new', 'is_best_seller']
    search_fields = ['name']
    list_editable = ['is_new', 'is_best_seller']  # tick quickly in list
    list_per_page = 20  # 20 per page, then Page 2, 3...
    autocomplete_fields = ['category']  # Category dropdown = type to search
    prepopulated_fields = {'slug': ('name',)}
    ordering = ['stock_cartons']

    def stock_badge(self, obj):
        if obj.stock_cartons <= 0:
            return format_html('<b style="color:white; background:#dc3545; padding:3px 8px; border-radius:12px;">OUT OF STOCK</b>')
        if obj.stock_cartons <= 5:
            return format_html('<b style="color:white; background:#ff9800; padding:3px 8px; border-radius:12px;">Only {} cartons left</b>', obj.stock_cartons)
        return format_html('<span style="color:#28a745; font-weight:bold;">{} cartons</span>', obj.stock_cartons)
    stock_badge.short_description = 'Stock Alert'

    def image_thumb(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="width:50px; height:50px; object-fit:cover; border-radius:8px;" />', obj.image.url)
        return 'No image'