from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from store.models import Product
from wholesale.models import WholesaleProduct

class StaticSitemap(Sitemap):
    changefreq = "daily"
    priority = 1.0
    protocol = "https"
    def items(self):
        return [
            '/',
            '/store/shop/',
            '/wholesale/',
            '/store/flash-sale/',
            '/store/beauty/',
            '/store/track-order/',
            '/store/returns/',
            '/store/privacy-policy/',
            '/store/terms/',
        ]
    def location(self, item):
        return item
    def priority(self, item):
        return 1.0 if item == '/' else 0.9

class ProductSitemap(Sitemap):
    protocol = "https"
    changefreq = "daily"
    priority = 0.8
    def items(self):
        return Product.objects.all()
    def location(self, obj):
        return f"/store/product/{obj.slug}/"

class WholesaleSitemap(Sitemap):
    protocol = "https"
    changefreq = "daily"
    priority = 0.9
    def items(self):
        return WholesaleProduct.objects.filter(is_active=True).order_by('id')
    def location(self, obj):
        return f"/wholesale/{obj.slug}/"