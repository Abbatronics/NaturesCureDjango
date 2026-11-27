from django.shortcuts import render, redirect
from .tasks import send_marketing_message
from .models import MarketingMessage
from store.models import Product

def send_message_page(request):
    if request.method == 'POST':
        message = request.POST.get('message')
        subject = request.POST.get('subject', 'New From NaturesCure 🌿')
        headline = request.POST.get('headline', 'New Arrivals Just For You')
        discount_code = request.POST.get('discount_code', '')
        product_ids = request.POST.getlist('products')

        if message:
            campaign = MarketingMessage.objects.create(
                message=message,
                subject=subject,
                headline=headline,
                discount_code=discount_code,
            )
            if product_ids:
                campaign.products.set(product_ids)
            # Send via Celery - no block
            send_marketing_message.delay(campaign.id)

        return redirect('/marketing/send/') # <-- This fix make history show immediately

    return render(request, 'marketing/send_message.html', {
        'messages': MarketingMessage.objects.all().order_by('-created_at'),
        'products': Product.objects.all().order_by('-created_at')[:100],
        'customers_count': __import__('marketing.models', fromlist=['Customer']).Customer.objects.exclude(email='').count(),
    })