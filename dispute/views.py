from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.conf import settings
import requests

from .models import Dispute, Wallet
from .forms import DisputeForm
from store.models import Order  # ★ Your Order is in store app - confirmed from your models.py

@login_required
def create_dispute(request):
    initial = {
        'order_number': request.GET.get('order_number', ''),
        'order_total': request.GET.get('order_total', ''),
        'product_name': request.GET.get('product_name', ''),
    }
    if request.method == 'POST':
        form = DisputeForm(request.POST, request.FILES)
        if form.is_valid():
            dispute = form.save(commit=False)
            dispute.user = request.user
            dispute.save()
            messages.success(request, 'Dispute / Return request submitted. We will review it.')
            return redirect('my_disputes')
    else:
        form = DisputeForm(initial=initial)
    return render(request, 'dispute/create_dispute.html', {'form': form})

@login_required
def my_disputes(request):
    disputes = Dispute.objects.filter(user=request.user).order_by('-created_at')
    wallet, created = Wallet.objects.get_or_create(user=request.user)
    return render(request, 'dispute/my_disputes.html', {'disputes': disputes, 'wallet': wallet})

def refund_via_paystack(order_number, amount_naira):
    """
    Uses Order.payment_reference - your exact field name
    """
    try:
        order = Order.objects.get(order_number=order_number)
    except Order.DoesNotExist:
        return False, f"Order {order_number} not found"

    # ★ YOUR EXACT FIELD
    paystack_ref = order.payment_reference

    if not paystack_ref:
        return False, "This order has no payment_reference saved. It was paid before you saved reference, or paid with COD / Transfer. Refund manually in Paystack Dashboard."

    secret = getattr(settings, 'PAYSTACK_SECRET_KEY', '')
    if not secret:
        return False, "PAYSTACK_SECRET_KEY not in settings.py"

    headers = {
        'Authorization': f'Bearer {secret}',
        'Content-Type': 'application/json',
    }
    amount_kobo = int(float(amount_naira) * 100)

    try:
        res = requests.post(
            'https://api.paystack.co/refund',
            headers=headers,
            json={'transaction': paystack_ref, 'amount': amount_kobo},
            timeout=20
        )
        data = res.json()
    except Exception as e:
        return False, f"Paystack connection error: {e}"

    if data.get('status') is True:
        return True, "Paystack refund successful"
    else:
        return False, data.get('message', 'Paystack refund failed')

@login_required
def mark_refunded(request, dispute_id):
    dispute = get_object_or_404(Dispute, id=dispute_id)
    if not request.user.is_staff:
        return redirect('my_disputes')

    if dispute.status == 'refunded':
        messages.warning(request, 'This dispute is already refunded.')
        return redirect('/admin/dispute/dispute/')

    # === FIX: REFUND PRODUCT PRICE ONLY, SHIPPING FEE NO REFUND ===
    # Order Total = Product + Shipping. We must remove shipping.
    shipping_fee = 0
    try:
        order = Order.objects.get(order_number=dispute.order_number)
        shipping_fee = order.shipping_fee or 0
    except Order.DoesNotExist:
        order = None
        shipping_fee = 0

    # Refund = Total - Shipping
    from decimal import Decimal
    refund_amount = Decimal(str(dispute.order_total)) - Decimal(str(shipping_fee))
    if refund_amount < 0:
        refund_amount = Decimal("0.00")
    # === END FIX ===

    # CASE 1: WALLET
    if dispute.refund_method == 'wallet':
        wallet, created = Wallet.objects.get_or_create(user=dispute.user)
        wallet.balance += refund_amount
        wallet.save()
        dispute.admin_note = f"Refunded ₦{refund_amount} to Wallet (Product only, Shipping ₦{shipping_fee} NOT refunded)"
        dispute.status = 'refunded'
        dispute.save()
        messages.success(request, f'Dispute marked as Refunded - {dispute.admin_note}')
        return redirect('/admin/dispute/dispute/')

    # CASE 2: BANK / CARD - AUTO REFUND VIA PAYSTACK
    success, msg = refund_via_paystack(dispute.order_number, refund_amount)

    if success:
        dispute.admin_note = f"Auto-refunded ₦{refund_amount} via Paystack (Product only, Shipping ₦{shipping_fee} NOT refunded)"
        dispute.status = 'refunded'
        dispute.save()
        messages.success(request, f'✅ Paystack refund successful - ₦{refund_amount} sent back to customer (Shipping NOT refunded)')
    else:
        dispute.admin_note = f"Paystack refund FAILED: {msg}"
        dispute.save()
        messages.error(request, f'❌ Paystack refund failed: {msg} - NOT marked as refunded.')

    return redirect('/admin/dispute/dispute/')