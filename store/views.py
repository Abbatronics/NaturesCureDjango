import json
from decimal import Decimal, InvalidOperation
from urllib.parse import quote
from django.shortcuts import redirect
from django.db import transaction
from django.db.models import Q, F, ExpressionWrapper, DecimalField, Sum, Avg, Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_exempt
import requests
import random
import re
import os
from django.utils import timezone
from django.conf import settings
from django.core.paginator import Paginator
from .models import Product, ProductVariant, Category, Order, OrderItem, Coupon, Brand, HeroBanner, Cart, CartItem, FlashSale, FlashSaleItem, Review, Notification, Wishlist

STOP_WORDS = {'img','image','photo','screenshot','whatsapp','download','picture','pic','jpg','jpeg','png','webp','wa','u','file','video','camera','gallery','dcim','snap','shot','edit','copy','new','final','untitled','document'}
from functools import wraps

def login_required_json(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({
                "ok": False,
                "success": False,
                "requires_login": True,
                "message": "Please login or register to use cart.",
                "login_url": "/accounts/login/?next=/store/cart/",
            }, status=401)
        return view_func(request, *args, **kwargs)
    return wrapper

def _clean_search_keywords(filename):
    if not filename:
        return []
    name = os.path.splitext(str(filename).lower())[0]
    name = re.sub(r'\b(img|wa|u|dsc|pxl|file)\d+\b', ' ', name)
    name = re.sub(r'\b\d{4,}\b', ' ', name)
    name = re.sub(r'[^a-z0-9 ]', ' ', name)
    words = [w for w in name.split() if len(w) > 2 and w not in STOP_WORDS and not w.isdigit()]
    return words

def _normalize_phone(phone):
    if not phone:
        return ""
    p = str(phone).strip().replace(" ", "").replace("-", "")
    if p.startswith("+234"):
        p = "0" + p[4:]
    elif p.startswith("234") and len(p) == 13:
        p = "0" + p[3:]
    return p

def _get_user_orders(user):
    user_email = (getattr(user, 'email', '') or "").strip()
    if not user_email:
        return Order.objects.none()
    return Order.objects.filter(email__iexact=user_email).distinct()

# === NEW: SAVED ADDRESS HELPER ===
def _get_saved_address(request):
    # 1. Logged-in user -> last order
    if request.user.is_authenticated:
        last = _get_user_orders(request.user).order_by('-created_at').first()
        if last and last.address:
            return {'name': last.customer_name or '', 'phone': last.phone or '', 'email': last.email or '', 'address': last.address or '', 'state': last.state or 'Lagos'}
    # 2. Guest -> session saved_address
    s = request.session.get('saved_address')
    if s and s.get('address'):
        return s
    # 3. Guest -> last order by last phone
    phone = request.session.get('last_phone')
    if phone:
        last = Order.objects.filter(phone__iexact=phone).order_by('-created_at').first()
        if last and last.address:
            return {'name': last.customer_name or '', 'phone': last.phone or '', 'email': last.email or '', 'address': last.address or '', 'state': last.state or 'Lagos'}
    return {'name':'','phone':'','email':'','address':'','state':'Lagos'}
# === END SAVED ADDRESS HELPER ===

def _get_user_notifications_q(user):
    return Q(user=user)


def _user_can_review(user, product):
    if not user or not user.is_authenticated:
        return False
    
    orders = _get_user_orders(user)
    return orders.filter(status__iexact='delivered', items__product_id=product.pk).distinct().exists()

def get_more_to_love(n=10):
    pks = list(Product.objects.values_list('pk', flat=True)[:200])
    random.shuffle(pks)
    products = list(Product.objects.filter(pk__in=pks[:n]))
    random.shuffle(products)
    return products

def get_active_flash_sale():
    now = timezone.now()
    return FlashSale.objects.filter(is_active=True, start_at__lte=now, end_at__gte=now).first()

def _get_flash_sale_price(product):
    """If product is in active Flash Sale, return FlashSaleItem.sale_price, else None"""
    if not product:
        return None
    now = timezone.now()
    item = FlashSaleItem.objects.filter(
        product_id=product.pk,
        flash_sale__is_active=True,
        flash_sale__start_at__lte=now,
        flash_sale__end_at__gte=now
    ).first()
    return item.sale_price if item else None

def _attach_ratings_to_product(product):
    if hasattr(product, '_avg_rating'):
        product.avg_rating = round(product._avg_rating or 0, 1)
        product.review_count = product._review_count or 0
    else:
        agg = product.reviews.filter(is_approved=True).aggregate(avg=Avg('rating'), cnt=Count('id'))
        product.avg_rating = round(agg['avg'] or 0, 1)
        product.review_count = agg['cnt'] or 0
    product.latest_review = None
    full = int(product.avg_rating)
    half = 1 if (product.avg_rating - full) >= 0.5 else 0
    empty = 5 - full - half
    product.stars_display = "★" * full + ("⯨" if half else "") + "☆" * empty
    return product

def _attach_sold_count(products):
    for p in products:
        sold = OrderItem.objects.filter(product_id=p.pk).exclude(order__status__iexact='cancelled').values('order_id').distinct().count()
        p.sold_count = sold
    return products

def _attach_ratings_and_sold(products):
    products = list(products)
    pks = [p.pk for p in products]
    if not pks:
        return products
    ratings = {r['product_id']: r for r in Review.objects.filter(product_id__in=pks, is_approved=True).values('product_id').annotate(avg=Avg('rating'), cnt=Count('id'))}
    sold = {r['product_id']: r['cnt'] for r in OrderItem.objects.filter(product_id__in=pks).exclude(order__status__iexact='cancelled').values('product_id').annotate(cnt=Count('order_id', distinct=True))}
    for p in products:
        r = ratings.get(p.pk, {})
        p.avg_rating = round(r.get('avg') or 0, 1)
        p.review_count = r.get('cnt') or 0
        p.latest_review = None
        full = int(p.avg_rating)
        half = 1 if (p.avg_rating - full) >= 0.5 else 0
        p.stars_display = "★" * full + ("⯨" if half else "") + "☆" * (5 - full - half)
        p.sold_count = sold.get(p.pk, 0)
    return products

def _attach_ratings_to_dict_item(d):
    try:
        if d.get('is_wholesale'):
            d['avg_rating'] = 0
            d['review_count'] = 0
            d['stars_display'] = "☆☆☆☆☆"
            d['latest_review'] = None
            return d
        p = Product.objects.prefetch_related('reviews').get(slug=d.get('slug'))
        _attach_ratings_to_product(p)
        d['avg_rating'] = p.avg_rating
        d['review_count'] = p.review_count
        d['stars_display'] = p.stars_display
        d['latest_review'] = p.latest_review
        d['product_obj'] = p
    except Product.DoesNotExist:
        d['avg_rating'] = 0
        d['review_count'] = 0
        d['stars_display'] = "☆☆☆☆☆"
        d['latest_review'] = None
    return d

def home(request):
    products = list(Product.objects.all().order_by('-id')[:12])
    categories = Category.objects.all().order_by("name")
    best_sellers = list(Product.objects.filter(is_best_seller=True).order_by('-id')[:20])
    new_products = list(Product.objects.filter(is_new=True).order_by('-id')[:20])
    banners = HeroBanner.objects.filter(is_active=True).order_by('order')
    flash_sale = get_active_flash_sale()
    all_products = list(Product.objects.filter(stock__gt=0).order_by('-id')[:50])
    random_products = random.sample(all_products, min(6, len(all_products)))
    db_brands = Brand.objects.filter(is_active=True).order_by('order', 'name')
    try:
        home_parents = Category.objects.filter(parent__isnull=True).order_by("name")
    except Exception:
        home_parents = categories
    specialty_diets = Category.objects.filter(slug__in=['vegan','organic','gluten-free','collagen','probiotics']).order_by("name")
    _attach_ratings_and_sold(products)
    _attach_ratings_and_sold(best_sellers)
    _attach_ratings_and_sold(new_products)
    _attach_ratings_and_sold(random_products)
    return render(request, "home.html", {"products": products, "best_sellers": best_sellers, "new_products": new_products, "categories": categories, "home_parents": home_parents, "specialty_diets": specialty_diets, "db_brands": db_brands, "banners": banners, "random_products": random_products, "flash_sale": flash_sale})

def flash_sale_page(request):
    flash_sale = get_active_flash_sale()
    items = []
    if flash_sale:
        items = list(flash_sale.items.select_related('product').prefetch_related('product__reviews').all())
        random.shuffle(items)
        for item in items:
            try:
                reviews = item.product.reviews.filter(is_approved=True)
            except Exception:
                try:
                    reviews = item.product.reviews.filter(approved=True)
                except Exception:
                    reviews = item.product.reviews.all()
            if reviews.exists():
                item.avg_rating = round(sum(r.rating for r in reviews) / reviews.count(), 1)
                item.review_count = reviews.count()
                item.latest_review = reviews.first()
                full = int(item.avg_rating)
                half = 1 if (item.avg_rating - full) >= 0.5 else 0
                item.stars_display = "★" * full + ("⯨" if half else "") + "☆" * (5 - full - half)
            else:
                item.avg_rating = 0
                item.review_count = 0
                item.latest_review = None
                item.stars_display = "☆☆☆☆☆"
            item.sold_count = OrderItem.objects.filter(product_id=item.product.pk).exclude(order__status__iexact='cancelled').values('order_id').distinct().count()
            item.product.sold_count = item.sold_count
    return render(request, 'flash_sale.html', {'flash_sale': flash_sale, 'items': items})

@ensure_csrf_cookie
def shop_page(request):
    q = request.GET.get("q", "").strip()
    cat = request.GET.get("cat", "").strip()
    fmt = request.GET.get("format", "").strip()
    dietary = request.GET.get("dietary", "").strip()
    price = request.GET.get("price", "").strip()
    sort = request.GET.get("sort", "").strip()
    tag = request.GET.get("tag", "").strip()
    products = Product.objects.all().order_by('-id')
    if q:
        products = products.filter(Q(name__icontains=q) | Q(description__icontains=q) | Q(category__name__icontains=q) | Q(nutrition_information__icontains=q)).distinct()
    if cat:
        category = get_object_or_404(Category, slug=cat)
        category_ids = [category.pk, *category.get_all_children().values_list("pk", flat=True)]
        products = products.filter(category_id__in=category_ids)
    if fmt:
        products = products.filter(form__iexact=fmt)
    if dietary in ['is_halal','is_vegan','is_vegetarian','is_sugar_free','is_gluten_free','is_non_gmo']:
        products = products.filter(**{dietary: True})
    if price == 'under5k':
        products = products.filter(price__lt=5000)
    elif price == '5k-15k':
        products = products.filter(price__gte=5000, price__lte=15000)
    elif price == 'over15k':
        products = products.filter(price__gt=15000)
    if tag == 'bundle':
        products = products.filter(is_best_seller=True)
    elif tag == 'super':
        products = products.filter(old_price__isnull=False)
    elif tag == 'new':
        products = products.filter(is_new=True)
    elif tag == 'best':
        products = products.filter(is_best_seller=True)
    elif tag == 'flash':
        flash_sale = get_active_flash_sale()
        if flash_sale:
            flash_product_ids = flash_sale.items.values_list('product_id', flat=True)
            products = products.filter(pk__in=flash_product_ids)
        else:
            products = products.none()
    if sort == 'price_low':
        products = products.order_by('price')
    elif sort == 'price_high':
        products = products.order_by('-price')
    elif sort == 'name':
        products = products.order_by('name')
    categories = Category.objects.all().order_by("name")
    paginator = Paginator(products, 24)
    page_obj = paginator.get_page(request.GET.get('page'))
    _attach_ratings_and_sold(list(page_obj))
    return render(request, "store/shop.html", {"products": page_obj, "page_obj": page_obj, "categories": categories, "q": q, "current_cat": cat, "current_format": fmt, "current_dietary": dietary, "current_price": price, "current_sort": sort})

@ensure_csrf_cookie
def product_detail(request, slug):
    product = get_object_or_404(Product, slug=slug)
    _attach_ratings_to_product(product)
    reviews = product.reviews.filter(is_approved=True).order_by('-created_at')
    related = product.related_products.all() if hasattr(product, 'related_products') else Product.objects.none()
    if not related.exists():
        related = Product.objects.filter(category=product.category).exclude(pk=product.pk).order_by('-id')[:10]
    else:
        related = list(related)
        random.shuffle(related)
    for r in related:
        _attach_ratings_to_product(r)
    can_review = _user_can_review(request.user, product)
    if request.method == 'POST':
        if not can_review:
            return redirect('product_detail', slug=slug)
        try:
            rating = int(request.POST.get('rating', 5))
        except:
            rating = 5
        name = request.POST.get('name', '').strip()
        comment = request.POST.get('comment', '').strip()
        title = request.POST.get('title', '').strip()
        if 1 <= rating <= 5 and comment:
            Review.objects.create(product=product, user=request.user if request.user.is_authenticated else None, name=name or (request.user.username if request.user.is_authenticated else 'Guest'), rating=rating, title=title, comment=comment, is_approved=True)
            return redirect('product_detail', slug=slug)
    available_stock = product.stock
    is_out_of_stock = product.stock <= 0
    return render(request, "store/store-details.html", {"p": product, "product": product, "related": related, "reviews": reviews, "can_review": can_review, "available_stock": available_stock, "is_out_of_stock": is_out_of_stock})

@require_POST
def submit_review(request, slug):
    product = get_object_or_404(Product, slug=slug)
    is_json = 'application/json' in (request.content_type or '')
    if is_json:
        try:
            data = json.loads(request.body.decode('utf-8')) if request.body else {}
        except:
            data = {}
    else:
        data = request.POST
    if not _user_can_review(request.user, product):
        if is_json:
            return JsonResponse({"ok": False, "message": "Only customers with a completed order can review this product. Please login."}, status=403)
        return redirect('product_detail', slug=slug)
    try:
        rating = int(data.get('rating', 5))
    except:
        rating = 5
    name = str(data.get('name', '')).strip()
    comment = str(data.get('comment', '')).strip()
    title = str(data.get('title', '')).strip()
    if not (1 <= rating <= 5) or not comment:
        if is_json:
            return JsonResponse({"ok": False, "message": "Rating 1-5 and comment required"}, status=400)
        return redirect('product_detail', slug=slug)
    Review.objects.create(product=product, user=request.user if request.user.is_authenticated else None, name=name or (request.user.username if request.user.is_authenticated else 'Guest'), rating=rating, title=title, comment=comment, is_approved=True)
    _attach_ratings_to_product(product)
    if is_json:
        return JsonResponse({"ok": True, "message": "Review added", "avg_rating": product.avg_rating, "review_count": product.review_count, "stars": product.stars_display})
    return redirect('product_detail', slug=slug)

@require_GET
def live_search(request):
    q = request.GET.get("q", "").strip()
    if len(q) < 2:
        return JsonResponse({"results": []})
    words = [w for w in q.split() if len(w) > 1]
    query = Q()
    for w in words:
        query |= Q(name__icontains=w) | Q(description__icontains=w) | Q(category__name__icontains=w) | Q(nutrition_information__icontains=w)
    products = Product.objects.filter(query).distinct().order_by('-id')[:8]
    if not products.exists():
        products = Product.objects.filter(Q(name__icontains=q) | Q(description__icontains=q) | Q(category__name__icontains=q)).distinct().order_by('-id')[:8]
    data = [{"name": p.name, "price": str(p.price), "image": p.image.url if p.image else "", "slug": p.slug, "url": f"/store/product/{p.slug}/"} for p in products]
    return JsonResponse({"results": data})

@csrf_exempt
@require_POST
def image_search(request):
    img = request.FILES.get("image")
    if not img:
        return JsonResponse({"results": [], "error": "No image was uploaded."}, status=400)
    keywords = _clean_search_keywords(img.name)
    extra = request.POST.get("q", "") or request.POST.get("query", "") or ""
    if extra:
        keywords += _clean_search_keywords(extra)
    products = Product.objects.none()
    if keywords:
        query = Q()
        for word in keywords:
            query |= Q(name__icontains=word) | Q(category__name__icontains=word) | Q(description__icontains=word) | Q(nutrition_information__icontains=word)
        products = Product.objects.filter(query).distinct().order_by('-id')[:8]
    if not products.exists():
        products = Product.objects.all().order_by("-id")[:8]
    data = [{"name": p.name, "price": str(p.price), "image": p.image.url if p.image else "", "slug": p.slug, "url": f"/store/product/{p.slug}/"} for p in products]
    return JsonResponse({"results": data, "message": "Found similar products", "searched": " ".join(keywords)})

def _normalise_variant(value, default=""):
    value = str(value or "").strip()
    if value.lower() in ("", "none", "default"):
        return default
    return value

def _get_product_variant(product, form="", flavor="", strength="", pack=""):
    variants = product.variants.all()
    if not variants.exists():
        return None
    selected = variants
    fields = {"form": _normalise_variant(form), "flavor": _normalise_variant(flavor), "strength": _normalise_variant(strength), "pack_size": _normalise_variant(pack)}
    for field, value in fields.items():
        if value:
            selected = selected.filter(**{f"{field}__iexact": value})
        else:
            selected = selected.filter(**{f"{field}__isnull": True}) | selected.filter(**{field: ""})
    variant = selected.order_by("-is_default", "id").first()
    return variant or variants.filter(is_default=True).first() or variants.order_by("id").first()

def _get_available_stock(product, form="", flavor="", strength="", pack=""):
    variant = _get_product_variant(product, form, flavor, strength, pack)
    if variant:
        return variant.stock, variant
    return product.stock, None

def _cart_item_for(product, qty, form="", flavor="", strength="", pack=""):
    qty = max(1, min(999, int(qty)))
    form = _normalise_variant(form, product.form or "")
    flavor = _normalise_variant(flavor, product.flavor or "")
    strength = _normalise_variant(strength, product.strength or "")
    pack = _normalise_variant(pack, product.pack_size or "")
    variant = _get_product_variant(product, form, flavor, strength, pack)
    base_price = variant.display_price if variant else product.price
    base_price = Decimal(str(base_price))
    flash_price = _get_flash_sale_price(product)
    if flash_price is not None:
        unit_price = Decimal(str(flash_price)).quantize(Decimal("0.01"))
    elif qty >= 50:
        unit_price = (base_price * Decimal("0.98")).quantize(Decimal("0.01"))
    elif qty >= 10:
        unit_price = (base_price * Decimal("0.985")).quantize(Decimal("0.01"))
    else:
        unit_price = base_price
    return {"id": str(product.slug), "slug": str(product.slug), "product_pk": product.pk, "name": product.name, "price": float(unit_price), "basePrice": float(base_price), "qty": qty, "form": form or "Capsule", "flavor": flavor or "Original", "strength": strength or "500mg", "pack": pack or "1 Pack", "image": product.image.url if product.image else ""}

def _get_db_cart(request):
    if not request.session.session_key:
        request.session.create()
    cart, _ = Cart.objects.get_or_create(session_key=request.session.session_key)
    return cart

def _db_cart_to_list(cart):
    out = []
    for it in cart.items.select_related('product', 'wholesale_product').order_by('id').all():
        if it.wholesale_product:
            wp = it.wholesale_product
            out.append({"id": it.id, "slug": wp.slug, "name": wp.name, "price": float(wp.carton_price), "basePrice": float(wp.carton_price), "qty": it.quantity, "quantity": it.quantity, "is_wholesale": True, "pieces_per_carton": wp.pieces_per_carton, "total_pieces": it.quantity * wp.pieces_per_carton, "min_cartons": wp.min_cartons, "form": "", "flavor": "", "strength": "", "pack": "", "image": wp.image.url if wp.image else "", "product_pk": wp.id})
            continue
        if not it.product:
            continue
        p = it.product
        verified = _cart_item_for(p, it.quantity, it.size, it.color, "", it.weight)
        out.append({"id": it.id, "slug": p.slug, "name": p.name, "price": float(verified["price"]), "basePrice": float(verified["basePrice"]), "qty": it.quantity, "quantity": it.quantity, "is_wholesale": False, "pieces_per_carton": 0, "total_pieces": it.quantity, "min_cartons": 0, "form": it.size or verified["form"], "flavor": it.color or verified["flavor"], "strength": verified["strength"], "pack": it.weight or verified["pack"], "image": p.image.url if p.image else "", "product_pk": p.pk})
    return out

def _db_cart_totals(cart):
    total = cart.items.aggregate(t=Sum('quantity'))['t'] or 0
    return total, cart.items.count()

def _parse_body(request):
    try:
        if request.body:
            return json.loads(request.body.decode("utf-8"))
    except:
        pass
    return request.POST

@login_required_json
@require_POST
def add_to_cart(request):
    data = _parse_body(request)
    slug = data.get("slug") or data.get("product_id") or data.get("id")
    if not slug:
        return JsonResponse({"ok": False, "message": "No product was selected."}, status=400)
    product = Product.objects.filter(slug=str(slug)).first()
    if product is None and str(slug).isdigit():
        product = Product.objects.filter(pk=int(slug)).first()
    if product is None:
        return JsonResponse({"ok": False, "message": "Product not found."}, status=404)
    try:
        qty = int(data.get("qty") or data.get("quantity") or 1)
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "message": "Invalid quantity."}, status=400)
    if qty < 1 or qty > 999:
        return JsonResponse({"ok": False, "message": "Quantity must be between 1 and 999."}, status=400)
    size = data.get("size", "") or data.get("form", "")
    color = data.get("color", "") or data.get("flavor", "")
    weight = data.get("weight", "") or data.get("pack", "") or data.get("pack_size", "")
    available, variant = _get_available_stock(product, size, color, "", weight)
    if available <= 0:
        return JsonResponse({"ok": False, "message": "Sorry, this product is OUT OF STOCK."}, status=400)
    if qty > available:
        return JsonResponse({"ok": False, "message": f"Sorry, only {available} available. You cannot add {qty}."}, status=400)

    # FIX: Flash Sale promo_stock limit - if in active Flash Sale, do not allow more than remaining promo stock
    now = timezone.now()
    flash_item = FlashSaleItem.objects.filter(
        product=product,
        flash_sale__is_active=True,
        flash_sale__start_at__lte=now,
        flash_sale__end_at__gte=now
    ).first()
    if flash_item:
        if flash_item.remaining <= 0:
            return JsonResponse({"ok": False, "message": "Sorry, this Flash Sale item is sold out."}, status=400)
        if qty > flash_item.remaining:
            return JsonResponse({"ok": False, "message": f"Sorry, only {flash_item.remaining} left in Flash Sale."}, status=400)

    cart = _get_db_cart(request)
    item, _ = CartItem.objects.get_or_create(cart=cart, product=product, wholesale_product=None, size=size, color=color, weight=weight, defaults={'quantity': 0})
    new_total = item.quantity + qty
    if new_total > available:
        return JsonResponse({"ok": False, "message": f"Sorry, only {available} available. You already have {item.quantity} in cart."}, status=400)
    # FIX: Also check cart total against promo_stock
    if flash_item and new_total > flash_item.remaining:
        return JsonResponse({"ok": False, "message": f"Sorry, only {flash_item.remaining} left in Flash Sale. You already have {item.quantity} in cart."}, status=400)
    item.quantity = min(999, new_total)
    item.save()
    lst = _db_cart_to_list(cart)
    total_qty, count = _db_cart_totals(cart)
    return JsonResponse({"ok": True, "message": "Added to Cart", "qty": qty, "cart": lst, "cart_total": total_qty, "cart_count": total_qty, "count": total_qty, "created": True})


@require_GET
def get_cart_api(request):
    cart = _get_db_cart(request)
    lst = _db_cart_to_list(cart)
    total_qty, count = _db_cart_totals(cart)
    return JsonResponse({"ok": True, "cart": lst, "cart_total": total_qty, "cart_count": total_qty, "count": total_qty})

get_cart = get_cart_api

def cart_count(request):
    if not request.session.session_key:
        return JsonResponse({'count': 0, 'cart_count': 0})
    try:
        cart = Cart.objects.get(session_key=request.session.session_key)
        count = cart.items.aggregate(total=Sum('quantity'))['total'] or 0
    except Cart.DoesNotExist:
        count = 0
    return JsonResponse({'count': count, 'cart_count': count})

@require_POST
def update_cart_qty(request):
    data = _parse_body(request)
    cart = _get_db_cart(request)
    item_id = data.get("item_id")
    if item_id:
        try:
            item = CartItem.objects.get(id=item_id, cart=cart)
        except CartItem.DoesNotExist:
            return JsonResponse({"ok": False, "message": "Cart item not found."}, status=404)
    else:
        try:
            index = int(data.get("index", -1))
        except (TypeError, ValueError):
            return JsonResponse({"ok": False, "message": "Invalid cart update."}, status=400)
        items = list(cart.items.order_by('id').all())
        if not 0 <= index < len(items):
            return JsonResponse({"ok": False, "message": "Cart item not found."}, status=404)
        item = items[index]
    try:
        qty = int(data.get("qty", data.get("quantity", 1)))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "message": "Invalid cart update."}, status=400)
    if qty < 1:
        item.delete()
    else:
        if item.wholesale_product:
            wp = item.wholesale_product
            if qty < wp.min_cartons:
                return JsonResponse({"ok": False, "message": f"Minimum is {wp.min_cartons} carton(s)."}, status=400)
            if qty > wp.stock_cartons:
                return JsonResponse({"ok": False, "message": f"Sorry, only {wp.stock_cartons} cartons available."}, status=400)
            item.quantity = min(qty, 999)
            item.save()
        else:
            available, _v = _get_available_stock(item.product, item.size, item.color, "", item.weight)
            if available <= 0:
                return JsonResponse({"ok": False, "message": "Sorry, this product is OUT OF STOCK."}, status=400)
            if qty > available:
                return JsonResponse({"ok": False, "message": f"Sorry, only {available} available."}, status=400)
            item.quantity = min(qty, 999)
            item.save()
    return JsonResponse({"ok": True, "cart": _db_cart_to_list(cart)})

update_cart = update_cart_qty

@require_POST
def remove_from_cart(request):
    data = _parse_body(request)
    cart = _get_db_cart(request)
    item_id = data.get("item_id")
    if item_id:
        CartItem.objects.filter(id=item_id, cart=cart).delete()
    else:
        try:
            index = int(data.get("index", -1))
            items = list(cart.items.order_by('id').all())
            if 0 <= index < len(items):
                items[index].delete()
        except (TypeError, ValueError):
            pass
    return JsonResponse({"ok": True, "cart": _db_cart_to_list(cart)})

@require_POST
def clear_cart_api(request):
    cart = _get_db_cart(request)
    cart.items.all().delete()
    return JsonResponse({"ok": True, "cart": []})

clear_cart = clear_cart_api

def update_cart_qty_alias(request):
    return update_cart_qty(request)

def remove_cart_item(request):
    return remove_from_cart(request)

@login_required
def cart_page(request):
    cart = _get_db_cart(request)
    items = cart.items.select_related('product', 'wholesale_product').all()
    total = Decimal("0")
    for it in items:
        if it.wholesale_product:
            total += it.wholesale_product.carton_price * it.quantity
        elif it.product:
            _attach_ratings_to_product(it.product)
            it.avg_rating = it.product.avg_rating
            it.review_count = it.product.review_count
            it.stars_display = it.product.stars_display
            it.latest_review = it.product.latest_review
            verified = _cart_item_for(it.product, it.quantity, it.size, it.color, "", it.weight)
            total += Decimal(str(verified["price"])) * it.quantity
    return render(request, 'store/cart.html', {'cart': cart, 'items': items, 'total': total, 'cart_items': _db_cart_to_list(cart)})

@require_POST
def save_checkout_meta(request):
    try:
        data = json.loads(request.body.decode("utf-8")) if request.body else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = {}
    request.session["checkout_state"] = str(data.get("state", "Lagos")).strip() or "Lagos"
    request.session["checkout_coupon"] = str(data.get("coupon", "")).strip().upper()
    request.session.modified = True
    return JsonResponse({"ok": True})


@login_required
@ensure_csrf_cookie
def cart_view(request):
    more_to_love = get_more_to_love(10)
    for p in more_to_love:
        _attach_ratings_to_product(p)
    raw_cart = _db_cart_to_list(_get_db_cart(request))
    cart_items = [_attach_ratings_to_dict_item(d) for d in raw_cart]
    subtotal = sum(Decimal(str(c.get('price', 0))) * int(c.get('qty', 1)) for c in cart_items)
    return render(request, "store/cart.html", {"more_to_love": more_to_love, "related": more_to_love, "cart_items": cart_items, "items": cart_items, "subtotal": subtotal, "total": subtotal})

def _coupon_discount(coupon, subtotal):
    if coupon.discount_type == "percent":
        discount = subtotal * coupon.value / Decimal("100")
        if coupon.max_discount > 0:
            discount = min(discount, coupon.max_discount)
    else:
        discount = coupon.value
    return min(max(discount, Decimal("0")), subtotal)

@require_GET
def validate_coupon(request):
    code = request.GET.get("code", "").strip().upper()
    try:
        subtotal = Decimal(request.GET.get("subtotal", "0") or "0")
    except InvalidOperation:
        return JsonResponse({"valid": False, "message": "Invalid subtotal."}, status=400)
    if subtotal < 0:
        return JsonResponse({"valid": False, "message": "Invalid subtotal."}, status=400)
    coupon = Coupon.objects.filter(code__iexact=code).first()
    if not coupon:
        return JsonResponse({"valid": False, "message": "Invalid coupon code"})
    valid, message = coupon.is_valid(subtotal)
    if not valid:
        return JsonResponse({"valid": False, "message": message})
    discount = _coupon_discount(coupon, subtotal)
    return JsonResponse({"valid": True, "message": f"Coupon applied! You save ₦{discount:,.0f}", "code": coupon.code, "discount": float(discount)})

SHIPPING_FEES = {"Lagos": Decimal("1500"), "Abuja": Decimal("3500"), "Rivers": Decimal("4000"), "Oyo": Decimal("2500"), "Kano": Decimal("4500"), "Kaduna": Decimal("4000"), "Enugu": Decimal("4000"), "Delta": Decimal("3500"), "Other": Decimal("5000")}

def _add_product_to_db_cart(request, slug, qty, form="", flavor="", strength="", pack=""):
    product = get_object_or_404(Product, slug=slug)
    available, _v = _get_available_stock(product, form, flavor, strength, pack)
    if available <= 0:
        return False
    if qty > available:
        qty = available
    cart = _get_db_cart(request)
    item, _ = CartItem.objects.get_or_create(cart=cart, product=product, wholesale_product=None, size=form, color=flavor, weight=pack, defaults={'quantity': 0})
    item.quantity = min(available, min(999, item.quantity + int(qty)))
    item.save()
    return True


@login_required
@transaction.atomic
@ensure_csrf_cookie
def checkout(request):
    if request.method == "GET":
        product_slug = request.GET.get("product")
        if product_slug:
            try:
                qty = int(request.GET.get("qty", "1"))
            except ValueError:
                qty = 1
            _add_product_to_db_cart(request, product_slug, max(1, min(qty, 999)), request.GET.get("form", ""), request.GET.get("flavor", ""), request.GET.get("strength", ""), request.GET.get("pack", ""))
        cart = _get_db_cart(request)
        lst = _db_cart_to_list(cart)
        subtotal = Decimal("0.00")
        display_items = []
        for item in lst:
            if item.get("is_wholesale"):
                unit = Decimal(str(item.get("price", 0)))
                line = unit * int(item.get("qty", 1))
                subtotal += line
                display_items.append({"product": None, "item": item, "unit": unit, "line": line, "is_wholesale": True})
                continue
            product = Product.objects.filter(slug=item.get("slug")).first()
            if not product:
                continue
            verified = _cart_item_for(product, int(item.get("qty", 1)), item.get("form"), item.get("flavor"), item.get("strength"), item.get("pack"))
            unit = Decimal(str(verified["price"]))
            line = unit * int(item.get("qty", 1))
            subtotal += line
            display_items.append({"product": product, "item": verified, "unit": unit, "line": line, "is_wholesale": False})
        saved_address = _get_saved_address(request)
        state = request.session.get("checkout_state", saved_address.get('state') or "Lagos")
        shipping = Decimal("0") if subtotal >= Decimal("50000") else SHIPPING_FEES.get(state, SHIPPING_FEES["Other"])
        extra_discount = (subtotal * Decimal("0.01")).quantize(Decimal("1")) if subtotal > 0 else Decimal("0")
        wallet_balance = Decimal("0.00")
        if request.user.is_authenticated:
            try:
                from dispute.models import Wallet
                wallet_obj, _ = Wallet.objects.get_or_create(user=request.user, defaults={"balance": Decimal("0.00")})
                wallet_balance = wallet_obj.balance
            except Exception:
                wallet_balance = Decimal("0.00")
        return render(request, "store/checkout.html", {"checkout_state": state, "checkout_coupon": request.session.get("checkout_coupon", ""), "cart_items": lst, "display_items": display_items, "subtotal": subtotal, "shipping_fee": shipping, "extra_discount": extra_discount, "total": max(Decimal("0"), subtotal + shipping - extra_discount), "wallet_balance": wallet_balance, "saved_address": saved_address})
    if request.method != "POST":
        return JsonResponse({"success": False, "message": "Method not allowed."}, status=405)
    try:
        data = json.loads(request.body.decode("utf-8")) if request.body else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"success": False, "message": "Invalid checkout data."}, status=400)
    name = str(data.get("name", "")).strip()
    phone = str(data.get("phone", "")).strip()
    address = str(data.get("address", "")).strip()
    email = str(data.get("email", "")).strip()
    state = str(data.get("state", request.session.get("checkout_state", "Lagos"))).strip() or "Lagos"
    note = str(data.get("note", "")).strip()
    payment_method = str(data.get("pay", "cod")).strip().lower()
    if payment_method in ("flutterwave", "opay"):
        payment_method = "paystack"
    if not name or not phone or not address:
        return JsonResponse({"success": False, "message": "Name, Phone and Address are required."}, status=400)
    # === SAVED ADDRESS: Save after every checkout ===
    if data.get('save_address', True):
        request.session['saved_address'] = {'name': name, 'phone': phone, 'email': email, 'address': address, 'state': state}
        request.session['last_phone'] = phone
        request.session['checkout_state'] = state
        request.session.modified = True
    allowed_payments = {choice[0] for choice in Order.PAYMENT_CHOICES}
    if payment_method not in allowed_payments:
        if payment_method == "transfer":
            payment_method = "cod"
            note = (note + " | Wants Bank Transfer").strip()
        else:
            return JsonResponse({"success": False, "message": "Invalid payment method."}, status=400)
    cart = _get_db_cart(request)
    lst = _db_cart_to_list(cart)
    if not lst:
        return JsonResponse({"success": False, "message": "Cart empty"}, status=400)
    verified_items = []
    subtotal = Decimal("0.00")
    for item in lst:
        qty = max(1, min(999, int(item.get("qty", 1))))
        if item.get("is_wholesale"):
            try:
                from wholesale.models import WholesaleProduct
            except Exception:
                return JsonResponse({"success": False, "message": "Wholesale app not installed."}, status=400)
            wp = WholesaleProduct.objects.filter(slug=item.get("slug")).first()
            if not wp:
                return JsonResponse({"success": False, "message": f"{item.get('name', 'Wholesale product')} is no longer available."}, status=400)
            if qty < wp.min_cartons:
                return JsonResponse({"success": False, "message": f"Minimum for {wp.name} is {wp.min_cartons} carton(s)."}, status=400)
            if qty > wp.stock_cartons:
                return JsonResponse({"success": False, "message": f"Sorry, only {wp.stock_cartons} cartons left for {wp.name}."}, status=400)
            unit_price = wp.carton_price
            line_total = unit_price * qty
            subtotal += line_total
            verified_items.append(("wholesale", wp, {"form": f"{qty} Carton(s)", "flavor": f"{wp.pieces_per_carton} pcs/carton", "strength": "", "pack": ""}, unit_price, qty, line_total))
            continue
        product = Product.objects.filter(slug=item.get("slug")).first()
        if not product:
            return JsonResponse({"success": False, "message": f"{item.get('name', 'A product')} is no longer available."}, status=400)
        available_check, _vc = _get_available_stock(product, item.get("form"), item.get("flavor"), item.get("strength"), item.get("pack"))
        if available_check <= 0:
            return JsonResponse({"success": False, "message": f"{product.name} is OUT OF STOCK."}, status=400)
        if qty > available_check:
            return JsonResponse({"success": False, "message": f"Sorry, only {available_check} left for {product.name}. You tried to order {qty}."}, status=400)
        verified = _cart_item_for(product, qty, item.get("form"), item.get("flavor"), item.get("strength"), item.get("pack"))
        unit_price = Decimal(str(verified["price"]))
        line_total = unit_price * qty
        subtotal += line_total
        verified_items.append(("retail", product, verified, unit_price, qty, line_total))
    shipping = Decimal("0") if subtotal >= Decimal("50000") else SHIPPING_FEES.get(state, SHIPPING_FEES["Other"])
    extra_discount = (subtotal * Decimal("0.01")).quantize(Decimal("1"))
    coupon = None
    coupon_discount = Decimal("0")
    coupon_data = data.get("coupon") or {}
    coupon_code = str(coupon_data.get("code", "") or data.get("coupon_code", "") or request.session.get("checkout_coupon", "")).strip()
    if coupon_code:
        coupon = Coupon.objects.select_for_update().filter(code__iexact=coupon_code).first()
        if coupon:
            is_valid, _ = coupon.is_valid(subtotal)
            if is_valid:
                coupon_discount = _coupon_discount(coupon, subtotal)
            else:
                coupon = None
    total = max(Decimal("0"), subtotal + shipping - extra_discount - coupon_discount)
    wallet_obj = None
    if payment_method == "wallet":
        if not request.user.is_authenticated:
            return JsonResponse({"success": False, "message": "Please login to use Wallet."}, status=400)
        try:
            from dispute.models import Wallet
            wallet_obj, _ = Wallet.objects.get_or_create(user=request.user, defaults={"balance": Decimal("0.00")})
        except Exception as e:
            return JsonResponse({"success": False, "message": "Wallet not available."}, status=400)
        if wallet_obj.balance < total:
            return JsonResponse({"success": False, "message": f"Wallet balance ₦{wallet_obj.balance} not enough for ₦{total}."}, status=400)
    order = Order.objects.create(customer_name=name, phone=phone, email=email or None, address=address, state=state, note=note, subtotal=subtotal, shipping_fee=shipping, extra_discount=extra_discount, coupon_code=coupon.code if coupon else "", coupon_discount=coupon_discount, total=total, payment_method=payment_method, payment_status="unpaid", status="pending")
    if payment_method == "wallet" and wallet_obj is not None:
        wallet_obj.balance -= total
        wallet_obj.save(update_fields=["balance"])
        try:
            from store.models import WalletTransaction
            WalletTransaction.objects.create(user=request.user, amount=-total, transaction_type="debit", description=f"Order {order.order_number} - Paid with Wallet", order=order)
        except Exception:
            pass
        order.payment_status = "paid"
        order.save(update_fields=["payment_status"])
    for kind, product, item, unit_price, qty, line_total in verified_items:
        if kind == "wholesale":
            OrderItem.objects.create(order=order, product_name=f"{product.name} - WHOLESALE", product_id=None, image=request.build_absolute_uri(product.image.url) if product.image else "", variant=f"{qty} Carton(s) = {qty * product.pieces_per_carton} pieces", price=unit_price, quantity=qty, subtotal=line_total)
            if payment_method == "paystack":
                continue
            from wholesale.models import WholesaleProduct
            locked_wp = WholesaleProduct.objects.select_for_update().get(pk=product.pk)
            if locked_wp.stock_cartons < qty:
                raise ValueError(f"Sorry, only {locked_wp.stock_cartons} cartons left for {product.name}.")
            locked_wp.stock_cartons -= qty
            locked_wp.sold_count += qty
            locked_wp.save(update_fields=["stock_cartons", "sold_count"])
        else:
            variant_text = " / ".join(value for value in (item["form"], item["flavor"], item["strength"], item["pack"]) if value)
            OrderItem.objects.create(order=order, product_name=product.name, product_id=product.pk, image=request.build_absolute_uri(product.image.url) if product.image else "", variant=variant_text or "Default", price=unit_price, quantity=qty, subtotal=line_total)
            if payment_method == "paystack":
                continue
            locked_product = Product.objects.select_for_update().get(pk=product.pk)
            variant = _get_product_variant(locked_product, item["form"], item["flavor"], item["strength"], item["pack"])
            if variant:
                locked_variant = ProductVariant.objects.select_for_update().get(pk=variant.pk)
                if locked_variant.stock < qty:
                    raise ValueError(f"Sorry, only {locked_variant.stock} left for {product.name}.")
                locked_variant.stock -= qty
                locked_variant.save(update_fields=["stock"])
            else:
                if locked_product.stock < qty:
                    raise ValueError(f"Sorry, only {locked_product.stock} left for {product.name}.")
                locked_product.stock -= qty
                locked_product.save(update_fields=["stock"])
    if coupon:
        coupon.used_count += 1
        coupon.save(update_fields=["used_count"])
    if payment_method != "paystack":
        for kind, product, item, unit_price, qty, line_total in verified_items:
            if kind == "wholesale":
                continue
            flash_item = FlashSaleItem.objects.filter(product=product, flash_sale__is_active=True).first()
            if flash_item:
                FlashSaleItem.objects.filter(id=flash_item.id).update(sold_count=F('sold_count') + qty)
        order.flash_sale_updated = True
        order.save(update_fields=["flash_sale_updated"])
    cart.items.all().delete()
    request.session["checkout_coupon"] = ""
    request.session["last_order_number"] = order.order_number
    request.session.modified = True
    if payment_method == "paystack":
        return JsonResponse({"success": True, "message": "Order placed! Redirecting to Paystack...", "order_number": order.order_number, "total": float(total), "payment_method": "paystack", "paystack_url": f"/store/paystack/pay/{order.order_number}/"})
    return JsonResponse({"success": True, "message": "Order placed!", "order_number": order.order_number, "total": float(total), "payment_method": payment_method})

def _can_access_order(request, order):
    if request.user.is_staff:
        return True
    if request.session.get("last_order_number") == order.order_number:
        return True
    if request.user.is_authenticated:
        return _get_user_orders(request.user).filter(pk=order.pk).exists()
    return False

def _pay_error_response(request, order, message):
    if not _can_access_order(request, order):
        return redirect("track_order")
    return render(request, "store/order_success.html", {"order": order, "pay_error": message})

def order_success_view(request, order_number):
    order = get_object_or_404(Order, order_number=order_number)
    if not _can_access_order(request, order):
        return redirect("track_order")
    return render(request, "store/order_success.html", {"order": order})

@login_required(login_url='/accounts/login/')
def dashboard_view(request):
    user = request.user
    base_orders = _get_user_orders(user)
    wishlist_count = Wishlist.objects.filter(user=user).count()
    wallet_balance = Decimal("0.00")
    try:
        from dispute.models import Wallet
        w, _ = Wallet.objects.get_or_create(user=user, defaults={"balance": Decimal("0.00")})
        wallet_balance = w.balance
    except Exception:
        pass

    # --- GOOGLE PROFILE ---
    google_avatar = None
    google_name = None
    try:
        from allauth.socialaccount.models import SocialAccount
        acc = SocialAccount.objects.filter(user=user, provider='google').first()
        if acc:
            google_avatar = acc.get_avatar_url()
            if not google_avatar:
                google_avatar = acc.extra_data.get('picture')
            google_name = acc.extra_data.get('name')
    except Exception:
        pass

    more_to_love = get_more_to_love(10)
    notif_q = _get_user_notifications_q(user)
    notifications = Notification.objects.filter(notif_q).order_by('-created_at').distinct()[:20]
    unread_count = Notification.objects.filter(notif_q, is_read=False).distinct().count()
    context = {
        'user_obj': user,
        'google_avatar': google_avatar,
        'google_name': google_name,
        'wishlist_count': wishlist_count,
        'wallet_balance': wallet_balance,
        'unpaid_count': base_orders.filter(Q(status__iexact='pending') | Q(payment_status__iexact='unpaid')).count(),
        'to_be_shipped_count': base_orders.filter(status__iexact='confirmed').count(),
        'shipped_count': base_orders.filter(status__in=['shipped','in_transit','out_for_delivery']).count(),
        'to_be_reviewed_count': base_orders.filter(status__iexact='delivered').count(),
        'coupons_count': Coupon.objects.filter(active=True).count(),
        'total_orders': base_orders.count(),
        'more_to_love': more_to_love, 'related': more_to_love,
        'notifications': notifications, 'unread_count': unread_count
    }
    return render(request, "store/dashboard.html", context)

@login_required(login_url='/accounts/login/')
def my_orders_view(request):
    base_orders = _get_user_orders(request.user)
    status_filter = request.GET.get('status','').strip().lower()
    q = request.GET.get('q','').strip()
    orders = base_orders.order_by("-created_at").prefetch_related('items')
    if status_filter == 'pending':
        orders = orders.filter(Q(status__iexact='pending') | Q(payment_status__iexact='unpaid'))
    elif status_filter == 'processing':
        orders = orders.filter(status__iexact='confirmed')
    elif status_filter == 'processed':
        orders = orders.filter(status__iexact='shipped')
    elif status_filter == 'completed':
        orders = orders.filter(status__iexact='delivered')
    elif status_filter in ('pending','confirmed','shipped','delivered','cancelled'):
        orders = orders.filter(status__iexact=status_filter)
    if q:
        orders = orders.filter(Q(order_number__icontains=q) | Q(items__product_name__icontains=q) | Q(customer_name__icontains=q)).distinct()
    more_to_love = get_more_to_love(10)
    context = {'orders': orders, 'q': q, 'status_filter': status_filter, 'to_pay_count': base_orders.filter(Q(status__iexact='pending') | Q(payment_status__iexact='unpaid')).count(), 'processing_count': base_orders.filter(status__iexact='confirmed').count(), 'processed_count': base_orders.filter(status__iexact='shipped').count(), 'completed_count': base_orders.filter(status__iexact='delivered').count(), 'more_to_love': more_to_love, 'related': more_to_love}
    return render(request, "store/my_orders.html", context)

@login_required(login_url='/accounts/login/')
def order_detail_view(request, order_number):
    if request.user.is_staff:
        order = get_object_or_404(Order, order_number=order_number)
    else:
        order = get_object_or_404(_get_user_orders(request.user), order_number=order_number)
    return render(request, "store/order_detail.html", {"order": order})

def _paystack_headers():
    return {"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}", "Content-Type": "application/json"}

def paystack_init(request, order_number):
    order = get_object_or_404(Order, order_number=order_number)
    if not _can_access_order(request, order):
        return redirect("track_order")
    if order.payment_status == "paid":
        return redirect("order_success", order_number=order.order_number)
    email = order.email or "customer@naturescure.ng"
    callback_url = request.build_absolute_uri(f"/store/paystack/verify/{order.order_number}/")
    payload = {"email": email, "amount": int(order.total * 100), "reference": f"{order.order_number}-{order.id}", "callback_url": callback_url, "metadata": {"order_number": order.order_number, "customer_name": order.customer_name}}
    try:
        res = requests.post("https://api.paystack.co/transaction/initialize", json=payload, headers=_paystack_headers(), timeout=20)
        data = res.json()
    except Exception:
        return JsonResponse({"success": False, "message": "Paystack no connect. Try again."}, status=500)
    if not data.get("status"):
        return JsonResponse({"success": False, "message": data.get("message", "Paystack error")}, status=400)
    try:
        order.payment_reference = data["data"]["reference"]
        order.save(update_fields=["payment_reference"])
    except Exception:
        pass
    return redirect(data["data"]["authorization_url"])

def paystack_verify(request, order_number):
    order = get_object_or_404(Order, order_number=order_number)
    reference = request.GET.get("reference") or getattr(order, "payment_reference", "") or f"{order.order_number}-{order.id}"
    try:
        res = requests.get(f"https://api.paystack.co/transaction/verify/{reference}", headers=_paystack_headers(), timeout=20)
        data = res.json()
    except Exception:
        return _pay_error_response(request, order, "Verify fail, contact us.")
    if data.get("status") and data["data"].get("status") == "success":
        expected_amount = int((Decimal(str(order.total)) * 100).to_integral_value())
        paid_amount = data["data"].get("amount")
        paid_currency = data["data"].get("currency")
        paid_reference = data["data"].get("reference")
        if paid_amount != expected_amount or paid_currency != "NGN" or paid_reference != reference:
            return _pay_error_response(request, order, "Payment amount no match order total. Contact us.")
        if order.payment_status == "paid":
            return redirect("order_success", order_number=order.order_number)
        with transaction.atomic():
            locked_order = Order.objects.select_for_update().get(pk=order.pk)
            if locked_order.payment_status != "paid":
                for order_item in locked_order.items.all():
                    qty = int(order_item.quantity or 0)
                    if qty <= 0:
                        continue
                    if order_item.product_id is None and "WHOLESALE" in (order_item.product_name or ""):
                        try:
                            from wholesale.models import WholesaleProduct
                            wp = WholesaleProduct.objects.filter(name__iexact=order_item.product_name.replace(" - WHOLESALE","")).first()
                            if wp:
                                lwp = WholesaleProduct.objects.select_for_update().get(pk=wp.pk)
                                lwp.stock_cartons = max(0, lwp.stock_cartons - qty)
                                lwp.sold_count += qty
                                lwp.save(update_fields=["stock_cartons", "sold_count"])
                        except Exception:
                            pass
                        continue
                    variant = None
                    try:
                        v_text = (order_item.variant or "").strip()
                        if v_text and v_text != "Default":
                            parts = [p.strip() for p in v_text.split(" / ") if p.strip()]
                            for cand in ProductVariant.objects.filter(product_id=order_item.product_id):
                                cand_vals = [str(getattr(cand, f) or "").strip() for f in ["form", "flavor", "strength", "pack_size"]]
                                if parts and all(p in cand_vals for p in parts):
                                    variant = cand
                                    break
                    except:
                        variant = None
                    if variant:
                        lv = ProductVariant.objects.select_for_update().get(pk=variant.pk)
                        if lv.stock < qty:
                            lv.stock = 0
                            lv.save(update_fields=["stock"])
                        else:
                            lv.stock -= qty
                            lv.save(update_fields=["stock"])
                    else:
                        lp = Product.objects.select_for_update().get(pk=order_item.product_id)
                        if lp.stock < qty:
                            lp.stock = 0
                            lp.save(update_fields=["stock"])
                        else:
                            lp.stock -= qty
                            lp.save(update_fields=["stock"])
                old_status = locked_order.status
                card = data["data"].get("authorization") or {}
                locked_order.payment_status = "paid"
                locked_order.status = "confirmed"
                locked_order.payment_reference = data["data"].get("reference") or reference
                locked_order.card_brand = card.get("brand", "") or ""
                locked_order.card_last4 = card.get("last4", "") or ""
                locked_order.card_expiry = f"{card.get('exp_month','')}/{card.get('exp_year','')}" if card.get("exp_month") else ""
                locked_order.bonus_earned = Decimal("0")
                locked_order.stock_restored = False
                locked_order.save()
                order = locked_order
                from .notifications import notify_order_status
                notify_order_status(order, old_status=old_status)
        if not order.flash_sale_updated:
            for order_item in order.items.all():
                if order_item.product_id is None:
                    continue
                flash_item = FlashSaleItem.objects.filter(product_id=order_item.product_id, flash_sale__is_active=True).first()
                if flash_item:
                    FlashSaleItem.objects.filter(id=flash_item.id).update(sold_count=F('sold_count') + order_item.quantity)
            order.flash_sale_updated = True
            order.save(update_fields=["flash_sale_updated"])
        return redirect("order_success", order_number=order.order_number)
    if order.payment_status != "paid" and _can_access_order(request, order):
        order.payment_status = "failed"
        order.save(update_fields=["payment_status"])
    return _pay_error_response(request, order, "Payment no complete. Try again.")

@login_required(login_url='/accounts/login/')
def payment_view(request):
    user = request.user
    base_orders = _get_user_orders(user)
    bonus_balance = 0
    seen = {}
    for o in base_orders.filter(payment_status='paid').exclude(card_last4='').order_by('-created_at'):
        if o.card_last4 not in seen:
            seen[o.card_last4] = {'brand': o.card_brand or 'Card', 'last4': o.card_last4, 'expiry': o.card_expiry or '', 'order_number': o.order_number}
    cards = list(seen.values())
    transactions = base_orders.filter(payment_status='paid').order_by('-created_at')[:10]
    context = {'user_obj': user, 'bonus_balance': bonus_balance, 'cards': cards, 'transactions': transactions, 'more_to_love': get_more_to_love(10)}
    return render(request, "store/payment.html", context)

@login_required(login_url='/accounts/login/')
def returns_view(request):
    user = request.user
    base_orders = _get_user_orders(user)
    returns = base_orders.filter(status__in=['cancelled','delivered','refunded']).order_by('-created_at')
    context = {'user_obj': user, 'returns': returns, 'orders': returns, 'more_to_love': get_more_to_love(10)}
    return render(request, "store/returns.html", context)

def beauty_page(request):
    beauty_products = list(Product.objects.filter(show_in_beauty=True).order_by('?'))
    for p in beauty_products:
        _attach_ratings_to_product(p)
    _attach_sold_count(beauty_products)
    def get_beauty_section(section):
        return [p for p in beauty_products if p.beauty_section == section]
    beauty_unassigned = [p for p in beauty_products if not p.beauty_section]
    context = {
        'beauty_products': beauty_products,
        'beauty_unassigned': beauty_unassigned,
        'products': beauty_products,
        'whitening': get_beauty_section('whitening'),
        'body_care': get_beauty_section('body_care'),
        'shape': get_beauty_section('shape'),
        'hair': get_beauty_section('hair'),
        'gummies': get_beauty_section('gummies'),
    }
    return render(request, 'beauty.html', context)

from django.contrib import messages
from urllib.parse import quote as _quote

def seller_page(request):
    if request.method == "POST":
        brand = request.POST.get("brand_name", "").strip()
        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip()
        whatsapp = request.POST.get("whatsapp", "").strip()
        country = request.POST.get("country", "").strip()
        plan = request.POST.get("plan", "starter").strip()
        products = request.POST.get("products", "").strip()
        plans = {"starter": "Starter Seller — ₦20,000 / month (20 products)", "growth": "Growth Seller — ₦50,000 / month (50 products + Flash Sale)", "pro": "Pro Seller — ₦100,000 / month (100 products + Flash Sale + Email Marketing)"}
        plan_text = plans.get(plan, plans["starter"])
        msg = f"NEW SELLER APPLICATION\n\nBrand: {brand}\nName: {full_name}\nEmail: {email}\nWhatsApp: {whatsapp}\nCountry: {country}\nPlan: {plan_text}\nProducts: {products}"
        wa_link = f"https://wa.me/2349067786259?text={_quote(msg)}"
        messages.success(request, "Application received! We go reply you within 24 hours.")
        return redirect(f"/store/sell-with-us/pay/?plan={plan}")
    selected_plan = request.GET.get("plan", "starter")
    if selected_plan not in ["starter", "growth", "pro"]:
        selected_plan = "starter"
    return render(request, "store/seller.html", {"selected_plan": selected_plan})

def seller_pay(request):
    plan = request.GET.get("plan", request.POST.get("plan", "starter")).strip()
    if plan not in ["starter", "growth", "pro"]:
        plan = "starter"
    plans = {"starter": {"name": "Starter Seller", "price": 20000, "desc": "20 Products • Free Store Page"}, "growth": {"name": "Growth Seller", "price": 50000, "desc": "50 Products + Flash Sale"}, "pro": {"name": "Pro Seller", "price": 100000, "desc": "100 Products + Flash Sale + Email Marketing"}}
    p = plans[plan]
    if request.method == "POST":
        request.session["seller_brand"] = request.POST.get("brand_name", "")
        request.session["seller_name"] = request.POST.get("full_name", "")
        request.session["seller_email"] = request.POST.get("email", "")
        request.session["seller_whatsapp"] = request.POST.get("whatsapp", "")
        request.session["seller_country"] = request.POST.get("country", "")
        request.session["seller_plan"] = plan
        request.session["seller_products"] = request.POST.get("products", "")
    return render(request, "store/seller_pay.html", {"plan": plan, "plan_name": p["name"], "plan_price": p["price"], "plan_desc": p["desc"], "seller_brand": request.session.get("seller_brand", ""), "seller_email": request.session.get("seller_email", "")})

def seller_pay_init(request, plan):
    if plan not in ["starter", "growth", "pro"]:
        plan = "starter"
    prices = {"starter": 20000, "growth": 50000, "pro": 100000}
    amount = prices[plan] * 100
    email = request.session.get("seller_email") or request.GET.get("email") or "seller@naturescure.ng"
    brand = request.session.get("seller_brand", "New Seller")
    reference = f"SELLER-{plan.upper()}-{timezone.now().strftime('%Y%m%d%H%M%S')}-{random.randint(1000,9999)}"
    callback_url = request.build_absolute_uri(f"/store/sell-with-us/pay/verify/{reference}/")
    payload = {"email": email, "amount": amount, "reference": reference, "callback_url": callback_url, "metadata": {"type": "seller_subscription", "plan": plan, "brand": brand, "seller_name": request.session.get("seller_name", ""), "seller_whatsapp": request.session.get("seller_whatsapp", ""), "seller_country": request.session.get("seller_country", ""), "seller_products": request.session.get("seller_products", "")}}
    try:
        res = requests.post("https://api.paystack.co/transaction/initialize", json=payload, headers=_paystack_headers(), timeout=20)
        data = res.json()
    except Exception:
        return JsonResponse({"success": False, "message": "Paystack no connect. Try again."}, status=500)
    if not data.get("status"):
        return JsonResponse({"success": False, "message": data.get("message", "Paystack error")}, status=400)
    return redirect(data["data"]["authorization_url"])

def seller_pay_verify(request, reference):
    try:
        res = requests.get(f"https://api.paystack.co/transaction/verify/{reference}", headers=_paystack_headers(), timeout=20)
        data = res.json()
    except Exception:
        return render(request, "store/seller_pay_success.html", {"success": False, "message": "Verify fail, contact us on WhatsApp."})
    if data.get("status") and data["data"].get("status") == "success":
        md = data["data"].get("metadata", {}) or {}
        plan = md.get("plan", "starter")
        brand = md.get("brand", request.session.get("seller_brand", ""))
        amount = data["data"].get("amount", 0) // 100
        for k in ["seller_brand","seller_name","seller_email","seller_whatsapp","seller_country","seller_plan","seller_products"]:
            request.session.pop(k, None)
        return render(request, "store/seller_pay_success.html", {"success": True, "plan": plan, "brand": brand, "amount": amount, "reference": reference})
    return render(request, "store/seller_pay_success.html", {"success": False, "message": "Payment no complete. Try again."})

@login_required(login_url='/accounts/login/')
def mark_notifications_read(request):
    notif_q = _get_user_notifications_q(request.user)
    Notification.objects.filter(notif_q, is_read=False).update(is_read=True)
    return redirect('dashboard')

def return_policy_view(request):
    return render(request, 'store/return_policy.html')

@login_required(login_url='/accounts/login/')
def wishlist_view(request):
    items = Wishlist.objects.filter(user=request.user).select_related('product').order_by('-created_at')
    for w in items:
        _attach_ratings_to_product(w.product)
    return render(request, "store/wishlist.html", {
        "wishlist_items": items,
        "wishlist_count": items.count(),
        "more_to_love": get_more_to_love(10),
    })

@login_required(login_url='/accounts/login/')
@require_POST
def toggle_wishlist(request):
    data = _parse_body(request)
    slug = data.get("slug") or data.get("product_id") or data.get("id")
    product = Product.objects.filter(slug=str(slug)).first()
    if not product and str(slug).isdigit():
        product = Product.objects.filter(pk=int(slug)).first()
    if not product:
        return JsonResponse({"ok": False, "message": "Product not found."}, status=404)
    obj, created = Wishlist.objects.get_or_create(user=request.user, product=product)
    if not created:
        obj.delete()
        return JsonResponse({"ok": True, "wishlisted": False, "message": "Removed from Wishlist", "count": Wishlist.objects.filter(user=request.user).count()})
    return JsonResponse({"ok": True, "wishlisted": True, "message": "Added to Wishlist", "count": Wishlist.objects.filter(user=request.user).count()})

@login_required(login_url='/accounts/login/')
@require_POST
def remove_from_wishlist(request):
    data = _parse_body(request)
    slug = data.get("slug") or data.get("product_id") or data.get("id")
    Wishlist.objects.filter(user=request.user, product__slug=str(slug)).delete()
    if str(slug).isdigit():
        Wishlist.objects.filter(user=request.user, product_id=int(slug)).delete()
    return JsonResponse({"ok": True, "message": "Removed", "count": Wishlist.objects.filter(user=request.user).count()})

def privacy_policy_view(request):
    return render(request, "store/privacy_policy.html")

def terms_view(request):
    return render(request, "store/terms.html")


def track_order_view(request):
    order = None
    error = ""
    order_number = ""
    phone = ""
    if request.method == "POST":
        order_number = request.POST.get("order_number", "").strip()
        phone = request.POST.get("phone", "").strip()
        normalized = _normalize_phone(phone)
        candidate = Order.objects.filter(order_number__iexact=order_number).prefetch_related("items").first()
        if candidate and normalized and _normalize_phone(candidate.phone) == normalized:
            order = candidate
        else:
            error = "Order no found. Check order number and phone number wey you use checkout."
    steps = ["pending", "confirmed", "shipped", "out_for_delivery", "delivered"]
    current_step = -1
    if order:
        status = (order.status or "pending").lower()
        if status == "in_transit":
            status = "shipped"
        if status in steps:
            current_step = steps.index(status)
    return render(request, "store/track_order.html", {"order": order, "error": error, "order_number": order_number, "phone": phone, "steps": steps, "current_step": current_step})