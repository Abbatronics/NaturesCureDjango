from django.db import models
from django.utils.text import slugify
from django.utils import timezone
import random, string
from datetime import datetime
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db.models import F

# ---------- FLASH SALE SYNC HELPERS ----------
# These run AFTER save, so FlashSale defined later is OK at runtime.

def _get_active_flash_sales():
    now = timezone.now()
    # Import here to avoid circular import at load time
    from .models import FlashSale
    return FlashSale.objects.filter(is_active=True, start_at__lte=now, end_at__gte=now)

def _sync_product_to_flash_sales(product):
    """Called from Product.save() - Product tick -> FlashSaleItem"""
    from .models import FlashSale, FlashSaleItem
    if not product.pk:
        return
    if product.is_flash_sale and product.flash_sale_price:
        for sale in _get_active_flash_sales():
            FlashSaleItem.objects.update_or_create(
                flash_sale=sale, product=product,
                defaults={'sale_price': product.flash_sale_price, 'promo_stock': 6}
            )
    elif not product.is_flash_sale:
        FlashSaleItem.objects.filter(product=product, flash_sale__is_active=True).delete()

def _sync_flash_sale_products(sale):
    """Called from FlashSale.save() - FlashSale tick -> pull all ticked Products"""
    from .models import Product, FlashSaleItem
    if not sale.pk or not sale.is_active:
        return
    now = timezone.now()
    if not (sale.start_at <= now <= sale.end_at):
        return
    for p in Product.objects.filter(is_flash_sale=True, flash_sale_price__isnull=False):
        FlashSaleItem.objects.update_or_create(
            flash_sale=sale, product=p,
            defaults={'sale_price': p.flash_sale_price, 'promo_stock': 6}
        )

class HeroBanner(models.Model):
    badge = models.CharField(max_length=100, blank=True, help_text="e.g. 100% Original | 11.11 Sale")
    title = models.CharField(max_length=200, help_text="e.g. No Fake Products. Only Original.")
    subtitle = models.CharField(max_length=300, blank=True)
    button_text = models.CharField(max_length=50, default="Shop Now")
    button_link = models.CharField(max_length=200, default="/shop/")
    button2_text = models.CharField(max_length=50, blank=True, help_text="e.g. Consult a Pharmacist")
    button2_link = models.CharField(max_length=200, blank=True)
    image = models.ImageField(upload_to="hero_banners/")
    bg_color = models.CharField(max_length=20, default="#f6fbf6", help_text="e.g. #fff7ed for orange")
    order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['order']
    def __str__(self):
        return self.title

class Brand(models.Model):
    name = models.CharField(max_length=100)
    logo = models.ImageField(upload_to='brands/')
    website = models.URLField(blank=True)
    is_dark_logo = models.BooleanField(default=False, help_text="Tick if logo is white - e go use dark card")
    is_active = models.BooleanField(default=True)
    order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['order', 'name']
    def __str__(self):
        return self.name

class Category(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True, blank=True)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="children", help_text="Leave empty if this na Parent. If this na Child / Grand-Child / Great Grand-Child, pick the one before am as Parent.")
    image = models.ImageField(upload_to="categories/", blank=True, null=True)
    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)
    def __str__(self):
        return self.get_full_path()
    def get_full_path(self):
        names = []
        current = self
        while current:
            names.append(current.name)
            current = current.parent
        names.reverse()
        return " > ".join(names)
    @property
    def is_parent(self):
        return self.parent is None
    @property
    def is_child(self):
        return self.parent is not None
    def get_all_children(self):
        all_ids = []
        def collect(cat):
            for child in cat.children.all():
                all_ids.append(child.id)
                collect(child)
        collect(self)
        return Category.objects.filter(id__in=all_ids)
    def get_all_products(self):
        ids = [self.id] + list(self.get_all_children().values_list('id', flat=True))
        return Product.objects.filter(category_id__in=ids)

class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name="products")
    sku = models.CharField(max_length=50, unique=True, blank=True, null=True)
    brand = models.CharField(max_length=100, blank=True, default="Nature's Cure Health")
    is_active = models.BooleanField(default=True)
    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    old_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    image = models.ImageField(upload_to="products/")
    image2 = models.ImageField(upload_to="products/", blank=True, null=True)
    image3 = models.ImageField(upload_to="products/", blank=True, null=True)
    image4 = models.ImageField(upload_to="products/", blank=True, null=True)
    video = models.FileField(upload_to="products/videos/", blank=True, null=True)
    video_url = models.URLField(blank=True, null=True, help_text="Paste Cloudinary video link here. No upload needed.")
    description = models.TextField(blank=True)
    stock = models.IntegerField(default=10)
    related_products = models.ManyToManyField("self", blank=True, symmetrical=False, related_name="related_to")
    is_flash_sale = models.BooleanField(default=False, verbose_name="Add to Flash Sale")
    flash_sale_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    is_best_seller = models.BooleanField(default=False)
    is_new = models.BooleanField(default=False)
    show_in_beauty = models.BooleanField(default=False, verbose_name="Show in Beauty Page", help_text="Tick this box to show this product in beauty.html")
    BEAUTY_SECTION_CHOICES = [('', '--- No Section ---'), ('whitening', 'Whitening & Glow'), ('body_care', 'Body Care'), ('shape', 'Shape & Curves'), ('hair', 'Hair Care'), ('gummies', 'Gummies & Wellness')]
    beauty_section = models.CharField(max_length=20, choices=BEAUTY_SECTION_CHOICES, blank=True, default='', verbose_name="Beauty Section", help_text="If ticked above, choose which box it appears in")
    created_at = models.DateTimeField(auto_now_add=True)
    form = models.CharField(max_length=50, blank=True, null=True, help_text="E.g: Tablet, Capsule, Softgel, Gummies, Powder, Tea Bag")
    flavor = models.CharField(max_length=100, blank=True, null=True, help_text="E.g: Strawberry, Lemon, Ginger, Chocolate, Orange")
    strength = models.CharField(max_length=50, blank=True, null=True, help_text="E.g: 500mg, 1000mg")
    pack_size = models.CharField(max_length=50, blank=True, null=True, help_text="E.g: 200 Tablets, 300 Tablets, 500 Tablets, 20 Tea Bags, 30 Tea Bags, 200g, 500g")
    nutrition_information = models.TextField(blank=True, null=True, help_text="E.g. Per 100g: Energy 304kcal, Carbs 82g, Sugars 82g, Protein 0.3g, Fat 0g, Sodium 4mg")
    is_halal = models.BooleanField(default=False)
    is_vegan = models.BooleanField(default=False)
    is_vegetarian = models.BooleanField(default=False)
    is_sugar_free = models.BooleanField(default=False)
    is_gluten_free = models.BooleanField(default=False)
    is_non_gmo = models.BooleanField(default=False)
    @property
    def avg_rating(self):
        if hasattr(self, '_cached_avg_rating'):
            return self._cached_avg_rating
        reviews = self.reviews.filter(is_approved=True)
        if not reviews.exists():
            return 0
        total = sum(r.rating for r in reviews)
        return round(total / reviews.count(), 1)
    @avg_rating.setter
    def avg_rating(self, value):
        self._cached_avg_rating = value
    @property
    def average_rating(self):
        r = self.avg_rating
        return r if r != 0 else None
    @property
    def review_count(self):
        if hasattr(self, '_cached_review_count'):
            return self._cached_review_count
        return self.reviews.filter(is_approved=True).count()
    @review_count.setter
    def review_count(self, value):
        self._cached_review_count = value
    @property
    def stars_display(self):
        if hasattr(self, '_cached_stars_display'):
            return self._cached_stars_display
        avg = self.avg_rating
        full = int(avg)
        half = 1 if (avg - full) >= 0.5 else 0
        empty = 5 - full - half
        return "★" * full + ("⯨" if half else "") + "☆" * empty
    @stars_display.setter
    def stars_display(self, value):
        self._cached_stars_display = value
    @property
    def discount_percent(self):
        if self.old_price and self.old_price > self.price:
            return int((self.old_price - self.price) / self.old_price * 100)
        return 0
    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        if not self.sku:
            self.sku = self.slug.upper()[:50]
        if not self.brand:
            self.brand = "Nature's Cure"
        super().save(*args, **kwargs)
        # FIX: Auto-sync Product tick -> FlashSaleItem, both directions
        try:
            _sync_product_to_flash_sales(self)
        except Exception:
            pass
    def __str__(self):
        return self.name

class ProductVariant(models.Model):
    FORM_CHOICES = [('Tablet', 'Tablet'), ('Capsule', 'Capsule'), ('Softgel', 'Softgel'), ('Gummies', 'Gummies'), ('Powder', 'Powder'), ('Liquid', 'Liquid'), ('Tea Bag', 'Tea Bag'), ('Loose Leaf', 'Loose Leaf'), ('Beans', 'Beans')]
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    form = models.CharField(max_length=50, choices=FORM_CHOICES, blank=True, null=True)
    flavor = models.CharField(max_length=100, blank=True, null=True, help_text="Strawberry, Lemon, Ginger, Chocolate, Orange, Vanilla, Mango")
    strength = models.CharField(max_length=50, blank=True, null=True, help_text="500mg, 1000mg - leave empty for Tea / Coffee")
    pack_size = models.CharField(max_length=50, blank=True, null=True, help_text="200 Tablets, 300 Tablets, 500 Tablets, 20 Tea Bags, 30 Tea Bags, 200g, 500g, 1kg")
    count = models.IntegerField(blank=True, null=True, help_text="Number inside pack - E.g: 200, 300, 500")
    price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True, help_text="If empty, go use Product price")
    old_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    stock = models.IntegerField(default=10)
    is_default = models.BooleanField(default=False, help_text="Tick this one make e be the first one customer go see")
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self):
        parts = [self.product.name]
        if self.form: parts.append(self.form)
        if self.strength: parts.append(self.strength)
        if self.pack_size: parts.append(self.pack_size)
        if self.flavor: parts.append(self.flavor)
        return " - ".join(parts)
    @property
    def display_price(self):
        return self.price if self.price else self.product.price

class Coupon(models.Model):
    DISCOUNT_TYPES = [('percent', 'Percent %'), ('fixed', 'Fixed Naira')]
    code = models.CharField(max_length=50, unique=True, help_text="E.g CURE10, MAMA500, VIP20 - na this you go give customer")
    discount_type = models.CharField(max_length=20, choices=DISCOUNT_TYPES, default='percent')
    value = models.DecimalField(max_digits=10, decimal_places=2, help_text="If percent: 10 = 10%. If fixed: 500 = N500 off")
    min_spend = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="Customer must reach this amount before coupon work. E.g 50000")
    max_discount = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="Max discount. 0 = no limit. E.g if 10% of 100k na 10k but max na 2000, e go give only 2000")
    active = models.BooleanField(default=True)
    usage_limit = models.IntegerField(default=0, help_text="0 = unlimited. 100 = only 100 people fit use am")
    used_count = models.IntegerField(default=0)
    valid_from = models.DateTimeField(default=timezone.now)
    valid_to = models.DateTimeField(null=True, blank=True, help_text="Leave empty if e no dey expire")
    description = models.CharField(max_length=200, blank=True, help_text="E.g Special customer discount, VIP, Mama discount")
    def __str__(self):
        return self.code + " - " + str(self.value) + " " + self.discount_type
    def is_valid(self, subtotal):
        from decimal import Decimal
        subtotal = Decimal(str(subtotal))
        now = timezone.now()
        if not self.active:
            return False, "Coupon is not active."
        if now < self.valid_from:
            return False, "Coupon is not available yet."
        if self.valid_to and now > self.valid_to:
            return False, "Coupon has expired."
        if self.usage_limit and self.used_count >= self.usage_limit:
            return False, "Coupon usage limit has been reached."
        if subtotal < self.min_spend:
            return False, f"You need a minimum spend of ₦{self.min_spend} to use this coupon."
        return True, "Valid"

class Order(models.Model):
    STATUS_CHOICES = [('pending', 'Pending - New Order'), ('confirmed', 'Confirmed'), ('processing', 'Processing'), ('shipped', 'Shipped - On The Way'), ('delivered', 'Delivered'), ('cancelled', 'Cancelled')]
    PAYMENT_CHOICES = [('cod', 'Pay on Delivery'), ('paystack', 'Paystack - Pay Now'), ('flutterwave', 'Flutterwave - Pay Now'), ('transfer', 'Direct Bank Transfer'), ('opay', 'OPay'), ('wallet', 'Wallet')]
    PAYMENT_STATUS = [('unpaid', 'Not Paid'), ('paid', 'Paid'), ('failed', 'Failed'), ('refunded', 'Refunded')]
    def generate_ref_number():
        return datetime.now().strftime("%Y%m%d") + ''.join(str(random.randint(0, 9)) for _ in range(8))
    order_number = models.CharField(max_length=20, unique=True, default=generate_ref_number, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders')
    customer_name = models.CharField(max_length=200)
    phone = models.CharField(max_length=50)
    email = models.EmailField(blank=True, null=True)
    address = models.TextField(help_text="Full delivery address")
    state = models.CharField(max_length=100, default="Lagos")
    note = models.TextField(blank=True, null=True, help_text="Note for rider")
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    shipping_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    extra_discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    coupon_code = models.CharField(max_length=50, blank=True, null=True)
    coupon_discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_CHOICES, default='cod')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default='unpaid')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    payment_reference = models.CharField(max_length=100, blank=True, default="")
    card_brand = models.CharField(max_length=30, blank=True, default="")
    card_last4 = models.CharField(max_length=4, blank=True, default="")
    card_expiry = models.CharField(max_length=10, blank=True, default="")
    bonus_earned = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    flash_sale_updated = models.BooleanField(default=False)
    stock_restored = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    def __str__(self):
        return f"{self.order_number} - {self.customer_name} - ₦{self.total}"
    def save(self, *args, **kwargs):
        old_status = None
        if self.pk:
            old = Order.objects.filter(pk=self.pk).values("status").first()
            if old:
                old_status = old["status"]
        if not self.order_number:
            while True:
                code = "NC-" + "".join(random.choices(string.digits, k=4))
                if not Order.objects.filter(order_number=code).exists():
                    self.order_number = code
                    break
        super().save(*args, **kwargs)
        new_status = (self.status or "").lower()
        is_becoming_cancelled = new_status == "cancelled" and (old_status or "").lower() != "cancelled"
        if is_becoming_cancelled:
            claimed = Order.objects.filter(pk=self.pk, stock_restored=False).update(stock_restored=True)
            if claimed:
                self.stock_restored = True
                stock_was_deducted = not (self.payment_method == "paystack" and self.payment_status != "paid")
                if stock_was_deducted:
                    self._restore_stock_for_cancel()
                if self.coupon_code:
                    Coupon.objects.filter(code__iexact=self.coupon_code, used_count__gt=0).update(used_count=F("used_count") - 1)
                if self.payment_method == "wallet" and self.payment_status == "paid" and self.user_id:
                    from dispute.models import Wallet, WalletTransaction
                    wallet, _ = Wallet.objects.get_or_create(user_id=self.user_id)
                    Wallet.objects.filter(pk=wallet.pk).update(balance=F("balance") + self.total)
                    WalletTransaction.objects.create(user_id=self.user_id, amount=self.total, transaction_type="credit", description=f"Order {self.order_number} cancelled - Wallet refund", order=self)
                    Order.objects.filter(pk=self.pk).update(payment_status="refunded")
                    self.payment_status = "refunded"
        if old_status != self.status:
            from .notifications import notify_order_status
            notify_order_status(self, old_status)
    def _restore_stock_for_cancel(self):
        for item in self.items.all():
            try:
                qty = int(item.quantity or 0)
            except Exception:
                qty = 0
            if qty <= 0:
                continue
            if item.product_id is None and "WHOLESALE" in (item.product_name or ""):
                try:
                    from wholesale.models import WholesaleProduct
                    wp_name = (item.product_name or "").replace(" - WHOLESALE", "").strip()
                    wp = WholesaleProduct.objects.filter(name__iexact=wp_name).first()
                    if wp:
                        WholesaleProduct.objects.filter(pk=wp.pk).update(stock_cartons=F("stock_cartons") + qty, sold_count=F("sold_count") - qty)
                except Exception:
                    pass
                continue
            if not item.product_id:
                continue
            variant = None
            v_text = (item.variant or "").strip()
            if v_text and v_text != "Default":
                parts = [p.strip() for p in v_text.split(" / ") if p.strip()]
                for cand in ProductVariant.objects.filter(product_id=item.product_id):
                    cand_vals = [str(getattr(cand, f) or "").strip() for f in ["form", "flavor", "strength", "pack_size"]]
                    if parts and all(p in cand_vals for p in parts):
                        variant = cand
                        break
            if variant:
                ProductVariant.objects.filter(pk=variant.pk).update(stock=F("stock") + qty)
            else:
                Product.objects.filter(pk=item.product_id).update(stock=F("stock") + qty)
            if self.flash_sale_updated:
                try:
                    FlashSaleItem.objects.filter(product_id=item.product_id, flash_sale__is_active=True).update(sold_count=F("sold_count") - qty)
                except Exception:
                    pass
    class Meta:
        ordering = ['-created_at']

class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name='items', on_delete=models.CASCADE)
    product_name = models.CharField(max_length=300, help_text="Copy product name as e be that time, so if you change product later, order no go change")
    product_id = models.IntegerField(null=True, blank=True)
    image = models.URLField(blank=True, null=True)
    variant = models.CharField(max_length=300, blank=True, null=True, help_text="E.g Herbal / Original / 500g")
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Price for 1 piece")
    quantity = models.IntegerField(default=1)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="price x quantity")
    def __str__(self):
        return f"{self.product_name} x {self.quantity} - {self.order.order_number}"

class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=100, blank=True)
    rating = models.IntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(5)])
    title = models.CharField(max_length=150, blank=True)
    comment = models.TextField(blank=True)
    is_approved = models.BooleanField(default=True)
    @property
    def approved(self):
        return self.is_approved
    @approved.setter
    def approved(self, value):
        self.is_approved = value
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['-created_at']
    def __str__(self):
        return f"{self.product.name} - {self.rating}★ by {self.name or self.user}"

class Cart(models.Model):
    session_key = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self):
        return f"Cart {self.session_key}"
    @property
    def total_count(self):
        return sum(item.quantity for item in self.items.all())

class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True)
    wholesale_product = models.ForeignKey('wholesale.WholesaleProduct', on_delete=models.CASCADE, null=True, blank=True)
    size = models.CharField(max_length=50, blank=True)
    color = models.CharField(max_length=50, blank=True)
    weight = models.CharField(max_length=50, blank=True)
    quantity = models.IntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self):
        if self.wholesale_product:
            return f"{self.wholesale_product.name} - {self.quantity} Carton(s)"
        if self.product:
            return f"{self.product.name} x {self.quantity}"
        return f"Empty CartItem {self.quantity}"
    @property
    def is_wholesale(self):
        return self.wholesale_product is not None
    @property
    def is_retail(self):
        return self.product is not None
    @property
    def display_name(self):
        if self.is_wholesale:
            return f"{self.wholesale_product.name} - {self.quantity} Carton(s)"
        if self.product:
            return self.product.name
        return "Unknown Product"
    @property
    def total_pieces(self):
        if self.is_wholesale:
            return self.quantity * self.wholesale_product.pieces_per_carton
        return self.quantity
    @property
    def unit_price(self):
        if self.is_wholesale:
            return self.wholesale_product.carton_price
        if self.product:
            return self.product.price
        return 0
    def get_price(self):
        return self.unit_price * self.quantity
    def get_total(self):
        return self.get_price()
    def clean(self):
        from django.core.exceptions import ValidationError
        if self.product and self.wholesale_product:
            raise ValidationError("Cart item cannot be both retail and wholesale.")
        if not self.product and not self.wholesale_product:
            raise ValidationError("Cart item must have product or wholesale_product.")

class FlashSale(models.Model):
    title = models.CharField(max_length=200, default="Up to 30% OFF")
    subtitle = models.CharField(max_length=200, blank=True, default="Use code:")
    code = models.CharField(max_length=50, default="FLASH30")
    button_text = models.CharField(max_length=100, default="Shop Flash Sale")
    image = models.ImageField(upload_to='flash_sale/', blank=True, null=True)
    banner_image = models.ImageField(upload_to='flash_sale/', blank=True, null=True, help_text="Big banner image for flash sale - if empty, go use image")
    background_color = models.CharField(max_length=20, default="#000000")
    text_color = models.CharField(max_length=20, default="#FFFFFF")
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    is_active = models.BooleanField(default=False)
    ICON_CHOICES = [('none', 'No Icons'), ('ramadan', 'Ramadan - Moon, Lantern, Mosque'), ('sparkle', 'Sparkle Star - Gold Stars'), ('snow', 'Falling Snow - Christmas / End of Year'), ('cars', 'Moving Cars - Delivery / Road Promo'), ('gift', 'Gift Box Present - Birthday / Christmas Gift')]
    icon_theme = models.CharField(max_length=20, choices=ICON_CHOICES, default='none')
    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # FIX: When you create/activate FlashSale AFTER Products, pull ticked Products in
        try:
            _sync_flash_sale_products(self)
        except Exception:
            pass
    def __str__(self):
        return self.title

class FlashSaleItem(models.Model):
    flash_sale = models.ForeignKey(FlashSale, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('Product', on_delete=models.CASCADE)
    sale_price = models.DecimalField(max_digits=10, decimal_places=2, help_text="Special price wey go go cart")
    promo_stock = models.PositiveIntegerField(default=6, help_text="How many you carry put for this product promo? E.g. 6")
    sold_count = models.PositiveIntegerField(default=0)
    @property
    def discount_percent(self):
        old = float(self.product.price or 0)
        sale = float(self.sale_price or 0)
        if old <= 0 or sale >= old:
            return 0
        return int(round((old - sale) / old * 100))
    @property
    def old_price(self):
        return self.product.price
    @property
    def remaining(self):
        return max(0, self.promo_stock - self.sold_count)
    @property
    def is_sold_out(self):
        return self.remaining <= 0
    def __str__(self):
        return f"{self.product.name} - ₦{self.sale_price} ({self.remaining} left)"
    class Meta:
        unique_together = ('flash_sale', 'product')

class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications', null=True, blank=True)
    email = models.EmailField(blank=True, null=True)
    phone = models.CharField(max_length=50, blank=True, null=True)
    title = models.CharField(max_length=200)
    message = models.TextField()
    order_number = models.CharField(max_length=20, blank=True, null=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['-created_at']
    def __str__(self):
        return f"{self.title} - {self.user or self.email}"

class Wishlist(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='wishlist_items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='wishlisted_by')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['-created_at']
        unique_together = ('user', 'product')
    def __str__(self):
        return f"{self.user} - {self.product.name}"