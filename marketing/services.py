from django.core.mail import EmailMultiAlternatives
from django.conf import settings
from django.template.loader import render_to_string
from .models import Customer

def get_recipients():
    emails = set()
    for c in Customer.objects.exclude(email='').exclude(email__isnull=True):
        emails.add(c.email.strip().lower())
    return list(emails)

def send_marketing_email(campaign):
    recipients = get_recipients()
    if not recipients:
        return 0

    products = campaign.products.filter(is_active=True)
    # If you no select products, use Best Sellers automatically
    if not products.exists():
        from store.models import Product
        products = Product.objects.filter(is_best_seller=True)[:6]
        if not products.exists():
            products = Product.objects.all().order_by('-created_at')[:6]

    html_content = render_to_string('marketing/email_marketing.html', {
        'campaign': campaign,
        'products': products,
    })
    text_content = f"{campaign.headline}\n\n{campaign.message}\n\nShop: https://naturescure.ng/store/shop/\nCode: {campaign.discount_code}"

    sent = 0
    for i in range(0, len(recipients), 50):
        batch = recipients[i:i+50]
        msg = EmailMultiAlternatives(
            subject=campaign.subject,
            body=text_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            bcc=batch,
        )
        msg.attach_alternative(html_content, "text/html")
        msg.send(fail_silently=False)
        sent += len(batch)

    campaign.sent_to_count = sent
    campaign.is_sent = True
    campaign.save()
    return sent