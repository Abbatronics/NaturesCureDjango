from email.mime.image import MIMEImage
from celery import shared_task
from django.core.mail import EmailMultiAlternatives
from django.conf import settings
from django.template.loader import render_to_string
from django.contrib.auth import get_user_model
from .models import Customer, MarketingMessage
from io import BytesIO
from PIL import Image
import os

def compress_image(path):
    try:
        img = Image.open(path)
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.thumbnail((600, 600))
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=70, optimize=True)
        return buf.getvalue()
    except Exception as e:
        print(f"Compress error: {e}")
        with open(path, 'rb') as f:
            return f.read()

def get_logo_path():
    # Your real logo first, then others as backup
    candidates = [
        os.path.join(settings.BASE_DIR, 'static', 'Natures-cure-logo.jpeg'),
        os.path.join(settings.BASE_DIR, 'static', 'Natures-cure-logo.png'),
        os.path.join(settings.BASE_DIR, 'static', 'Natures-cure-logo.jpg'),
        os.path.join(settings.BASE_DIR, 'static', 'images', 'logo.png'),
        os.path.join(settings.BASE_DIR, 'static', 'images', 'logo.jpg'),
        os.path.join(settings.BASE_DIR, 'static', 'logo.png'),
        os.path.join(settings.BASE_DIR, 'staticfiles', 'Natures-cure-logo.jpeg'),
        os.path.join(settings.MEDIA_ROOT, 'logo.png'),
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None

@shared_task
def send_marketing_message(message_id=None, message_text=None):
    if isinstance(message_id, int):
        campaign = MarketingMessage.objects.get(id=message_id)
    else:
        campaign = MarketingMessage.objects.create(
            message=str(message_id or message_text or ""),
            subject="New From NaturesCure 🌿"
        )

    # ALL REGISTERED USERS + CUSTOMERS
    User = get_user_model()
    recipients = set()
    for e in User.objects.exclude(email='').exclude(email__isnull=True).values_list('email', flat=True):
        if e: recipients.add(e.strip().lower())
    for e in Customer.objects.exclude(email='').exclude(email__isnull=True).values_list('email', flat=True):
        if e: recipients.add(e.strip().lower())
    recipients = list(recipients)

    products = campaign.products.all()
    if not products.exists():
        from store.models import Product
        products = Product.objects.all().order_by('-created_at')[:9]

    products_list = []
    for p in products:
        p.cid_name = f"product_{p.id}"
        p.has_image = bool(p.image)
        products_list.append(p)

    logo_path = get_logo_path()
    has_logo = bool(logo_path)
    print(f"Logo found: {logo_path} | Recipients: {len(recipients)}")

    html_content = render_to_string('marketing/email_marketing.html', {
        'campaign': campaign,
        'products': products_list,
        'has_logo': has_logo,
    })

    sent = 0
    for i in range(0, len(recipients), 20):
        batch = recipients[i:i+20]
        msg = EmailMultiAlternatives(
            subject=campaign.subject,
            body=campaign.message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            bcc=batch
        )
        msg.attach_alternative(html_content, "text/html")

        # Attach Logo
        if has_logo:
            try:
                logo_data = compress_image(logo_path)
                logo_img = MIMEImage(logo_data, _subtype="jpeg")
                logo_img.add_header('Content-ID', '<logo>')
                logo_img.add_header('Content-Disposition', 'inline', filename="logo.jpg")
                msg.attach(logo_img)
            except Exception as e:
                print(f"Logo error: {e}")

        # Attach Products
        for p in products_list:
            if p.has_image:
                try:
                    data = compress_image(p.image.path)
                    img = MIMEImage(data, _subtype="jpeg")
                    img.add_header('Content-ID', f'<{p.cid_name}>')
                    img.add_header('Content-Disposition', 'inline', filename=f"{p.cid_name}.jpg")
                    msg.attach(img)
                except Exception as e:
                    print(f"Image error {p.name}: {e}")

        msg.send(fail_silently=False)
        sent += len(batch)

    campaign.sent_to_count = sent
    campaign.is_sent = True
    campaign.save()
    return sent

@shared_task
def check_scheduled_campaigns():
    """Celery Beat go call this every 1 minute"""
    from django.utils import timezone
    from .models import MarketingMessage

    now = timezone.now()
    due = MarketingMessage.objects.filter(
        is_sent=False,
        send_at__isnull=False,
        send_at__lte=now
    )
    print(f"Beat check: {due.count()} campaign(s) due at {now}")
    for campaign in due:
        print(f"Sending scheduled: {campaign.subject}")
        send_marketing_message.delay(campaign.id)
    return due.count()