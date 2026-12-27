from django.db.models import Prefetch
from .models import Category, Notification, Product
from .views import _get_user_notifications_q

def menu_categories(request):
    parents = Category.objects.filter(parent__isnull=True).prefetch_related(
        'children__children',
        Prefetch('products', queryset=Product.objects.filter(is_active=True), to_attr='active_products')
    ).order_by('name')
    return {
        'menu_categories': parents,
        'home_parents': parents,
    }
def unread_notifications(request):
    # ONE count for dropdown + dashboard + bell — so dem go always match
    if not request.user.is_authenticated:
        return {'global_unread_count': 0, 'global_notifications': []}
    q = _get_user_notifications_q(request.user)
    qs = Notification.objects.filter(q).distinct().order_by('-created_at')
    return {
        'global_unread_count': qs.filter(is_read=False).count(),
        'global_notifications': qs[:5],
    }