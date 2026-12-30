import json
from urllib.parse import urlparse
import re
import requests
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils import timezone
from datetime import timedelta
from .bot import get_bot_response, parse_cart_items, cart_text, is_new_order
from store.models import Order, Notification, Product, OrderItem
from store.notifications import notify_order_status
from .models import AgentProfile, LiveChatSession, LiveChatMessage

# ===== YOUR EXISTING CART PAGE - NO NEW PAGE =====
CART_URL = "/store/cart/"

def _get_cart(request):
    return request.session.get('chatbot_cart') or []

def _save_cart(request, cart):
    request.session['chatbot_cart'] = cart
    request.session.modified = True

def _cart_total(cart):
    return sum(float(it.get('price') or 0) * int(it.get('qty') or 1) for it in cart)

def _clear_db_cart(request):
    try:
        from store.models import Cart
        if request.session.session_key:
            _db = Cart.objects.filter(session_key=request.session.session_key).first()
            if _db:
                _db.items.all().delete()
    except Exception as e:
        print(f"Clear DB cart error: {e}")

def _sync_to_web_cart(request, cart):
    # FIX: Delete ALL retail items first, then recreate ONLY chatbot cart.
    # Old version used get_or_create(size='') which never matched Shop variants
    # like Capsule/Original or Tea Bag/moringa, so old Moringa stayed forever.
    try:
        from store.models import Cart, CartItem, Product as StoreProduct
        if not request.session.session_key:
            request.session.create()
        db_cart, _ = Cart.objects.get_or_create(session_key=request.session.session_key)
        db_cart.items.filter(wholesale_product__isnull=True).delete()
        for _it in cart:
            _p = StoreProduct.objects.filter(name__iexact=_it['name']).first()
            if not _p:
                _p = StoreProduct.objects.filter(name__icontains=_it['name']).first()
            if not _p:
                continue
            CartItem.objects.create(
                cart=db_cart, product=_p, wholesale_product=None,
                size='', color='', weight='',
                quantity=int(_it['qty'])
            )
    except Exception as e:
        print(f"Cart sync error: {e}")

def _cart_link(request):
    try:
        return request.build_absolute_uri(CART_URL)
    except:
        return CART_URL

def create_paystack_link(email, amount_naira, product_name, callback_url=None, customer_name="", phone="", address=""):
    secret = getattr(settings, 'PAYSTACK_SECRET_KEY', '')
    if not secret:
        return None
    url = "https://api.paystack.co/transaction/initialize"
    headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"}
    try:
        amount_kobo = int(float(amount_naira) * 100)
    except:
        amount_kobo = 0
    data = {"email": email, "amount": amount_kobo, "metadata": {"product": product_name, "customer_name": customer_name, "phone": phone, "address": address}}
    if callback_url:
        data["callback_url"] = callback_url
    try:
        res = requests.post(url, headers=headers, json=data, timeout=15)
        result = res.json()
        if result.get('status') and result.get('data'):
            return result['data']['authorization_url']
        return None
    except Exception as e:
        print("Paystack error:", e)
        return None

@csrf_exempt
def chat_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST only'})
    try:
        data = json.loads(request.body)
    except:
        data = {}
    message = (data.get('message') or '').strip()
    session_id = data.get('session_id')
    client_id = data.get('client_id') or f"anon-{request.session.session_key}"
    low = message.lower()
    if request.user.is_authenticated:
        cust_name = getattr(request.user, 'full_name', '') or request.user.email
        cust_phone = getattr(request.user, 'phone', '') or ''
        cust_email = request.user.email
    else:
        cust_name = data.get('name', 'Customer')
        cust_phone = data.get('phone', '')
        cust_email = data.get('email', '')
    if request.user.is_authenticated and session_id:
        upd = {'customer_name': cust_name, 'email': cust_email}
        if cust_phone:
            upd['phone'] = cust_phone
        LiveChatSession.objects.filter(id=session_id).update(**upd)
    page_path = data.get('page') or urlparse(request.META.get('HTTP_REFERER', '')).path
    if session_id and page_path:
        LiveChatSession.objects.filter(id=session_id).update(current_page=page_path)
    if not message:
        return JsonResponse({'reply': 'Please type a message.', 'session_id': session_id})

    wants_agent = any(p in low for p in ['talk to agent', 'talk to a agent', 'talk to human', 'talk to a human', 'human agent', 'real person', 'live agent', 'connect me to agent', 'i want agent', 'speak to agent', 'speak with agent'])
    wants_ai = any(p in low for p in ['back to ai', 'back to bot', 'back to ai assistant'])

    session = None
    if session_id:
        try:
            session = LiveChatSession.objects.get(id=session_id)
            existing_client = getattr(session, 'client_id', None)
            if existing_client and existing_client != client_id:
                session = None
                session_id = None
        except LiveChatSession.DoesNotExist:
            session = None
            session_id = None

    if wants_ai and session:
        session.status = 'ai'
        try: session.save()
        except: pass
        LiveChatMessage.objects.create(session=session, sender='customer', message=message)
        LiveChatMessage.objects.create(session=session, sender='system', message='Customer is back to AI Assistant')

    if wants_agent:
        if session and getattr(session, 'status', '') in ['waiting', 'active']:
            recent = LiveChatMessage.objects.filter(session=session, sender='customer', message=message, created_at__gte=timezone.now()-timedelta(seconds=5)).exists()
            if not recent:
                LiveChatMessage.objects.create(session=session, sender='customer', message=message)
            session.is_new_request = True
            try: session.save()
            except: pass
            return JsonResponse({'reply': 'You are already connected to a live agent. Please wait, a real person will reply soon.', 'session_id': session.id, 'is_live': True, 'live_chat': True})
        if session:
            session.status = 'waiting'
            session.is_new_request = True
            if cust_name and cust_name != 'Customer':
                session.customer_name = cust_name
            if cust_phone:
                session.phone = cust_phone
            if cust_email:
                session.email = cust_email
        else:
            session = LiveChatSession.objects.create(customer_name=cust_name, phone=cust_phone, email=cust_email, current_page=page_path, status='waiting', is_new_request=True)
        try:
            session.client_id = client_id
            session.save()
        except: pass
        LiveChatMessage.objects.create(session=session, sender='customer', message=message)
        LiveChatMessage.objects.create(session=session, sender='system', message='Customer requested live agent - Connecting you to a live agent...')
        return JsonResponse({'reply': 'Connecting you to a live agent. Please wait, a real person will reply soon.', 'session_id': session.id, 'is_live': True, 'live_chat': True})

    if session and getattr(session, 'status', '') == 'closed':
        session.status = 'ai'
        try: session.save()
        except: pass

    if not session:
        try:
            session = LiveChatSession.objects.create(customer_name=cust_name, phone=cust_phone, email=cust_email, current_page=page_path, status='ai', is_new_request=False)
            try:
                session.client_id = client_id
                session.save()
            except: pass
        except Exception:
            session = None

    if session:
        try:
            if not wants_ai:
                LiveChatMessage.objects.create(session=session, sender='customer', message=message)
        except: pass

    if low in ['show my cart', 'show cart', 'my cart', 'cart', 'what is in my cart', 'view cart']:
        cart = _get_cart(request)
        if not cart:
            reply = "Your cart is empty. What do you want to order? Example: Collagen 10, Vitamin C 2"
        else:
            _sync_to_web_cart(request, cart)
            _link = _cart_link(request)
            reply = f"Your cart:\n{cart_text(cart)}\n\nClick here to view your Cart & Checkout -> {_link}"
        LiveChatMessage.objects.create(session=session, sender='ai', message=reply)
        return JsonResponse({'reply': reply, 'session_id': session.id, 'is_live': False, 'live_chat': False, 'cart_url': _cart_link(request) if _get_cart(request) else None})

    if low in ['clear cart', 'clear my cart', 'empty cart', 'cancel order', 'cancel', 'i dont want again', 'leave it']:
        _save_cart(request, [])
        _clear_db_cart(request)
        try:
            request.session['cart'] = {}
        except: pass
        request.session['chatbot_last_product'] = None
        request.session['chatbot_last_action'] = None
        request.session.modified = True
        reply = "No problem, I have cleared your cart. What would you like to order instead?"
        LiveChatMessage.objects.create(session=session, sender='ai', message=reply)
        return JsonResponse({'reply': reply, 'session_id': session.id, 'is_live': False, 'live_chat': False})

    if request.session.get('chatbot_last_action') in ['asked_name', 'asked_phone', 'asked_address', 'asked_email', 'asked_email_done']:
        request.session['chatbot_last_action'] = None
        request.session.modified = True

    try:
        _prods_all = [{'name': p.name, 'price': float(p.price or 0), 'description': p.description or ''} for p in Product.objects.all()[:200]]
    except:
        _prods_all = []
    _found_items = parse_cart_items(message, _prods_all)
    has_qty_word = bool(re.search(r'\d+', message)) or low.startswith('add ')
    if _found_items and (has_qty_word or 'order' in low or 'buy' in low or low.startswith('add ') or 'only' in low or 'just' in low):
        # FIX: REPLACE mode - every new product message is a NEW order, unless user says "add"
        # "collagen 2" = ONLY collagen 2. Old Moringa cleared.
        # "collagen only" = ONLY collagen 2. Old Moringa cleared.
        # "add moringa 5" = Keep old cart + add Moringa 5.
        is_add = low.startswith('add ') or low.startswith('add more') or 'also add' in low
        is_only = ('only' in low or 'alone' in low)
        if is_add:
            cart = _get_cart(request)
        else:
            cart = []
            _save_cart(request, [])
            _clear_db_cart(request)
        for nf in _found_items:
            exists = False
            for it in cart:
                if it['name'] == nf['name']:
                    it['qty'] = it['qty'] + nf['qty'] if is_add else nf['qty']
                    exists = True
            if not exists:
                cart.append(nf)
        _save_cart(request, cart)
        _sync_to_web_cart(request, cart)
        request.session['chatbot_last_product'] = cart[-1]
        request.session['chatbot_last_action'] = 'asked_order'
        request.session.modified = True
        _link = _cart_link(request)
        if is_only:
            reply = f"Okay, ONLY this. I cleared your old cart.\nYour cart:\n{cart_text(cart)}\n\nClick here to view your Cart & Checkout -> {_link}"
        elif is_add:
            reply = f"Added! Your cart:\n{cart_text(cart)}\n\nWant to add more? Example: Moringa 5.\n\nClick here to view your Cart & Checkout -> {_link}"
        else:
            reply = f"Your cart:\n{cart_text(cart)}\n\nClick here to view your Cart & Checkout -> {_link}"
        LiveChatMessage.objects.create(session=session, sender='ai', message=reply)
        return JsonResponse({'reply': reply, 'session_id': session.id, 'is_live': False, 'live_chat': False, 'cart_url': _link})

    if low in ['checkout', 'check out', 'proceed to pay', 'i want to checkout', 'pay now', 'pay', 'i want to pay', 'proceed to checkout']:
        cart = _get_cart(request)
        if not cart:
            reply = "Your cart is empty. What do you want to order? Example: Collagen 10, Vitamin C 2"
            LiveChatMessage.objects.create(session=session, sender='ai', message=reply)
            return JsonResponse({'reply': reply, 'session_id': session.id, 'is_live': False, 'live_chat': False})
        _sync_to_web_cart(request, cart)
        _link = _cart_link(request)
        reply = f"Perfect! Your cart:\n{cart_text(cart)}\n\nClick here to view your Cart & Checkout -> {_link}\n\nOn that page you can write your delivery address, choose your delivery state, and pay. If you are not logged in, it will ask you to login first."
        LiveChatMessage.objects.create(session=session, sender='ai', message=reply)
        return JsonResponse({'reply': reply, 'session_id': session.id, 'is_live': False, 'live_chat': False, 'cart_url': _link})

    try:
        _products = _prods_all
        _last_product = request.session.get('chatbot_last_product')
        _last_action = request.session.get('chatbot_last_action')
        result = get_bot_response(message, _products, _last_product, _last_action)
        if isinstance(result, tuple) and len(result) == 3:
            reply, new_last_product, new_action = result
        elif isinstance(result, tuple):
            reply = result[0]
            new_last_product = _last_product
            new_action = _last_action
        else:
            reply = str(result)
            new_last_product = _last_product
            new_action = _last_action
        reply = str(reply or '').strip()
        if not reply:
            reply = "Hello! How can I help you? We have Vitamin C, Collagen, Omega 3. What do you need?"
        try:
            request.session['chatbot_last_product'] = new_last_product
            request.session['chatbot_last_action'] = new_action
            request.session.modified = True
        except:
            pass
    except Exception as e:
        print(f"Bot error: {e}")
        import traceback
        traceback.print_exc()
        if 'collagen' in low:
            reply = "Yes! We have Collagen Peptides for skin, hair & joints. How many do you want? Example: Collagen 10"
        elif 'vitamin' in low:
            reply = "Yes! We have Vitamin C, Vitamin D, and Multivitamins. Which one and how many? Example: Vitamin C 2"
        elif 'deliver' in low:
            reply = "Same day delivery in Kano City. 2-3 days outside Kano. Do you want Pay on Delivery or Paystack?"
        elif 'pay' in low:
            _link = _cart_link(request)
            reply = f"We accept Pay on Delivery and Paystack (Card / Transfer). To pay, go to your Cart Page -> {_link}"
        elif low in ['hi', 'hello', 'hey', 'salam'] or 'hello' in low:
            reply = "Hello! Welcome to NaturesCure. I am your AI Assistant. How can I help you today?"
        else:
            reply = "I can assist you with product prices, recommendations, and sending you to your Cart Page to checkout. For example, ask: 'Collagen 10, Vitamin C 2' or 'How much is Moringa Tea?' What are you looking for?"

    if session:
        try:
            LiveChatMessage.objects.create(session=session, sender='ai', message=reply)
        except:
            try:
                LiveChatMessage.objects.create(session=session, sender='bot', message=reply)
            except:
                pass
        return JsonResponse({'reply': reply, 'session_id': session.id, 'is_live': False, 'live_chat': False})
    return JsonResponse({'reply': reply, 'session_id': session_id, 'is_live': False})

@csrf_exempt
def create_payment(request):
    if request.method == 'POST':
        data = json.loads(request.body)
        email = data.get('email', 'customer@naturescure.com')
        amount = data.get('amount', 0)
        product = data.get('product', 'NaturesCure Product')
        callback_url = request.build_absolute_uri("/chatbot/payment-success/")
        link = create_paystack_link(email, amount, product, callback_url)
        if link:
            return JsonResponse({'payment_url': link})
        return JsonResponse({'error': 'Could not create payment link - check PAYSTACK_SECRET_KEY'}, status=400)
    return JsonResponse({'error': 'POST only'}, status=405)

@csrf_exempt
def page_ping(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
        except:
            data = {}
        sid = data.get('session_id')
        page = (data.get('page') or '')[:500]
        if sid and page:
            upd = {'current_page': page}
            if request.user.is_authenticated:
                upd['customer_name'] = getattr(request.user, 'full_name', '') or request.user.email
                upd['email'] = request.user.email
                if getattr(request.user, 'phone', ''):
                    upd['phone'] = request.user.phone
            LiveChatSession.objects.filter(id=sid).update(**upd)
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': False})

def live_chat_poll(request, session_id):
    messages = LiveChatMessage.objects.filter(session_id=session_id).order_by('id')
    data = [{'id': m.id, 'sender': m.sender, 'message': m.message, 'time': m.created_at.strftime('%H:%M')} for m in messages]
    return JsonResponse({'messages': data})

@csrf_exempt
def live_chat_send_agent(request, session_id):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
        except:
            data = {}
        msg_text = (data.get('message', '') or '').strip()
        if not msg_text:
            return JsonResponse({'ok': False})
        recent = LiveChatMessage.objects.filter(session_id=session_id, sender='customer', message=msg_text, created_at__gte=timezone.now()-timedelta(seconds=5)).exists()
        if recent:
            return JsonResponse({'ok': True, 'duplicate': True})
        session = LiveChatSession.objects.get(id=session_id)
        LiveChatMessage.objects.create(session=session, sender='customer', message=msg_text)
        session.is_new_request = True
        session.save()
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': False})

def payment_success(request):
    reference = request.GET.get('reference', '') or request.GET.get('trxref', '')
    if not reference:
        return render(request, 'chatbot/payment_success.html', {'success': False, 'message': 'No payment reference found.'})
    secret = getattr(settings, 'PAYSTACK_SECRET_KEY', '')
    url = f"https://api.paystack.co/transaction/verify/{reference}"
    headers = {"Authorization": f"Bearer {secret}"}
    try:
        res = requests.get(url, headers=headers, timeout=15)
        result = res.json()
        if result.get('status') and result['data']['status'] == 'success':
            amount = result['data']['amount'] / 100
            email = result['data']['customer']['email']
            meta = result['data'].get('metadata', {}) or {}
            product = meta.get('product') or 'NaturesCure Product'
            customer_name = meta.get('customer_name') or email.split('@')[0].replace('.', ' ').replace('_', ' ').title()
            phone = meta.get('phone') or "No phone number provided"
            address = meta.get('address') or "No delivery address provided"
            state = "Lagos"
            if ',' in address:
                state = address.split(',')[-1].strip().title() or "Lagos"
            order = Order.objects.filter(payment_reference=reference).first()
            if not order:
                order = Order.objects.create(customer_name=customer_name, phone=phone, email=email, address=address, state=state, note=f"Chatbot Order | Product: {product} | Paystack Ref: {reference}", subtotal=amount, shipping_fee=0, extra_discount=0, coupon_code="", coupon_discount=0, total=amount, payment_method="paystack", payment_status="paid", status="confirmed", payment_reference=reference)
            try:
                if not OrderItem.objects.filter(order=order).exists():
                    _cart = request.session.get('chatbot_cart') or []
                    _items = []
                    if _cart:
                        for _it in _cart:
                            _items.append((_it.get('name'), int(_it.get('qty') or 1), float(_it.get('price') or 0)))
                    else:
                        for _part in (product or '').split(','):
                            _part = _part.strip()
                            if not _part: continue
                            _m = re.match(r'^(.*)\s+x(\d+)\s*$', _part)
                            if _m:
                                _pname, _qty = _m.group(1).strip(), int(_m.group(2))
                            else:
                                _pname, _qty = _part, 1
                            _tmp = Product.objects.filter(name__iexact=_pname).first() or Product.objects.filter(name__icontains=_pname).first()
                            _price = float(_tmp.price) if _tmp else (amount / max(1, _qty))
                            _items.append((_pname, _qty, _price))
                    for _pname, _qty, _price in _items:
                        _pobj = Product.objects.filter(name__iexact=_pname).first() or Product.objects.filter(name__icontains=_pname).first()
                        if _pobj:
                            OrderItem.objects.create(order=order, product_name=_pobj.name, product_id=_pobj.pk, image=_pobj.image.url if _pobj.image else "", variant="Default", price=_price, quantity=_qty, subtotal=_price * _qty)
                            if _pobj.stock >= _qty:
                                _pobj.stock -= _qty
                                _pobj.save(update_fields=["stock"])
                        else:
                            OrderItem.objects.create(order=order, product_name=_pname, product_id=0, image="", variant="Default", price=_price, quantity=_qty, subtotal=_price * _qty)
            except Exception as e:
                print(f"OrderItem create error: {e}")
            try:
                notify_order_status(order, old_status='pending')
            except Exception as e:
                print(f"notify_order_status error: {e}")
            try:
                title = "Payment Confirmed"
                if not Notification.objects.filter(order_number=order.order_number, title=title).exists():
                    from django.contrib.auth import get_user_model
                    User = get_user_model()
                    user = User.objects.filter(email__iexact=email).first() if email else None
                    Notification.objects.create(user=user, email=email, phone=phone, title=title, message=f"We have confirmed your payment for order {order.order_number}. Thank you for shopping with NaturesCure.", order_number=order.order_number)
            except Exception as e:
                print(f"Notification fallback error: {e}")
            for k in ['chatbot_name', 'chatbot_phone', 'chatbot_address', 'chatbot_product', 'chatbot_email', 'chatbot_step', 'chatbot_amount', 'last_product', 'last_action', 'live_chat_session_id', 'chatbot_last_product', 'chatbot_last_action', 'chatbot_cart']:
                request.session.pop(k, None)
            request.session.modified = True
            return render(request, 'chatbot/payment_success.html', {'success': True, 'amount': amount, 'email': email, 'product': product, 'reference': reference, 'order_number': order.order_number, 'customer_name': customer_name, 'phone': phone, 'address': address})
        else:
            return render(request, 'chatbot/payment_success.html', {'success': False, 'message': 'Payment was not successful. Please try again.'})
    except Exception as e:
        print("Verify error:", e)
        return render(request, 'chatbot/payment_success.html', {'success': False, 'message': 'Could not verify payment.'})

def is_agent(user):
    return user.is_staff

@login_required
@user_passes_test(is_agent)
def agent_dashboard(request):
    sessions = LiveChatSession.objects.filter(status__in=['waiting', 'active']).order_by('-updated_at')
    profile, _ = AgentProfile.objects.get_or_create(user=request.user)
    return render(request, 'chatbot/agent_dashboard.html', {'sessions': sessions, 'profile': profile})

@login_required
@user_passes_test(is_agent)
def agent_chat_room(request, session_id):
    session = get_object_or_404(LiveChatSession, id=session_id)
    messages = LiveChatMessage.objects.filter(session=session).order_by('created_at')
    profile, _ = AgentProfile.objects.get_or_create(user=request.user)
    session.is_new_request = False
    session.save()
    return render(request, 'chatbot/agent_chat.html', {'session': session, 'messages': messages, 'profile': profile})

@login_required
@user_passes_test(is_agent)
def agent_send(request, session_id):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
        except:
            data = {}
        msg_text = (data.get('message', '') or '').strip()
        if not msg_text:
            return JsonResponse({'ok': False})
        session = get_object_or_404(LiveChatSession, id=session_id)
        profile, _ = AgentProfile.objects.get_or_create(user=request.user)
        recent = LiveChatMessage.objects.filter(session=session, sender='agent', message=msg_text, created_at__gte=timezone.now()-timedelta(seconds=5)).exists()
        if recent:
            return JsonResponse({'ok': True, 'duplicate': True})
        has_agent_msg = LiveChatMessage.objects.filter(session=session, sender='agent').exists()
        intro = (profile.intro_message or '').strip()
        if not has_agent_msg and intro and intro != msg_text:
            LiveChatMessage.objects.create(session=session, sender='agent', message=intro)
        LiveChatMessage.objects.create(session=session, sender='agent', message=msg_text)
        session.status = 'active'
        session.save()
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': False})

@login_required
@user_passes_test(is_agent)
def agent_end_chat(request, session_id):
    session = get_object_or_404(LiveChatSession, id=session_id)
    session.status = 'ai'
    session.save()
    LiveChatMessage.objects.create(session=session, sender='system', message="Agent has ended the chat. You are back to AI Assistant. How can I help you?")
    return JsonResponse({'ok': True})

@login_required
@user_passes_test(is_agent)
def agent_check_new(request):
    count = LiveChatSession.objects.filter(status='waiting', is_new_request=True).count()
    latest = LiveChatSession.objects.filter(status__in=['waiting', 'active']).order_by('-updated_at').first()
    return JsonResponse({'new_count': count, 'latest_id': latest.id if latest else None, 'latest_msg': latest.messages.last().message if latest and latest.messages.exists() else ''})

@login_required
@user_passes_test(is_agent)
def agent_profile_edit(request):
    profile, _ = AgentProfile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        profile.display_name = request.POST.get('display_name')
        profile.intro_message = request.POST.get('intro_message')
        if request.FILES.get('avatar'):
            profile.avatar = request.FILES['avatar']
        profile.save()
        return redirect('agent_dashboard')
    return render(request, 'chatbot/agent_profile.html', {'profile': profile})

@login_required
@user_passes_test(is_agent)
def live_visitors_view(request):
    from .models import LiveVisitor
    LiveVisitor.objects.filter(last_seen__lt=timezone.now() - timedelta(minutes=2)).delete()
    visitors = LiveVisitor.objects.all().order_by('-last_seen')
    total = visitors.count()
    customers = visitors.filter(is_staff=False).count()
    return render(request, 'admin/chatbot/live_visitors.html', {'visitors': visitors, 'total': total, 'customers': customers})

@login_required
@user_passes_test(is_agent)
def live_visitors_api(request):
    from .models import LiveVisitor
    LiveVisitor.objects.filter(last_seen__lt=timezone.now() - timedelta(minutes=2)).delete()
    visitors = LiveVisitor.objects.all().order_by('-last_seen')
    data = [{'page': v.page, 'ip': v.ip or 'Unknown', 'is_staff': v.is_staff, 'last_seen': v.last_seen.strftime('%H:%M:%S'), 'device': 'Mobile' if 'Mobile' in (v.user_agent or '') else 'Desktop'} for v in visitors]
    return JsonResponse({'total': visitors.count(), 'customers': visitors.filter(is_staff=False).count(), 'visitors': data})

def analytics_view(self, request):
    return render(request, 'admin/chatbot/analytics.html', {'opts': self.model._meta, 'title': 'Analytics - NaturesCure'})

def analytics_api(self, request):
    from store.models import Product, Order, OrderItem
    from django.contrib.auth import get_user_model
    from django.db.models import Count, Sum
    User = get_user_model()
    total_products = Product.objects.count()
    total_orders = Order.objects.count()
    total_customers = User.objects.filter(is_staff=False).count()
    guest_customers = Order.objects.values('email').distinct().count()
    total_revenue = Order.objects.filter(payment_status='paid').aggregate(Sum('total'))['total__sum'] or 0
    top_products = OrderItem.objects.values('product_name').annotate(total_qty=Sum('quantity'), total_orders=Count('order', distinct=True)).order_by('-total_qty')[:5]
    most_ordered = top_products[0]['product_name'] if top_products else 'No orders yet'
    most_ordered_qty = top_products[0]['total_qty'] if top_products else 0
    status_data = list(Order.objects.values('status').annotate(count=Count('id')).order_by('-count'))
    last_7 = []
    for i in range(6, -1, -1):
        day = timezone.now().date() - timedelta(days=i)
        c = Order.objects.filter(created_at__date=day).count()
        last_7.append({'day': day.strftime('%a %d'), 'count': c})
    bar_labels = [p['product_name'][:20] for p in top_products]
    bar_data = [int(p['total_qty']) for p in top_products]
    return JsonResponse({'total_products': total_products, 'total_orders': total_orders, 'total_customers': total_customers, 'guest_customers': guest_customers, 'total_revenue': float(total_revenue), 'most_ordered': most_ordered, 'most_ordered_qty': int(most_ordered_qty), 'top_products': list(top_products), 'status_data': status_data, 'last_7': last_7, 'bar_labels': bar_labels, 'bar_data': bar_data, 'pie_labels': [s['status'] for s in status_data], 'pie_data': [s['count'] for s in status_data], 'line_labels': [d['day'] for d in last_7], 'line_data': [d['count'] for d in last_7]})

@csrf_exempt
def customer_back_to_ai(request, session_id):
    try:
        session = LiveChatSession.objects.get(id=session_id)
        session.status = 'ai'
        session.save()
        LiveChatMessage.objects.create(session=session, sender='system', message='Customer is back to AI Assistant')
        return JsonResponse({'ok': True})
    except:
        return JsonResponse({'ok': False})