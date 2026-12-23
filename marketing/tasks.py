from email.mime.image import MIMEImage
from django.core.mail import EmailMultiAlternatives, get_connection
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

def send_marketing_message(message_id=None, message_text=None):
    if isinstance(message_id, int):
        campaign = MarketingMessage.objects.get(id=message_id)
    else:
        campaign = MarketingMessage.objects.create(
            message=str(message_id or message_text or ""),
            subject="New From NaturesCure 🌿"
        )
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
    # Compress images ONCE, not per batch
    attachments = []
    if has_logo:
        try:
            attachments.append((compress_image(logo_path), 'logo', 'logo.jpg'))
        except Exception as e:
            print(f"Logo error: {e}")
    for p in products_list:
        if p.has_image:
            try:
                attachments.append((compress_image(p.image.path), p.cid_name, f"{p.cid_name}.jpg"))
            except Exception as e:
                print(f"Image error {p.name}: {e}")
    sent = 0
    connection = get_connection(timeout=getattr(settings, 'EMAIL_TIMEOUT', 5))
    for i in range(0, len(recipients), 20):
        batch = recipients[i:i+20]
        msg = EmailMultiAlternatives(
            subject=campaign.subject,
            body=campaign.message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            bcc=batch,
            connection=connection,
        )
        msg.attach_alternative(html_content, "text/html")
        for data, cid, filename in attachments:
            img = MIMEImage(data, _subtype="jpeg")
            img.add_header('Content-ID', f'<{cid}>')
            img.add_header('Content-Disposition', 'inline', filename=filename)
            msg.attach(img)
        try:
            msg.send(fail_silently=False)
            sent += len(batch)
        except Exception as e:
            print(f"Batch {i} failed: {e}")
            continue
    campaign.sent_to_count = sent
    campaign.is_sent = True
    campaign.save(update_fields=['sent_to_count', 'is_sent'])
    return sent

def check_scheduled_campaigns():
    from django.utils import timezone
    now = timezone.now()
    due_ids = list(MarketingMessage.objects.filter(
        is_sent=False, send_at__isnull=False, send_at__lte=now
    ).values_list('id', flat=True))
    print(f"Cron check: {len(due_ids)} campaign(s) due at {now}")
    for cid in due_ids:
        # Claim first so cron no go resend same campaign if e timeout
        claimed = MarketingMessage.objects.filter(id=cid, is_sent=False).update(is_sent=True)
        if not claimed:
            continue
        try:
            send_marketing_message(cid)
        except Exception as e:
            print(f"Campaign {cid} failed: {e}")
    return len(due_ids)