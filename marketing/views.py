import threading
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.conf import settings
from django.utils import timezone
from .tasks import send_marketing_message, check_scheduled_campaigns
from .models import MarketingMessage
from store.models import Product

def _send_in_background(campaign_id):
    try:
        send_marketing_message(campaign_id)
    except Exception as e:
        print(f"Marketing send failed {campaign_id}: {e}")

def send_message_page(request):
    if request.method == 'POST':
        message = request.POST.get('message')
        subject = request.POST.get('subject', 'New From NaturesCure 🌿')
        headline = request.POST.get('headline', 'New Arrivals Just For You')
        discount_code = request.POST.get('discount_code', '')
        product_ids = request.POST.getlist('products')
        send_at_raw = request.POST.get('send_at', '')
        if message:
            campaign = MarketingMessage.objects.create(
                message=message,
                subject=subject,
                headline=headline,
                discount_code=discount_code,
            )
            if product_ids:
                campaign.products.set(product_ids)
            if send_at_raw:
                from datetime import datetime
                try:
                    send_at = datetime.fromisoformat(send_at_raw)
                    if timezone.is_naive(send_at):
                        send_at = timezone.make_aware(send_at)
                    campaign.send_at = send_at
                    campaign.is_sent = False
                    campaign.save()
                except Exception as e:
                    print(f"send_at parse error: {e}")
                    threading.Thread(target=_send_in_background, args=(campaign.id,), daemon=True).start()
            else:
                # Send NOW for background, no block page
                threading.Thread(target=_send_in_background, args=(campaign.id,), daemon=True).start()
        return redirect('/marketing/send/')
    return render(request, 'marketing/send_message.html', {
        'messages': MarketingMessage.objects.all().order_by('-created_at'),
        'products': Product.objects.all().order_by('-created_at')[:100],
        'customers_count': __import__('marketing.models', fromlist=['Customer']).Customer.objects.exclude(email='').count(),
    })

def cron_send_scheduled(request):
    """Free cron-job.org will ping this every 5 mins - replaces Celery Beat"""
    if request.GET.get('key') != getattr(settings, 'CRON_SECRET', 'naturescure123'):
        return JsonResponse({'error': 'unauthorized'}, status=403)
    # Return immediately, work for background thread
    threading.Thread(target=check_scheduled_campaigns, daemon=True).start()
    return JsonResponse({'started': True})