import json
import os
import re
import urllib.request
import urllib.error
from django.conf import settings
from django.template.loader import render_to_string
from django.contrib.auth import get_user_model
from .models import Customer, MarketingMessage

SITE_URL = os.getenv('SITE_URL', 'https://www.naturescurehealth.com')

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
        if e:
            recipients.add(e.strip().lower())
    for e in Customer.objects.exclude(email='').exclude(email__isnull=True).values_list('email', flat=True):
        if e:
            recipients.add(e.strip().lower())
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

    logo_url = f"{SITE_URL}/static/Natures-cure-logo.jpg"
    print(f"Recipients: {len(recipients)}", flush=True)

    html_content = render_to_string('marketing/email_marketing.html', {
        'campaign': campaign,
        'products': products_list,
        'has_logo': True,
    })
    # Replace cid: images with public URLs, Brevo no need attachment
    html_content = html_content.replace('cid:logo', logo_url)
    for p in products_list:
        if p.has_image:
            try:
                html_content = html_content.replace(f'cid:{p.cid_name}', p.image.url)
            except Exception as e:
                print(f"Image URL error {p.name}: {e}", flush=True)

    api_key = os.getenv('BREVO_API_KEY')
    if not api_key:
        print("BREVO_API_KEY missing", flush=True)
        campaign.sent_to_count = 0
        campaign.is_sent = True
        campaign.save(update_fields=['sent_to_count', 'is_sent'])
        return 0

    sender_email = os.getenv('BREVO_SENDER_EMAIL', 'naturescuresupplements@gmail.com')
    sent = 0

    for i in range(0, len(recipients), 20):
        batch = recipients[i:i + 20]
        payload = {
            "sender": {"name": "NaturesCure", "email": sender_email},
            "to": [{"email": sender_email}],
            "bcc": [{"email": e} for e in batch],
            "subject": campaign.subject,
            "htmlContent": html_content,
            "textContent": campaign.message,
        }
        req = urllib.request.Request(
            'https://api.brevo.com/v3/smtp/email',
            data=json.dumps(payload).encode(),
            headers={
                'api-key': api_key,
                'Content-Type': 'application/json',
                'Accept': 'application/json',
            },
            method='POST',
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                print(f"Batch {i} sent: {resp.status} {resp.read().decode()}", flush=True)
                sent += len(batch)
        except urllib.error.HTTPError as e:
            print(f"Batch {i} failed: {e.code} {e.read().decode()}", flush=True)
        except Exception as e:
            print(f"Batch {i} failed: {e}", flush=True)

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
    print(f"Cron check: {len(due_ids)} campaign(s) due at {now}", flush=True)
    for cid in due_ids:
        claimed = MarketingMessage.objects.filter(id=cid, is_sent=False).update(is_sent=True)
        if not claimed:
            continue
        try:
            send_marketing_message(cid)
        except Exception as e:
            print(f"Campaign {cid} failed: {e}", flush=True)
    return len(due_ids)