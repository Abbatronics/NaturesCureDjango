import json
from decimal import Decimal
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.views.decorators.http import require_POST, require_GET
from django.views.decorators.csrf import ensure_csrf_cookie
# FIXED: Your app is shop, not store
from store.models import Category, Cart, CartItem
from .models import WholesaleProduct

def _get_db_cart(request):
    # SAME cart as retail - same session_key, same Cart table
    if not request.session.session_key:
        request.session.create()
    cart, _ = Cart.objects.get_or_create(session_key=request.session.session_key)
    return cart

def _db_cart_to_list(cart):
    # Same format as shop/views.py - so cart.html understands both
    out = []
    for it in cart.items.select_related('product', 'wholesale_product').order_by('id').all():
        if it.wholesale_product:
            wp = it.wholesale_product
            out.append({
                "id": it.id,
                "slug": wp.slug,
                "name": wp.name,
                "price": float(wp.carton_price),
                "basePrice": float(wp.carton_price),
                "qty": it.quantity,
                "quantity": it.quantity,
                "is_wholesale": True,
                "pieces_per_carton": wp.pieces_per_carton,
                "total_pieces": it.quantity * wp.pieces_per_carton,
                "min_cartons": wp.min_cartons,
                "form": "",
                "flavor": "",
                "strength": "",
                "pack": "",
                "image": wp.image.url if wp.image else "",
            })
            continue
        if not it.product:
            continue
        p = it.product
        out.append({
            "id": it.id,
            "slug": p.slug,
            "name": p.name,
            "price": float(p.price),
            "basePrice": float(p.old_price or p.price),
            "qty": it.quantity,
            "quantity": it.quantity,
            "is_wholesale": False,
            "pieces_per_carton": 0,
            "total_pieces": it.quantity,
            "min_cartons": 0,
            "form": it.size or "",
            "flavor": it.color or "",
            "strength": "",
            "pack": it.weight or "",
            "image": p.image.url if p.image else "",
        })
    return out

def _parse_body(request):
    try:
        if request.body:
            return json.loads(request.body.decode("utf-8"))
    except Exception:
        pass
    return request.POST

@ensure_csrf_cookie
def wholesale_list(request):
    products = WholesaleProduct.objects.filter(is_active=True).select_related('category')
    category_id = request.GET.get('category')
    if category_id:
        products = products.filter(category_id=category_id)
    categories = Category.objects.all().order_by("name")
    return render(request, 'wholesale/wholesale_list.html', {
        'products': products,
        'categories': categories,
        'selected_category': category_id or "",
    })

@ensure_csrf_cookie
def wholesale_detail(request, slug):
    product = get_object_or_404(WholesaleProduct, slug=slug, is_active=True)
    # Related wholesale in same category
    related = WholesaleProduct.objects.filter(category=product.category, is_active=True).exclude(pk=product.pk).order_by('-created_at')[:8]
    return render(request, 'wholesale/wholesale_detail.html', {
        'product': product,
        'related': related,
    })

@require_POST
def add_wholesale_to_cart(request, slug=None):
    # Works for BOTH: POST /wholesale/add/<slug>/ AND JSON {"slug": "...", "cartons": 2}
    if not request.user.is_authenticated:
        if request.content_type and 'application/json' in request.content_type:
            return JsonResponse({
                "ok": False,
                "requires_login": True,
                "message": "Please login or register to use cart.",
                "login_url": "/accounts/login/?next=/store/cart/",
            }, status=401)
        return redirect('/accounts/login/?next=/wholesale/')

    data = _parse_body(request)
    if not slug:
        slug = data.get("slug") or data.get("product_id") or data.get("id")
    if not slug:
        return JsonResponse({"ok": False, "message": "No wholesale product selected."}, status=400)

    product = WholesaleProduct.objects.filter(slug=str(slug), is_active=True).first()
    if not product:
        # If called from normal form POST, redirect back with error
        if 'application/json' not in (request.content_type or ''):
            return redirect('wholesale_list')
        return JsonResponse({"ok": False, "message": "Wholesale product not found."}, status=404)

    try:
        cartons = int(data.get("cartons") or data.get("qty") or data.get("quantity") or product.min_cartons)
    except (TypeError, ValueError):
        cartons = product.min_cartons

    # === RULE 1: MIN CARTONS ===
    if cartons < product.min_cartons:
        msg = f"Minimum order is {product.min_cartons} carton(s) for {product.name}."
        # JSON (from cart page / AJAX)
        if request.content_type and 'application/json' in request.content_type:
            return JsonResponse({"ok": False, "message": msg}, status=400)
        # Normal form - still add min, don't error out
        cartons = product.min_cartons

    # === RULE 2: STOCK ===
    if product.stock_cartons <= 0:
        msg = f"Sorry, {product.name} is OUT OF STOCK."
        if request.content_type and 'application/json' in request.content_type:
            return JsonResponse({"ok": False, "message": msg}, status=400)
        return redirect('wholesale_detail', slug=product.slug)

    if cartons > product.stock_cartons:
        msg = f"Sorry, only {product.stock_cartons} carton(s) available for {product.name}."
        if request.content_type and 'application/json' in request.content_type:
            return JsonResponse({"ok": False, "message": msg}, status=400)
        cartons = product.stock_cartons

    cart = _get_db_cart(request)

    # SAME cart, SAME CartItem table as retail - product=None, wholesale_product=product
    item, created = CartItem.objects.get_or_create(
        cart=cart,
        wholesale_product=product,
        product=None,
        defaults={'quantity': 0, 'size': '', 'color': '', 'weight': ''}
    )
    new_total = item.quantity + cartons if not created else cartons
    # If already in cart, check total doesn't exceed stock
    if new_total > product.stock_cartons:
        msg = f"Sorry, only {product.stock_cartons} carton(s) available. You already have {item.quantity} in cart."
        if request.content_type and 'application/json' in request.content_type:
            return JsonResponse({"ok": False, "message": msg}, status=400)
        return redirect('wholesale_detail', slug=product.slug)

    item.quantity = min(999, new_total)
    item.save()

    lst = _db_cart_to_list(cart)
    total_qty = sum(i['qty'] for i in lst)

    # If AJAX / JSON - return cart for cart.html to update without reload
    if request.content_type and 'application/json' in request.content_type:
        return JsonResponse({
            "ok": True,
            "message": f"Added {cartons} carton(s) to cart - {cartons * product.pieces_per_carton} pieces total",
            "qty": cartons,
            "cart": lst,
            "cart_total": total_qty,
            "cart_count": total_qty,
            "count": total_qty,
        })

    # Normal form POST - go to cart page
    return redirect('cart')

# Alias so old urls.py still works if you used different name
add_to_cart = add_wholesale_to_cart
wholesale_add_to_cart = add_wholesale_to_cart