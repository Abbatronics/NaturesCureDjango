from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from store.models import Product
from wholesale.models import WholesaleProduct

class StaticSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.9
    def items(self):
        return ['home', 'wholesale_list']
    def location(self, item):
        return reverse(item)

class ProductSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.8
    def items(self):
        return Product.objects.all()
    def location(self, obj):
        return f"/store/product/{obj.slug}/"

class WholesaleSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.9
    def items(self):
        return WholesaleProduct.objects.filter(is_active=True).order_by('id')
    def location(self, obj):
        return f"/wholesale/{obj.slug}/"