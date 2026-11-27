import json
import re
import requests
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from .bot import get_bot_response
from store.models import Order, Notification, Product, OrderItem
from store.notifications import notify_order_status
from .models import AgentProfile, LiveChatSession, LiveChatMessage

def _save_chatbot_info(request, key, value):
    request.session[f'chatbot_{key}'] = (value or '').strip()
    request.session.modified = True

def _get_chatbot_info(request, key):
    return (request.session.get(f'chatbot_{key}', '') or '').strip()

def create_paystack_link(email, amount_naira, product_name, callback_url=None, customer_name="", phone="", address=""):
    """Create real Paystack link"""
    secret = getattr(settings, 'PAYSTACK_SECRET_KEY', '')
    if not secret:
        print("PAYSTACK_SECRET_KEY missing in settings.py")
        return None

    url = "https://api.paystack.co/transaction/initialize"
    headers = {
        "Authorization": f"Bearer {secret}",
        "Content-Type": "application/json"
    }
    try:
        amount_kobo = int(float(amount_naira) * 100)
    except:
        amount_kobo = 0

    data = {
        "email": email,
        "amount": amount_kobo,
        "metadata": {
            "product": product_name,
            "customer_name": customer_name,
            "phone": phone,
            "address": address,
        }
    }

    if callback_url:
        data["callback_url"] = callback_url

    try:
        res = requests.post(url, headers=headers, json=data, timeout=15)
        result = res.json()
        print("Paystack response:", result)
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

    if not message:
        return JsonResponse({'reply': 'Please type a message.', 'session_id': session_id})

    # ===== ONLY explicit request goes to agent =====
    wants_agent = any(p in low for p in [
        'talk to agent', 'talk to a agent', 'talk to human', 'talk to a human',
        'human agent', 'real person', 'live agent', 'connect me to agent',
        'i want agent', 'speak to agent', 'speak with agent',
    ])

    # ===== PRIVACY - Check session belongs to THIS client =====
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

    # ===== If customer types "Talk to agent" - create Live Chat =====
    if wants_agent:
        if session and getattr(session, 'status', '') in ['waiting', 'active']:
            LiveChatMessage.objects.create(session=session, sender='customer', message=message)
            session.is_new_request = True
            try:
                session.save()
            except:
                pass
            return JsonResponse({
                'reply': 'You are already connected to a live agent. Please wait, a real person will reply soon...',
                'session_id': session.id,
                'is_live': True,
                'live_chat': True,
            })
        session = LiveChatSession.objects.create(
            customer_name=data.get('name', 'Customer'),
            phone=data.get('phone', ''),
            status='waiting',
            is_new_request=True
        )
        try:
            session.client_id = client_id
            session.save()
        except:
            pass
        LiveChatMessage.objects.create(session=session, sender='customer', message=message)
        LiveChatMessage.objects.create(session=session, sender='system', message='Customer requested live agent - Connecting you to a live agent...')
        return JsonResponse({
            'reply': 'Connecting you to a live agent. 🧑‍💼 Please wait, a real person will reply soon...',
            'session_id': session.id,
            'is_live': True,
            'live_chat': True,
        })

    # ===== If session is already LIVE (waiting/active), send via live flow, NOT AI =====
    # Customer widget should send live messages to /live-chat/send-agent/, but if it sends here, forward it
    if session and getattr(session, 'status', '') in ['waiting', 'active']:
        LiveChatMessage.objects.create(session=session, sender='customer', message=message)
        session.is_new_request = True
        try:
            session.save()
        except:
            pass
        return JsonResponse({
            'reply': 'Message sent to agent. Please wait...',
            'session_id': session.id,
            'is_live': True,
            'live_chat': True,
        })

    # ===== Create AI session if none =====
    if not session:
        try:
            session = LiveChatSession.objects.create(
                customer_name=data.get('name', 'Customer'),
                phone=data.get('phone', ''),
                status='ai',
                is_new_request=False
            )
            try:
                session.client_id = client_id
                session.save()
            except:
                pass
        except Exception:
            session = None

    # Save customer message
    if session:
        try:
            LiveChatMessage.objects.create(session=session, sender='customer', message=message)
        except:
            pass

    # ===== REAL AI REPLY - CORRECT CALL TO bot.py =====
    try:
        # 1. Load products for bot.py
        _products = []
        try:
            for p in Product.objects.all()[:200]:
                _products.append({
                    'name': getattr(p, 'name', ''),
                    'price': float(getattr(p, 'price', 0) or 0),
                    'description': getattr(p, 'description', '') or '',
                })
        except Exception as e:
            print(f"Product load error: {e}")

        # 2. Load memory from session
        _last_product = request.session.get('chatbot_last_product')
        _last_action = request.session.get('chatbot_last_action')

        # 3. Call bot.py CORRECTLY: (message, products, last_product, last_action)
        result = get_bot_response(message, _products, _last_product, _last_action)

        # bot.py returns 3 values: (reply, last_product, last_action)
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

        # 4. Save memory for next message
        try:
            request.session['chatbot_last_product'] = new_last_product
            request.session['chatbot_last_action'] = new_action
            request.session.modified = True
        except:
            pass

        # 5. PAYSTACK - If bot returned PAYSTACK_EMAIL marker, create REAL link
        if reply.startswith('PAYSTACK_EMAIL:'):
            try:
                # Format: PAYSTACK_EMAIL:email|PRODUCT:name|AMOUNT:price
                body = reply.replace('PAYSTACK_EMAIL:', '').strip()
                parts = body.split('|')
                _email = parts[0].strip()
                _prod_name = parts[1].replace('PRODUCT:', '').strip() if len(parts) > 1 else 'NaturesCure Product'
                _amt_str = parts[2].replace('AMOUNT:', '').strip() if len(parts) > 2 else '0'
                _amt = float(_amt_str)

                # Save for payment_success
                _save_chatbot_info(request, 'product', _prod_name)
                _save_chatbot_info(request, 'email', _email)
                try:
                    request.session['chatbot_amount'] = _amt
                    request.session.modified = True
                except:
                    pass

                callback_url = request.build_absolute_uri("/chatbot/payment-success/")
                link = create_paystack_link(
                    _email, _amt, _prod_name, callback_url,
                    customer_name=_get_chatbot_info(request, 'name'),
                    phone=_get_chatbot_info(request, 'phone'),
                    address=_get_chatbot_info(request, 'address')
                )
                if link:
                    reply = f"Here is your secure Paystack payment link for {_prod_name} (N{_amt:,.0f}):\n{link}\n\nClick it to pay now. 💳 After payment, your order will be confirmed automatically."
                    new_action = 'asked_email_done'
                    try:
                        request.session['chatbot_last_action'] = new_action
                        request.session.modified = True
                    except:
                        pass
                else:
                    reply = "Sorry, I could not create the payment link. Please check your email and try again, or type 'Talk to agent' and our agent will help you pay."
            except Exception as e:
                print(f"Paystack parse error: {e}")
                reply = "Sorry, something went wrong creating the payment link. Please type your email again."

    except Exception as e:
        print(f"Bot error: {e}")
        import traceback
        traceback.print_exc()
        # Fallback - never return placeholder, never say "I understand you need help with..."
        if 'collagen' in low:
            reply = "Yes! ✅ We have Collagen Peptides for skin, hair & joints. Would you like to order? Reply 'yes'."
        elif 'vitamin' in low:
            reply = "Yes! ✅ We have Vitamin C, Vitamin D, and Multivitamins. Which one do you need?"
        elif 'deliver' in low:
            reply = "🚚 Same day delivery in Kano City. 2-3 days outside Kano. Do you want Pay on Delivery or Paystack?"
        elif 'pay' in low:
            reply = "💳 We accept Pay on Delivery and Paystack (Card / Transfer). Which do you prefer?"
        elif low in ['hi', 'hello', 'hey', 'salam'] or 'hello' in low:
            reply = "Hello! 👋 Welcome to NaturesCure. I am your AI Assistant. How can I help you today?"
        else:
            reply = "I can assist you with product prices, recommendations, delivery, and payment via Paystack. For example, ask: 'How much is Moringa Tea?' or 'What is good for glowing skin?' What are you looking for?"

    # Save AI reply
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
        link = create_paystack_link(
            email, amount, product, callback_url,
            customer_name=_get_chatbot_info(request, 'name'),
            phone=_get_chatbot_info(request, 'phone'),
            address=_get_chatbot_info(request, 'address')
        )
        if link:
            return JsonResponse({'payment_url': link})
        return JsonResponse({'error': 'Could not create payment link - check PAYSTACK_SECRET_KEY'}, status=400)
    return JsonResponse({'error': 'POST only'}, status=405)

# ===== LIVE CHAT VIEWS FOR CUSTOMER AND AGENT =====
def live_chat_poll(request, session_id):
    """Customer polls for new agent messages every 3 seconds"""
    messages = LiveChatMessage.objects.filter(session_id=session_id).order_by('created_at')
    data = [{'sender': m.sender, 'message': m.message, 'time': m.created_at.strftime('%H:%M')} for m in messages]
    return JsonResponse({'messages': data})

@csrf_exempt
def live_chat_send_agent(request, session_id):
    # This is the endpoint your customer widget must call when in live chat
    if request.method == 'POST':
        data = json.loads(request.body)
        session = LiveChatSession.objects.get(id=session_id)
        LiveChatMessage.objects.create(session=session, sender='customer', message=data.get('message', ''))
        session.is_new_request = True
        session.save()
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': False})

def payment_success(request):
    reference = request.GET.get('reference', '') or request.GET.get('trxref', '')
    if not reference:
        return render(request, 'chatbot/payment_success.html', {
            'success': False,
            'message': 'No payment reference found.'
        })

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

            product = meta.get('product') or _get_chatbot_info(request, 'product') or 'NaturesCure Product'
            customer_name = meta.get('customer_name') or _get_chatbot_info(request, 'name') or email.split('@')[0].replace('.', ' ').replace('_', ' ').title()
            phone = meta.get('phone') or _get_chatbot_info(request, 'phone') or "No phone number provided"
            address = meta.get('address') or _get_chatbot_info(request, 'address') or "No delivery address provided"
            state = "Lagos"
            if ',' in address:
                state = address.split(',')[-1].strip().title() or "Lagos"

            order = Order.objects.filter(payment_reference=reference).first()
            if not order:
                order = Order.objects.create(
                    customer_name=customer_name,
                    phone=phone,
                    email=email,
                    address=address,
                    state=state,
                    note=f"Chatbot Order | Product: {product} | Paystack Ref: {reference}",
                    subtotal=amount,
                    shipping_fee=0,
                    extra_discount=0,
                    coupon_code="",
                    coupon_discount=0,
                    total=amount,
                    payment_method="paystack",
                    payment_status="paid",
                    status="confirmed",
                    payment_reference=reference,
                )
                print(f"Chatbot Order created: {order.order_number} - {reference} - Phone: {phone} - Address: {address}")
            else:
                print(f"Chatbot Order already exists: {order.order_number}")

            try:
                product_obj = Product.objects.filter(name__iexact=product).first()
                if not product_obj:
                    product_obj = Product.objects.filter(name__icontains=product).first()

                if product_obj and not OrderItem.objects.filter(order=order).exists():
                    OrderItem.objects.create(
                        order=order,
                        product_name=product_obj.name,
                        product_id=product_obj.pk,
                        image=product_obj.image.url if product_obj.image else "",
                        variant="Default",
                        price=amount,
                        quantity=1,
                        subtotal=amount,
                    )
                    print(f"OrderItem created for {product_obj.name} - Order {order.order_number}")
                    if product_obj.stock >= 1:
                        product_obj.stock -= 1
                        product_obj.save(update_fields=["stock"])
                elif not product_obj:
                    print(f"Product not found for chatbot order: {product}")
            except Exception as e:
                print(f"OrderItem create error: {e}")

            try:
                notify_order_status(order, old_status='pending')
            except Exception as e:
                print(f"notify_order_status error: {e}")

            try:
                title = "Payment Confirmed ✅"
                if not Notification.objects.filter(order_number=order.order_number, title=title).exists():
                    from django.contrib.auth import get_user_model
                    User = get_user_model()
                    user = User.objects.filter(email__iexact=email).first() if email else None
                    Notification.objects.create(
                        user=user,
                        email=email,
                        phone=phone,
                        title=title,
                        message=f"We have confirmed your payment for order {order.order_number}. Thank you for shopping with NaturesCure.",
                        order_number=order.order_number,
                    )
                    print(f"Notification created for {order.order_number}")
            except Exception as e:
                print(f"Notification fallback error: {e}")

            for k in ['chatbot_name', 'chatbot_phone', 'chatbot_address', 'chatbot_product', 'chatbot_email', 'chatbot_step', 'chatbot_amount', 'last_product', 'last_action', 'live_chat_session_id', 'chatbot_last_product', 'chatbot_last_action']:
                request.session.pop(k, None)
            request.session.modified = True

            return render(request, 'chatbot/payment_success.html', {
                'success': True,
                'amount': amount,
                'email': email,
                'product': product,
                'reference': reference,
                'order_number': order.order_number,
                'customer_name': customer_name,
                'phone': phone,
                'address': address,
            })
        else:
            return render(request, 'chatbot/payment_success.html', {
                'success': False,
                'message': 'Payment was not successful. Please try again.'
            })
    except Exception as e:
        print("Verify error:", e)
        return render(request, 'chatbot/payment_success.html', {
            'success': False,
            'message': 'Could not verify payment.'
        })

# ===== AGENT DASHBOARD - FIXED FOR YOUR MODELS =====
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
    # Mark as seen - stop alarm for this session
    session.is_new_request = False
    session.save()
    return render(request, 'chatbot/agent_chat.html', {
        'session': session,
        'messages': messages,
        'profile': profile,
    })

@login_required
@user_passes_test(is_agent)
def agent_send(request, session_id):
    if request.method == 'POST':
        data = json.loads(request.body)
        session = get_object_or_404(LiveChatSession, id=session_id)
        profile, _ = AgentProfile.objects.get_or_create(user=request.user)
        # First message = intro automatically
        if not LiveChatMessage.objects.filter(session=session, sender='agent').exists():
            LiveChatMessage.objects.create(session=session, sender='agent', message=profile.intro_message)
        LiveChatMessage.objects.create(session=session, sender='agent', message=data.get('message', ''))
        session.status = 'active'
        session.save()
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': False})

@login_required
@user_passes_test(is_agent)
def agent_end_chat(request, session_id):
    session = get_object_or_404(LiveChatSession, id=session_id)
    session.status = 'closed'
    session.save()
    LiveChatMessage.objects.create(session=session, sender='system', message="Agent has ended the chat. You are back to AI Assistant. How can I help you?")
    return JsonResponse({'ok': True})

@login_required
@user_passes_test(is_agent)
def agent_check_new(request):
    count = LiveChatSession.objects.filter(status='waiting', is_new_request=True).count()
    latest = LiveChatSession.objects.filter(status__in=['waiting', 'active']).order_by('-updated_at').first()
    return JsonResponse({
        'new_count': count,
        'latest_id': latest.id if latest else None,
        'latest_msg': latest.messages.last().message if latest and latest.messages.exists() else ''
    })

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


# ===== LIVE VISITORS FOR ADMIN =====
@login_required
@user_passes_test(is_agent)
def live_visitors_view(request):
    from django.utils import timezone
    from datetime import timedelta
    from .models import LiveVisitor
    # Clean old
    LiveVisitor.objects.filter(last_seen__lt=timezone.now() - timedelta(minutes=2)).delete()
    visitors = LiveVisitor.objects.all().order_by('-last_seen')
    # Count
    total = visitors.count()
    customers = visitors.filter(is_staff=False).count()
    # CORRECT - same file as admin
    return render(request, 'admin/chatbot/live_visitors.html',  {
        'visitors': visitors,
        'total': total,
        'customers': customers,
    })

@login_required
@user_passes_test(is_agent)
def live_visitors_api(request):
    from django.utils import timezone
    from datetime import timedelta
    from .models import LiveVisitor
    LiveVisitor.objects.filter(last_seen__lt=timezone.now() - timedelta(minutes=2)).delete()
    visitors = LiveVisitor.objects.all().order_by('-last_seen')
    data = [{
        'page': v.page,
        'ip': v.ip or 'Unknown',
        'is_staff': v.is_staff,
        'last_seen': v.last_seen.strftime('%H:%M:%S'),
        'device': 'Mobile' if 'Mobile' in (v.user_agent or '') else 'Desktop',
    } for v in visitors]
    return JsonResponse({'total': visitors.count(), 'customers': visitors.filter(is_staff=False).count(), 'visitors': data})

# ===== ANALYTICS =====
def analytics_view(self, request):
    return render(request, 'admin/chatbot/analytics.html', {
        'opts': self.model._meta,
        'title': 'Analytics - NaturesCure',
    })

def analytics_api(self, request):
    from store.models import Product, Order, OrderItem
    from django.contrib.auth import get_user_model
    from django.db.models import Count, Sum
    from django.utils import timezone
    from datetime import timedelta

    User = get_user_model()

    total_products = Product.objects.count()
    total_orders = Order.objects.count()
    total_customers = User.objects.filter(is_staff=False).count()
    # Also count unique emails in orders (guest customers)
    guest_customers = Order.objects.values('email').distinct().count()
    total_revenue = Order.objects.filter(payment_status='paid').aggregate(Sum('total'))['total__sum'] or 0

    # Most Ordered Product
    top_products = OrderItem.objects.values('product_name').annotate(
        total_qty=Sum('quantity'), total_orders=Count('order', distinct=True)
    ).order_by('-total_qty')[:5]

    most_ordered = top_products[0]['product_name'] if top_products else 'No orders yet'
    most_ordered_qty = top_products[0]['total_qty'] if top_products else 0

    # Order Status Pie
    status_data = list(Order.objects.values('status').annotate(count=Count('id')).order_by('-count'))

    # Orders Last 7 Days - Line Chart
    last_7 = []
    for i in range(6, -1, -1):
        day = timezone.now().date() - timedelta(days=i)
        c = Order.objects.filter(created_at__date=day).count()
        last_7.append({'day': day.strftime('%a %d'), 'count': c})

    # Top Products for Bar Chart
    bar_labels = [p['product_name'][:20] for p in top_products]
    bar_data = [int(p['total_qty']) for p in top_products]

    return JsonResponse({
        'total_products': total_products,
        'total_orders': total_orders,
        'total_customers': total_customers,
        'guest_customers': guest_customers,
        'total_revenue': float(total_revenue),
        'most_ordered': most_ordered,
        'most_ordered_qty': int(most_ordered_qty),
        'top_products': list(top_products),
        'status_data': status_data,
        'last_7': last_7,
        'bar_labels': bar_labels,
        'bar_data': bar_data,
        'pie_labels': [s['status'] for s in status_data],
        'pie_data': [s['count'] for s in status_data],
        'line_labels': [d['day'] for d in last_7],
        'line_data': [d['count'] for d in last_7],
    })