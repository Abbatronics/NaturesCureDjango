from django.db import models
from django.utils.text import slugify

class WholesaleProduct(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, blank=True)
    # SAME Category from shop app - don't create new categories
    category = models.ForeignKey('store.Category', on_delete=models.CASCADE, related_name='wholesale_products')
    sold_count = models.PositiveIntegerField(default=0, help_text="Shows as 'X sold' - will increase after orders")
    is_new = models.BooleanField(default=False, help_text="Tick to show NEW tag")
    is_best_seller = models.BooleanField(default=False, help_text="Tick to show BEST SELLER tag")

    def __str__(self):
        return self.name
    image = models.ImageField(upload_to='wholesale/', blank=True, null=True)
    carton_image = models.ImageField(upload_to='wholesale/cartons/', blank=True, null=True) 
    description = models.TextField(blank=True)

    # === CARTON LOGIC - ONLY CARTONS, NO PIECES ===
    pieces_per_carton = models.PositiveIntegerField(default=12, help_text="e.g. 12, 24, 48 pieces inside 1 carton")
    carton_price = models.DecimalField(max_digits=10, decimal_places=2, help_text="Price for 1 carton")
    stock_cartons = models.PositiveIntegerField(default=0, help_text="How many cartons in warehouse")
    min_cartons = models.PositiveIntegerField(default=1, help_text="Customer must buy at least this many cartons")

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.slug:
            # Make slug unique if name repeats - e.g. "vitamin-c", "vitamin-c-2"
            if not self.slug:
                base = slugify(self.name)
                slug = base
                n = 1
                while WholesaleProduct.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                    n += 1
                    slug = f"{base}-{n}"
                self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} - {self.pieces_per_carton} pcs/carton - ₦{self.carton_price}"

    # ===== Helpers for templates / cart / checkout =====
    @property
    def total_pieces(self):
        # Pieces inside 1 carton - for template: "12 pcs / carton"
        return self.pieces_per_carton

    @property
    def total_pieces_in_stock(self):
        # Total pieces in warehouse = cartons x pieces per carton
        return self.stock_cartons * self.pieces_per_carton

    @property
    def price_per_piece(self):
        # Price for 1 piece inside carton - for display: "₦416 / piece"
        if self.pieces_per_carton and self.pieces_per_carton > 0:
            return round(float(self.carton_price) / self.pieces_per_carton, 2)
        return float(self.carton_price)

    @property
    def available_cartons(self):
        # Same as stock_cartons, clearer name for views.py
        return self.stock_cartons

    @property
    def is_out_of_stock(self):
        return self.stock_cartons <= 0

    @property
    def is_low_stock(self):
        return 0 < self.stock_cartons <= 5

    @property
    def can_order(self):
        # Can customer order? Must be active AND have at least min_cartons in stock
        return self.is_active and self.stock_cartons >= self.min_cartons

    @property
    def image_url(self):
        # Safe image for cart - never crashes if no image
        if self.image:
            try:
                return self.image.url
            except Exception:
                return ""
        return "/static/no-image.png"

    def get_total_for_cartons(self, cartons):
        # Total price for X cartons - used in checkout
        try:
            qty = int(cartons)
        except Exception:
            qty = 0
        return self.carton_price * max(0, qty)

    def get_total_pieces_for_cartons(self, cartons):
        # Total pieces for X cartons - e.g. 2 cartons x 24 = 48 pieces
        try:
            qty = int(cartons)
        except Exception:
            qty = 0
        return qty * self.pieces_per_carton