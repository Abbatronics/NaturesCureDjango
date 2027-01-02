from django.contrib import admin
from django.utils.html import format_html
from .models import Category, Product, ProductVariant, Coupon, Order, OrderItem, Cart, CartItem, FlashSale, FlashSaleItem, Brand, HeroBanner, Review, Notification
from django.contrib import messages
from django.shortcuts import render, redirect
from django.urls import path
from .importer import run_import
LOW_STOCK_LIMIT = 5

class LowStockFilter(admin.SimpleListFilter):
    title = 'Stock status'
    parameter_name = 'stock_status'
    def lookups(self, request, model_admin):
        return [('low', 'Low stock - 5 or less'), ('out', 'Out of stock - 0'), ('ok', 'OK - More than 5')]
    def queryset(self, request, queryset):
        if self.value() == 'low':
            return queryset.filter(stock__lte=LOW_STOCK_LIMIT, stock__gt=0)
        if self.value() == 'out':
            return queryset.filter(stock__lte=0)
        if self.value() == 'ok':
            return queryset.filter(stock__gt=LOW_STOCK_LIMIT)
        return queryset

def stock_badge_html(stock):
    base = "display:inline-block; white-space:nowrap; font-size:12px; line-height:1.4; padding:3px 8px; border-radius:12px;"
    if stock <= 0:
        return format_html('<b style="color:white; background:#dc3545; {}">OUT OF STOCK</b>', base)
    if stock <= LOW_STOCK_LIMIT:
        return format_html('<b style="color:white; background:#ff9800; {}">Only {} left</b>', base, stock)
    return format_html('<span style="display:inline-block; white-space:nowrap; color:#28a745; font-weight:bold; font-size:12px;">{} in stock</span>', stock)

class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1
    autocomplete_fields = ['product']

from django.db.models import Count

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['image_thumb', 'full_name', 'parent', 'slug', 'product_count']
    list_filter = ['parent']
    search_fields = ['name']
    prepopulated_fields = {'slug': ('name',)}
    list_per_page = 50
    autocomplete_fields = ['parent']

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _product_count=Count('product', distinct=True)
        )

    def product_count(self, obj):
        return obj._product_count
    product_count.short_description = 'Products'
    product_count.admin_order_field = '_product_count'

    def full_name(self, obj):
        return obj.get_full_path()
    full_name.short_description = "Full Path - Parent > Child > Grand-Child..."

    def image_thumb(self, obj):
        img = getattr(obj, 'image', None) or getattr(obj, 'icon', None) or getattr(obj, 'banner', None) or getattr(obj, 'cover', None)
        if img:
            try:
                url = img.url
            except Exception:
                url = str(img)
            return format_html('<img src="{}" style="width:50px; height:50px; object-fit:contain; background:#fff; border-radius:8px;" />', url)
        return format_html('<span style="color:#999;">{}</span>', 'No image')
    image_thumb.short_description = 'Image'
    
@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['image_thumb', 'name', 'category', 'price', 'stock', 'stock_badge', 'is_flash_sale', 'is_best_seller','is_active', 'is_new', 'show_in_beauty', 'beauty_section']
    # FIX: is_flash_sale REMOVED from list_editable - list_editable uses queryset.update() and NEVER calls Product.save(), so tick from list would never create FlashSaleItem. Tick it inside Product detail page only.
    list_editable = ['show_in_beauty', 'beauty_section', 'is_active', 'is_best_seller', 'is_new', 'is_flash_sale', 'price', 'stock']
    list_filter = ['category', 'is_flash_sale', 'show_in_beauty', LowStockFilter]
    search_fields = ['name']
    prepopulated_fields = {'slug': ('name',)}
    inlines = [ProductVariantInline]
    ordering = ['stock']
    list_per_page = 5
    autocomplete_fields = ['category']
    # FIX: Always call save() even from admin, so sync runs
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
    def stock_badge(self, obj):
        return stock_badge_html(obj.stock)
    stock_badge.short_description = 'Stock Alert'
    def image_thumb(self, obj):
        if getattr(obj, 'image', None):
            return format_html('<img src="{}" style="width:50px; height:50px; object-fit:contain; background:#fff; border-radius:8px;" />', obj.image.url)
        return format_html('<span style="color:#999;">{}</span>', 'No image')
    image_thumb.short_description = 'Image'

    change_list_template = "admin/store/product/change_list.html"

    def get_urls(self):
        return [path("import/", self.admin_site.admin_view(self.import_view),
                     name="store_product_import")] + super().get_urls()

    def import_view(self, request):
        if request.method == "POST":
            try:
                report = run_import(request.FILES.get("categories"), request.FILES.get("products"),
                                    request.FILES.get("variants"), request.FILES.get("images"))
                messages.success(request, " | ".join(report))
            except Exception as e:
                messages.error(request, f"Import failed: {e}")
            return redirect("..")
        return render(request, "admin/store_import.html",
                      {**self.admin_site.each_context(request), "title": "Import Categories / Products"})

@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ['product', 'form', 'flavor', 'strength', 'pack_size', 'price', 'stock', 'stock_badge']
    list_filter = ['form', 'flavor', LowStockFilter]
    ordering = ['stock']
    list_per_page = 20
    search_fields = ['product__name']
    autocomplete_fields = ['product']
    def stock_badge(self, obj):
        return stock_badge_html(obj.stock)
    stock_badge.short_description = 'Stock Alert'

@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ('code', 'discount_type', 'value', 'min_spend', 'max_discount', 'active', 'used_count', 'usage_limit', 'valid_to')
    list_filter = ('active', 'discount_type')
    search_fields = ('code', 'description')
    list_editable = ('active', 'value')
    list_per_page = 20

class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product_name', 'variant', 'price', 'quantity', 'subtotal')
    can_delete = False
    autocomplete_fields = []

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'customer_name', 'phone', 'state', 'total', 'payment_method', 'payment_status', 'status', 'payment_reference', 'stock_restored', 'created_at')
    list_filter = ('status', 'payment_status', 'payment_method', 'state', 'stock_restored')
    search_fields = ('order_number', 'customer_name', 'phone', 'address', 'payment_reference')
    list_editable = ('status', 'payment_status')
    list_per_page = 20
    # date_hierarchy = 'created_at'
    inlines = [OrderItemInline]
    readonly_fields = ('order_number', 'created_at', 'updated_at', 'stock_restored', 'payment_reference')
    fieldsets = (
        ("Customer Info", {"fields": ("order_number", "customer_name", "phone", "email", "created_at", "updated_at")}),
        ("🚚 SHIPPING ADDRESS - DELIVER TO THIS ADDRESS", {"fields": ("address", "state", "note"), "description": "Copy this address for rider. Na here customer want make you deliver."}),
        ("Money & Payment", {"fields": ("payment_method", "payment_status", "payment_reference", "subtotal", "shipping_fee", "extra_discount", "coupon_code", "coupon_discount", "total")}),
        ("Order Status", {"fields": ("status", "stock_restored"), "description": "No.2 - stock_restored tick means stock was already returned when you cancelled. Don't return twice."}),
    )
    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "address" in form.base_fields:
            form.base_fields["address"].widget.attrs["style"] = "width:100%; height:60px; font-size:15px; font-weight:700;"
        return form

@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ['name', 'is_active', 'is_dark_logo', 'order']
    list_editable = ['is_active', 'is_dark_logo', 'order']
    search_fields = ['name']
    list_per_page = 20

@admin.register(HeroBanner)
class HeroBannerAdmin(admin.ModelAdmin):
    list_display = ('title', 'order', 'is_active', 'created_at')
    list_editable = ('order', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('title',)
    list_per_page = 20

@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ["session_key", "created_at", "total_count"]
    list_per_page = 20
    search_fields = ["session_key"]

@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ["product", "cart", "quantity", "size", "color"]
    list_per_page = 20
    search_fields = ["product__name"]
    autocomplete_fields = ["product"]

class FlashSaleItemInline(admin.TabularInline):
    model = FlashSaleItem
    extra = 1
    readonly_fields = ['sold_count']
    autocomplete_fields = ['product']

@admin.register(FlashSale)
class FlashSaleAdmin(admin.ModelAdmin):
    list_display = ('banner_thumb', 'title', 'code', 'icon_theme', 'is_active', 'start_at', 'end_at')
    list_filter = ('icon_theme', 'is_active')
    search_fields = ('title', 'code')
    list_per_page = 20
    inlines = [FlashSaleItemInline]

    def banner_thumb(self, obj):
        if obj.banner_image:
            return format_html('<img src="{}" style="width:120px;height:60px;object-fit:cover;border-radius:8px;" />', obj.banner_image.url)
        if obj.image:
            return format_html('<img src="{}" style="width:120px;height:60px;object-fit:cover;border-radius:8px;opacity:0.6;" />', obj.image.url)
        return format_html('<span style="color:red;font-weight:bold;">{}</span>', 'NO BANNER - will show product image!')
    banner_thumb.short_description = 'Banner Background'

@admin.register(FlashSaleItem)
class FlashSaleItemAdmin(admin.ModelAdmin):
    list_display = ('flash_sale', 'product', 'sale_price', 'promo_stock', 'sold_count')
    list_filter = ('flash_sale',)
    search_fields = ('product__name',)
    autocomplete_fields = ['product', 'flash_sale']
    list_per_page = 20

@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ['product', 'name', 'rating', 'is_approved', 'created_at']
    list_filter = ['rating', 'is_approved', 'product']
    search_fields = ['product__name', 'name', 'comment']
    list_editable = ['is_approved']
    list_per_page = 20
    autocomplete_fields = ['product']

@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'email', 'phone', 'order_number', 'is_read', 'created_at')
    list_filter = ('is_read', 'created_at')
    search_fields = ('title', 'email', 'phone', 'order_number', 'message')
    ordering = ('-created_at',)
    readonly_fields = ('created_at',)
    list_per_page = 20