from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from store import views as store_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", store_views.home, name="home"),
    # ✅ FIX: Make /dashboard/ work too, same view, same name
    path("dashboard/", store_views.dashboard_view, name="dashboard"),
    path("payment/", store_views.payment_view, name="payment"),
    path("accounts/", include("allauth.urls")),
    path("store/", include("store.urls")),
    path("", include("accounts.urls")),
    path('marketing/', include('marketing.urls')),
   path('chatbot/', include('chatbot.urls')),  # <-- ADD THIS
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)