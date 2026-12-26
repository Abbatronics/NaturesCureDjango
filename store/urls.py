from django.urls import path
from . import views
from .views import privacy_policy_view, terms_view

urlpatterns = [
    # Home / Shop
    path('', views.home, name='home'),
    path('shop/', views.shop_page, name='shop_page'),
    path('flash-sale/', views.flash_sale_page, name='flash_sale'),

    # ===== SELLER PAGE - FOR FOREIGN SELLERS =====
    path('sell-with-us/', views.seller_page, name='seller_page'),
    path('seller/', views.seller_page, name='seller_page_alias'),

    # ===== SEARCH - BOTH URLS, SO base.html + old code go work =====
    path('api/live-search/', views.live_search, name='live_search'),
    path('search/live/', views.live_search, name='live_search_alias'),
    path('api/image-search/', views.image_search, name='image_search'),
    path('search/image/', views.image_search, name='image_search_alias'),

    # Product Details + Reviews - NO AI OVERVIEW
    path('product/<slug:slug>/', views.product_detail, name='product_detail'),
    path('product/<slug:slug>/review/', views.submit_review, name='submit_review'),

    # Cart - Pages
    path('cart/', views.cart_view, name='cart_view'),
    path('cart/page/', views.cart_page, name='cart_page'),

    # ===== CART API - ALL ALIASES =====
    path('cart-count/', views.cart_count, name='cart_count'),
    path('api/get-cart/', views.get_cart_api, name='get_cart_api_alias'),
    path('add-to-cart/', views.add_to_cart, name='add_to_cart_alias'),
    path('api/cart/add/', views.add_to_cart, name='add_to_cart'),
    path('api/cart/', views.get_cart_api, name='get_cart_api'),
    path('api/cart/get/', views.get_cart_api, name='get_cart'),
    path('api/cart/count/', views.cart_count, name='cart_count_api'),
    path('api/cart/update/', views.update_cart_qty, name='update_cart_qty'),
    path('api/cart/update-qty/', views.update_cart_qty, name='update_cart_qty_alias'),
    path('api/cart/remove/', views.remove_from_cart, name='remove_from_cart'),
    path('api/cart/clear/', views.clear_cart_api, name='clear_cart_api'),
    path('api/cart/save-meta/', views.save_checkout_meta, name='save_checkout_meta'),
    path('update-cart-qty/', views.update_cart_qty, name='update_cart_qty_simple'),
    path('remove-from-cart/', views.remove_from_cart, name='remove_from_cart_simple'),
    path('clear-cart/', views.clear_cart_api, name='clear_cart_simple'),

    # Coupon / Checkout / Orders
    path('api/coupon/validate/', views.validate_coupon, name='validate_coupon'),
    path('checkout/', views.checkout, name='checkout'),
    path('track-order/', views.track_order_view, name='track_order'),
    path('order/success/<str:order_number>/', views.order_success_view, name='order_success'),
    path('order-success/<str:order_number>/', views.order_success_view, name='order_success_alias'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('my-orders/', views.my_orders_view, name='my_orders'),
    path('my-orders/<str:order_number>/', views.order_detail_view, name='order_detail'),
    # FIX: Old templates use /store/order/<number>/ - add alias so it also works
    path('order/<str:order_number>/', views.order_detail_view, name='order_detail_alias'),
    path('payment/', views.payment_view, name='payment'),
    path('returns/', views.returns_view, name='returns'),

    # Paystack
    path('paystack/pay/<str:order_number>/', views.paystack_init, name='paystack_init'),
    path('paystack/verify/<str:order_number>/', views.paystack_verify, name='paystack_verify'),
    path('beauty/', views.beauty_page, name='beauty'),

    # Seller Payment - Option 1
    path('sell-with-us/pay/', views.seller_pay, name='seller_pay'),
    path('sell-with-us/pay/<str:plan>/', views.seller_pay_init, name='seller_pay_init'),
    path('sell-with-us/pay/verify/<str:reference>/', views.seller_pay_verify, name='seller_pay_verify'),
    path('dashboard/notifications/read/', views.mark_notifications_read, name='mark_notifications_read'),
    path('return-policy/', views.return_policy_view, name='return_policy'),
    path("wishlist/", views.wishlist_view, name="wishlist"),
    path("wishlist/toggle/", views.toggle_wishlist, name="toggle_wishlist"),
    path("wishlist/remove/", views.remove_from_wishlist, name="remove_from_wishlist"),

    path('privacy-policy/', views.privacy_policy_view, name='privacy_policy'),
    path("terms/", views.terms_view, name="terms"),
]