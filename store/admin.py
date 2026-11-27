from django.contrib import admin
from .models import Category, Product, ProductVariant, Coupon, Order, OrderItem, Cart, CartItem, FlashSale, FlashSaleItem

# ============ YOUR OLD ONES - I NO TOUCH AM ============

class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['full_name', 'parent', 'slug']
    list_filter = ['parent']
    search_fields = ['name']
    prepopulated_fields = {'slug': ('name',)}

    def full_name(self, obj):
        return obj.get_full_path()
    full_name.short_description = "Full Path - Parent > Child > Grand-Child..."

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'price', 'stock', 'is_flash_sale', 'is_best_seller', 'is_new', 'nutrition_information']
    list_filter = ['category', 'is_flash_sale']
    list_editable = ['is_flash_sale'] # tick/untick quick
    inlines = [ProductVariantInline]  

@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ['product', 'form', 'flavor', 'strength', 'pack_size', 'price', 'stock']
    list_filter = ['form', 'flavor']

@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ('code', 'discount_type', 'value', 'min_spend', 'max_discount', 'active', 'used_count', 'usage_limit', 'valid_to')
    list_filter = ('active', 'discount_type')
    search_fields = ('code', 'description')
    list_editable = ('active', 'value')

# ============ ORDER - MERGED + SHIPPING ADDRESS FIX ============

class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product_name', 'variant', 'price', 'quantity', 'subtotal')
    can_delete = False

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'customer_name', 'phone', 'state', 'total', 'payment_method', 'payment_status', 'status', 'created_at')
    list_filter = ('status', 'payment_status', 'payment_method', 'state')
    search_fields = ('order_number', 'customer_name', 'phone', 'address')
    list_editable = ('status', 'payment_status')
    list_per_page = 30
    date_hierarchy = 'created_at'
    inlines = [OrderItemInline]
    readonly_fields = ('order_number', 'created_at', 'updated_at')

    # ✅ NEW: THIS NA WETIN MAKE SHIPPING ADDRESS SHOW BIG-BIG
    fieldsets = (
        ("Customer Info", {
            "fields": ("order_number", "customer_name", "phone", "email", "created_at", "updated_at")
        }),
        ("🚚 SHIPPING ADDRESS - DELIVER TO THIS ADDRESS", {
            "fields": ("address", "state", "note"),
            "description": "Copy this address for rider. Na here customer want make you deliver.",
        }),
        ("Money & Payment", {
            "fields": ("payment_method", "payment_status", "subtotal", "shipping_fee", "extra_discount", "coupon_code", "coupon_discount", "total")
        }),
        ("Order Status", {
            "fields": ("status",)
        }),
    )

    # Make address box big and easy to copy
    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "address" in form.base_fields:
            form.base_fields["address"].widget.attrs["style"] = "width:100%; height:60px; font-size:15px; font-weight:700;"
        return form

from .models import Brand

@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ['name', 'is_active', 'is_dark_logo', 'order']
    list_editable = ['is_active', 'is_dark_logo', 'order']
    search_fields = ['name']

# shop/admin.py
from .models import HeroBanner

@admin.register(HeroBanner)
class HeroBannerAdmin(admin.ModelAdmin):
    list_display = ('title', 'order', 'is_active', 'created_at')
    list_editable = ('order', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('title',)

from .models import Category

@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ["session_key", "created_at", "total_count"]

@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ["product", "cart", "quantity", "size", "color"]


class FlashSaleItemInline(admin.TabularInline):
    model = FlashSaleItem
    extra = 1
    readonly_fields = ['sold_count'] 

@admin.register(FlashSale)
class FlashSaleAdmin(admin.ModelAdmin):
    list_display = ('title', 'code', 'icon_theme', 'is_active', 'end_at')
    list_filter = ('icon_theme', 'is_active')
    

from .models import Review

@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ['product', 'name', 'rating', 'is_approved', 'created_at']
    list_filter = ['rating', 'is_approved', 'product']
    search_fields = ['product__name', 'name', 'comment']
    list_editable = ['is_approved']

# ===== NOTIFICATIONS - REGISTER FOR ADMIN =====
from .models import Notification

@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'email', 'phone', 'order_number', 'is_read', 'created_at')
    list_filter = ('is_read', 'created_at')
    search_fields = ('title', 'email', 'phone', 'order_number', 'message')
    ordering = ('-created_at',)
    readonly_fields = ('created_at',)