from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.conf import settings
from django.utils import timezone
from .tasks import send_marketing_message, check_scheduled_campaigns
from .models import MarketingMessage
from store.models import Product

def send_message_page(request):
    if request.method == 'POST':
        message = request.POST.get('message')
        subject = request.POST.get('subject', 'New From NaturesCure 🌿')
        headline = request.POST.get('headline', 'New Arrivals Just For You')
        discount_code = request.POST.get('discount_code', '')
        product_ids = request.POST.getlist('products')
        send_at_raw = request.POST.get('send_at', '')  # e.g. 2026-12-23T10:00

        if message:
            campaign = MarketingMessage.objects.create(
                message=message,
                subject=subject,
                headline=headline,
                discount_code=discount_code,
            )
            if product_ids:
                campaign.products.set(product_ids)

            # If user picked a future time -> schedule it, don't send now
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
                    send_marketing_message(campaign.id)
            else:
                # Send NOW - direct call, no Celery, no .delay()
                send_marketing_message(campaign.id)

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
    count = check_scheduled_campaigns()
    return JsonResponse({'sent_due': count})