import requests
from django.conf import settings

def create_paystack_link(email, amount_naira, product_name):
    """Create Paystack payment link, return URL"""
    url = "https://api.paystack.co/transaction/initialize"
    headers = {
        "Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}",
        "Content-Type": "application/json"
    }
    # Paystack uses kobo, so * 100
    data = {
        "email": email,
        "amount": int(amount_naira * 100),
        "metadata": {"product": product_name}
    }
    res = requests.post(url, headers=headers, json=data, timeout=10)
    result = res.json()
    if result.get('status'):
        return result['data']['authorization_url']
    return None