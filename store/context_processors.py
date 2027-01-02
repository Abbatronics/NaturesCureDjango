from .models import Category, Notification, Product
from .views import _get_user_notifications_q
from django.db.models import Prefetch, Q


def menu_categories(request):
    active_products = Prefetch('products', queryset=Product.objects.filter(is_active=True), to_attr='active_products')
    grandchildren = Category.objects.filter(products__is_active=True).distinct().prefetch_related(active_products).order_by('name')
    children = Category.objects.filter(Q(products__is_active=True) | Q(children__products__is_active=True)).distinct().prefetch_related(Prefetch('children', queryset=grandchildren), active_products).order_by('name')
    parents = Category.objects.filter(parent__isnull=True).filter(Q(products__is_active=True) | Q(children__products__is_active=True) | Q(children__children__products__is_active=True)).distinct().prefetch_related(Prefetch('children', queryset=children), active_products).order_by('name')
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