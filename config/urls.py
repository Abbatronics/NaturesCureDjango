from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView
from store import views as store_views
from django.contrib.sitemaps.views import sitemap
from store.sitemaps import StaticSitemap, ProductSitemap, WholesaleSitemap


from django.contrib import admin

admin.site.site_header = "Natures Cure Administration"
admin.site.site_title = "Natures Cure Administration"
admin.site.index_title = "Welcome to Natures Cure Administration"

sitemaps = {
    'static': StaticSitemap,
    'products': ProductSitemap,
    'wholesale': WholesaleSitemap,
}

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", store_views.home, name="home"),
    path("dashboard/", store_views.dashboard_view, name="dashboard"),
    path("payment/", store_views.payment_view, name="payment"),
    path("accounts/", include("allauth.urls")),
    path("store/", include("store.urls")),
    path("", include("accounts.urls")),
    path('marketing/', include('marketing.urls')),
    path('chatbot/', include('chatbot.urls')),
    path('wholesale/', include('wholesale.urls')),
    path('dispute/', include('dispute.urls')),
    path('robots.txt', TemplateView.as_view(template_name='robots.txt', content_type='text/plain')),
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='sitemap'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)