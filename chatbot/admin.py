from django.contrib import admin
from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.urls import path
from django.utils.html import format_html
from django.utils import timezone
from django.db.models import Case, When, Value, IntegerField
import json
from .models import AgentProfile, LiveChatSession, LiveChatMessage

try:
    from .models import LiveVisitor
    HAS_VISITOR = True
except:
    HAS_VISITOR = False
    LiveVisitor = None

QUICK_REPLIES = [
    "Hello! Thank you for contacting NaturesCure. How can I help you?",
    "What product are you interested in?",
    "Your order is confirmed. We will deliver in 2-4 working days.",
    "Can you please share your full delivery address?",
    "Thank you for your patience. Let me check for you.",
    "Here is your Paystack payment link, please pay securely.",
    "Is there anything else I can help you with?",
    "Sannu",
    "Slm",
]

@admin.register(AgentProfile)
class AgentProfileAdmin(admin.ModelAdmin):
    list_display = ['user', 'display_name']
    fields = ['user', 'display_name', 'intro_message', 'avatar']

@admin.register(LiveChatSession)
class LiveChatSessionAdmin(admin.ModelAdmin):
    list_display = ['id', 'status_colored', 'customer_display', 'page_display', 'last_message', 'waiting_for', 'updated_at', 'open_chat_btn']
    list_filter = ['status']
    search_fields = ['customer_name', 'phone', 'email']
    ordering = []

    class Media:
        js = ('chatbot/admin_live.js',)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(priority=Case(
            When(status='waiting', then=Value(0)),
            When(status='active', then=Value(1)),
            When(status='ai', then=Value(2)),
            default=Value(3), output_field=IntegerField(),
        )).order_by('priority', '-updated_at')

    def status_colored(self, obj):
        labels = {
            'waiting': ('WAITING FOR AGENT', '#c0392b'),
            'active': ('ACTIVE', '#1e8449'),
            'ai': ('AI ONLY', '#5d6d7e'),
            'closed': ('CLOSED', '#999999'),
        }
        label, color = labels.get(obj.status, (obj.status.upper(), 'black'))
        if obj.status == 'waiting' and obj.is_new_request:
            label = 'NEW - WAITING FOR AGENT'
        return format_html('<b style="background:{};color:#fff;padding:3px 8px;border-radius:10px;white-space:nowrap">{}</b>', color, label)
    status_colored.short_description = 'Status'

    def customer_display(self, obj):
        name = obj.customer_name or 'Guest'
        contact = obj.phone or obj.email or ''
        if contact:
            return format_html('<b>{}</b><br><span style="color:#666">{}</span>', name, contact)
        return format_html('<b>{}</b>', name)
    customer_display.short_description = 'Customer'

    def page_display(self, obj):
        page = (obj.current_page or '').strip()
        if not page:
            return '-'
        # the shop lives under /store/, so /store/ is Home, /store/cart/ is Cart
        if page == '/store' or page == '/store/':
            page = '/'
        elif page.startswith('/store/'):
            page = page[len('/store'):]
        names = {
            '/': 'Home',
            '/shop/': 'Shop',
            '/cart/': 'Cart',
            '/checkout/': 'Checkout',
            '/login/': 'Login',
            '/register/': 'Register',
            '/account/': 'My Account',
            '/orders/': 'My Orders',
        }
        label = names.get(page)
        if not label:
            if '/product/' in page:
                label = 'Product: ' + page.strip('/').split('/')[-1].replace('-', ' ').title()
            elif '/category/' in page:
                label = 'Category: ' + page.strip('/').split('/')[-1].replace('-', ' ').title()
            else:
                label = page
        return format_html('<b>{}</b>', label)
    page_display.short_description = 'Page'

    def last_message(self, obj):
        m = obj.messages.exclude(sender='system').order_by('-id').first()
        if not m:
            return '-'
        text = m.message[:70] + ('...' if len(m.message) > 70 else '')
        return format_html('<span style="color:#888">{}:</span> {}', m.sender, text)
    last_message.short_description = 'Last Message'

    def waiting_for(self, obj):
        if obj.status != 'waiting':
            return '-'
        mins = int((timezone.now() - obj.updated_at).total_seconds() // 60)
        if mins < 1:
            return format_html('<b style="color:#c0392b">just now</b>')
        return format_html('<b style="color:#c0392b">{} min</b>', mins)
    waiting_for.short_description = 'Waiting'

    def open_chat_btn(self, obj):
        return format_html('<a class="button" href="chat/{}/">💬 OPEN CHAT</a>', obj.id)
    open_chat_btn.short_description = 'Chat'

    # ===== BEAUTIFUL LOCK FOR LIVE CHAT LIST PAGE =====
    def changelist_view(self, request, extra_context=None):
        # Allowed: Owner + Store Manager + Customer Care
        # NOT allowed: Fulfillment (Ismail)
        if not (request.user.is_superuser or request.user.groups.filter(name__in=['Store Manager', 'Customer Care']).exists()):
            return render(request, 'admin/chatbot/permission_denied.html', {
                'title': 'Access Denied',
                'opts': self.model._meta,
            }, status=403)
        return super().changelist_view(request, extra_context=extra_context)

    # ===== ONLY ONE get_urls - INSIDE CLASS =====
    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path('chat/<int:session_id>/', self.admin_site.admin_view(self.chat_view), name='livechat_chat'),
            path('chat/<int:session_id>/send/', self.admin_site.admin_view(self.chat_send), name='livechat_send'),
            path('chat/<int:session_id>/poll/', self.admin_site.admin_view(self.chat_poll), name='livechat_poll'),
            path('chat/<int:session_id>/end/', self.admin_site.admin_view(self.chat_end), name='livechat_end'),
            path('check-new/', self.admin_site.admin_view(self.check_new), name='livechat_check_new'),
            path('live-visitors/', self.admin_site.admin_view(self.live_visitors_view), name='live_visitors'),
            path('live-visitors/api/', self.admin_site.admin_view(self.live_visitors_api), name='live_visitors_api'),
            path('analytics/', self.admin_site.admin_view(self.analytics_view), name='analytics'),
            path('analytics/api/', self.admin_site.admin_view(self.analytics_api), name='analytics_api'),
        ]
        return custom + urls

    def chat_view(self, request, session_id):
        # ===== BEAUTIFUL LOCK FOR CHAT PAGE =====
        if not (request.user.is_superuser or request.user.groups.filter(name__in=['Store Manager', 'Customer Care']).exists()):
            return render(request, 'admin/chatbot/permission_denied.html', {
                'title': 'Access Denied',
                'opts': self.model._meta,
            }, status=403)
        session = get_object_or_404(LiveChatSession, id=session_id)
        messages = LiveChatMessage.objects.filter(session=session).order_by('created_at')
        profile, _ = AgentProfile.objects.get_or_create(user=request.user)
        session.is_new_request = False
        session.save()
        return render(request, 'admin/chatbot/livechat_chat.html', {
            'session': session, 'messages': messages, 'profile': profile,
            'quick_replies': QUICK_REPLIES, 'opts': self.model._meta,
            'title': f'Chat with {session.customer_name}',
        })

    def chat_send(self, request, session_id):
        if not (request.user.is_superuser or request.user.groups.filter(name__in=['Store Manager', 'Customer Care']).exists()):
            return JsonResponse({'error': 'Permission denied'}, status=403)
        if request.method == 'POST':
            data = json.loads(request.body)
            session = get_object_or_404(LiveChatSession, id=session_id)
            profile, _ = AgentProfile.objects.get_or_create(user=request.user)
            if not LiveChatMessage.objects.filter(session=session, sender='agent').exists():
                LiveChatMessage.objects.create(session=session, sender='agent', message=profile.intro_message)
            LiveChatMessage.objects.create(session=session, sender='agent', message=data.get('message', ''))
            session.status = 'active'
            session.save()
            return JsonResponse({'ok': True})
        return JsonResponse({'ok': False})

    def chat_poll(self, request, session_id):
        if not (request.user.is_superuser or request.user.groups.filter(name__in=['Store Manager', 'Customer Care']).exists()):
            return JsonResponse({'error': 'Permission denied'}, status=403)
        msgs = LiveChatMessage.objects.filter(session_id=session_id).order_by('created_at')
        data = [{'sender': m.sender, 'message': m.message, 'time': m.created_at.strftime('%H:%M')} for m in msgs]
        return JsonResponse({'messages': data})

    def chat_end(self, request, session_id):
        if not (request.user.is_superuser or request.user.groups.filter(name__in=['Store Manager', 'Customer Care']).exists()):
            return JsonResponse({'error': 'Permission denied'}, status=403)
        session = get_object_or_404(LiveChatSession, id=session_id)
        session.status = 'closed'
        session.save()
        LiveChatMessage.objects.create(session=session, sender='system', message="Agent has ended the chat. You are back to AI Assistant.")
        return JsonResponse({'ok': True})

    def check_new(self, request):
        if not (request.user.is_superuser or request.user.groups.filter(name__in=['Store Manager', 'Customer Care']).exists()):
            return JsonResponse({'error': 'Permission denied'}, status=403)
        count = LiveChatSession.objects.filter(status='waiting', is_new_request=True).count()
        latest = LiveChatSession.objects.filter(status__in=['waiting', 'active']).order_by('-updated_at').first()
        return JsonResponse({
            'new_count': count,
            'latest_id': latest.id if latest else None,
            'latest_msg': latest.messages.last().message if latest and latest.messages.exists() else ''
        })

    def live_visitors_view(self, request):
        # LOCK: Only Owner (Abba) and Store Manager (Yusuf) can see Live Visitors
        if not (request.user.is_superuser or request.user.groups.filter(name='Store Manager').exists()):
            return render(request, 'admin/chatbot/permission_denied.html', {
                'title': 'Access Denied',
                'opts': self.model._meta,
            }, status=403)
        from django.utils import timezone
        from datetime import timedelta
        visitors = []
        total = 0
        customers = 0
        if HAS_VISITOR:
            LiveVisitor.objects.filter(last_seen__lt=timezone.now() - timedelta(minutes=2)).delete()
            visitors = LiveVisitor.objects.all().order_by('-last_seen')
            total = visitors.count()
            customers = visitors.filter(is_staff=False).count()
        return render(request, 'admin/chatbot/live_visitors.html', {
            'visitors': visitors, 'total': total, 'customers': customers,
            'opts': self.model._meta, 'title': 'Live Visitors - Who Is Online',
        })

    def live_visitors_api(self, request):
        # LOCK: Only Owner (Abba) and Store Manager (Yusuf)
        if not (request.user.is_superuser or request.user.groups.filter(name='Store Manager').exists()):
            from django.http import JsonResponse as _JR
            return _JR({'error': 'Permission denied'}, status=403)
        from django.utils import timezone
        from datetime import timedelta
        visitors = []
        if HAS_VISITOR:
            LiveVisitor.objects.filter(last_seen__lt=timezone.now() - timedelta(minutes=2)).delete()
            visitors = list(LiveVisitor.objects.all().order_by('-last_seen').values('page', 'ip', 'is_staff', 'last_seen'))
            for v in visitors:
                v['last_seen'] = v['last_seen'].strftime('%H:%M:%S') if v['last_seen'] else ''
        return JsonResponse({'visitors': visitors, 'total': len(visitors)})

    # ===== ANALYTICS - INSIDE CLASS =====
    def analytics_view(self, request):
        # LOCK: Only Owner (Abba) and Store Manager (Yusuf) can see money
        if not (request.user.is_superuser or request.user.groups.filter(name='Store Manager').exists()):
            return render(request, 'admin/chatbot/permission_denied.html', {
                'title': 'Access Denied',
                'opts': self.model._meta,
            }, status=403)
        return render(request, 'admin/chatbot/analytics.html', {
            'opts': self.model._meta,
            'title': 'Analytics',
        })

    def analytics_api(self, request):
        # LOCK: Only Owner (Abba) and Store Manager (Yusuf) can get numbers
        if not (request.user.is_superuser or request.user.groups.filter(name='Store Manager').exists()):
            from django.http import JsonResponse as _JR
            return _JR({'error': 'Permission denied'}, status=403)
        from store.models import Product, Order, OrderItem
        from django.contrib.auth import get_user_model
        from django.db.models import Count, Sum
        from django.utils import timezone
        from datetime import timedelta
        User = get_user_model()
        period = request.GET.get('period', 'all')
        now = timezone.now()
        if period == 'today':
            orders = Order.objects.filter(created_at__date=now.date())
            days = 1
        elif period == '7':
            orders = Order.objects.filter(created_at__gte=now - timedelta(days=7))
            days = 7
        elif period == '30':
            orders = Order.objects.filter(created_at__gte=now - timedelta(days=30))
            days = 30
        else:
            orders = Order.objects.all()
            days = 7

        total_products = Product.objects.count()
        total_orders = orders.count()
        total_customers = User.objects.filter(is_staff=False).count()
        total_revenue = orders.filter(payment_status='paid').aggregate(Sum('total'))['total__sum'] or 0
        avg_order = float(total_revenue / total_orders) if total_orders else 0
        pending_orders = orders.filter(status='pending').count()

        order_ids = orders.values_list('id', flat=True)
        top_products = OrderItem.objects.filter(order_id__in=order_ids).values('product_name').annotate(
            total_qty=Sum('quantity'), total_orders=Count('order', distinct=True), revenue=Sum('price')
        ).order_by('-total_qty')[:5]

        most_ordered = top_products[0]['product_name'] if top_products else 'No orders yet'
        most_ordered_qty = int(top_products[0]['total_qty']) if top_products else 0

        status_data = list(orders.values('status').annotate(count=Count('id')).order_by('-count'))

        # Revenue + Orders per day
        labels, rev_data, ord_data = [], [], []
        for i in range(days-1, -1, -1):
            day = now.date() - timedelta(days=i)
            d_orders = orders.filter(created_at__date=day)
            labels.append(day.strftime('%a %d %b'))
            ord_data.append(d_orders.count())
            rev_data.append(float(d_orders.filter(payment_status='paid').aggregate(Sum('total'))['total__sum'] or 0))

        # Top Customers
        top_customers = list(orders.values('customer_name', 'email').annotate(
            total_orders=Count('id'), total_spent=Sum('total')
        ).order_by('-total_spent')[:5])

        # Low Stock - if your Product has stock field
        try:
            low_stock = list(Product.objects.filter(stock__lte=5).values('name', 'stock')[:5])
        except:
            low_stock = []

        recent_orders = list(orders.order_by('-created_at')[:8].values('id', 'customer_name', 'total', 'status', 'payment_status', 'created_at'))

        for o in recent_orders:
            o['created_at'] = o['created_at'].strftime('%d %b %H:%M')
            o['total'] = float(o['total'])

        return JsonResponse({
            'total_products': total_products, 'total_orders': total_orders,
            'total_customers': total_customers, 'total_revenue': float(total_revenue),
            'avg_order': avg_order, 'pending_orders': pending_orders,
            'most_ordered': most_ordered, 'most_ordered_qty': most_ordered_qty,
            'top_products': list(top_products), 'top_customers': top_customers,
            'low_stock': low_stock, 'recent_orders': recent_orders,
            'bar_labels': [p['product_name'][:20] for p in top_products],
            'bar_data': [int(p['total_qty']) for p in top_products],
            'pie_labels': [s['status'] for s in status_data],
            'pie_data': [s['count'] for s in status_data],
            'line_labels': labels, 'line_data': ord_data, 'rev_labels': labels, 'rev_data': rev_data,
        })

@admin.register(LiveChatMessage)
class LiveChatMessageAdmin(admin.ModelAdmin):
    list_display = ['session', 'sender', 'message', 'created_at']
    list_filter = ['sender']

if HAS_VISITOR:
    @admin.register(LiveVisitor)
    class LiveVisitorAdmin(admin.ModelAdmin):
        list_display = ['page', 'ip', 'device_type', 'is_staff', 'last_seen']
        list_filter = ['is_staff']
        ordering = ['-last_seen']
        def device_type(self, obj):
            return 'Mobile' if 'Mobile' in (obj.user_agent or '') else 'Desktop'
        device_type.short_description = 'Device'
        def has_add_permission(self, request):
            return False
        def has_change_permission(self, request, obj=None):
            return False

# ❌ DO NOT ADD ANYTHING BELOW THIS LINE - NO SECOND get_urls HERE