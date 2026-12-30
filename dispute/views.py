from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.conf import settings
import requests
from django.http import HttpResponse
from django.middleware.csrf import get_token
from .models import Dispute, Wallet, WalletTransaction
from .forms import DisputeForm
from store.models import Order

@login_required
def create_dispute(request):
    initial = {
        'order_number': request.GET.get('order_number', ''),
        'product_name': request.GET.get('product_name', ''),
    }
    if request.method == 'POST':
        form = DisputeForm(request.POST, request.FILES)
        if form.is_valid():
            dispute = form.save(commit=False)
            order = Order.objects.filter(order_number=dispute.order_number).first()

            if not order:
                form.add_error('order_number', 'Order not found. Check the order number.')
            elif order.user_id and order.user_id != request.user.id:
                form.add_error('order_number', 'This order does not belong to your account.')
            elif not order.user_id and (not order.email or not request.user.email or order.email.lower() != request.user.email.lower()):
                form.add_error('order_number', 'This order does not belong to your account email.')
            elif order.status == 'cancelled' or order.payment_status == 'refunded':
                form.add_error('order_number', 'This order was already cancelled or refunded.')
            elif Dispute.objects.filter(order_number=order.order_number).exclude(status__in=['refunded', 'rejected', 'closed']).exists():
                form.add_error('order_number', 'A dispute already exists for this order.')
            else:
                dispute.user = request.user
                dispute.order_total = order.total
                dispute.product_name = ', '.join(order.items.values_list('product_name', flat=True)) or dispute.product_name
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
    transactions = WalletTransaction.objects.filter(user=request.user).order_by('-created_at')[:20]
    return render(request, 'dispute/my_disputes.html', {'disputes': disputes, 'wallet': wallet, 'transactions': transactions})

def refund_via_paystack(order_number, amount_naira):
    try:
        order = Order.objects.get(order_number=order_number)
    except Order.DoesNotExist:
        return False, f"Order {order_number} not found"

    if order.payment_method != 'paystack':
        return False, f"This order was paid by {order.payment_method}, not Paystack. Refund manually."
    if order.payment_status != 'paid':
        return False, "This order is not marked as paid."
    if not order.payment_reference:
        return False, "This order has no payment_reference saved. Refund manually in Paystack Dashboard."

    from decimal import Decimal, ROUND_HALF_UP
    amount = Decimal(str(amount_naira)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    max_refund = (order.total or Decimal('0')) - (order.shipping_fee or Decimal('0'))
    if amount <= 0 or amount > max_refund:
        return False, f"Invalid refund amount ₦{amount}. Max allowed is ₦{max_refund}."

    secret = getattr(settings, 'PAYSTACK_SECRET_KEY', '')
    if not secret:
        return False, "PAYSTACK_SECRET_KEY not in settings.py"

    headers = {
        'Authorization': f'Bearer {secret}',
        'Content-Type': 'application/json',
    }
    amount_kobo = int(amount * 100)

    try:
        res = requests.post(
            'https://api.paystack.co/refund',
            headers=headers,
            json={'transaction': order.payment_reference, 'amount': amount_kobo},
            timeout=20
        )
        data = res.json()
    except Exception as e:
        return False, f"Paystack connection error: {e}"

    if res.status_code in (200, 201) and data.get('status') is True:
        return True, "Paystack refund successful"
    return False, data.get('message', 'Paystack refund failed')

@login_required
def mark_refunded(request, dispute_id):
    dispute = get_object_or_404(Dispute, id=dispute_id)
    if not request.user.is_staff:
        return redirect('my_disputes')

    if dispute.want != 'refund':
        messages.warning(request, 'This customer asked for replacement, not refund.')
        return redirect('/admin/dispute/dispute/')
    if dispute.status in ('refunded', 'rejected'):
        messages.warning(request, f'This dispute is already {dispute.status}.')
        return redirect('/admin/dispute/dispute/')

    order = Order.objects.filter(order_number=dispute.order_number).first()
    if order and order.payment_status == 'refunded':
        messages.warning(request, 'This order is already marked as refunded.')
        return redirect('/admin/dispute/dispute/')

    if request.method != 'POST':
        return HttpResponse(f'''
            <h2>Confirm refund for dispute #{dispute.id}?</h2>
            <p>Order: {dispute.order_number} | Total: ₦{dispute.order_total} | Method: {dispute.refund_method}</p>
            <p>Bank: {dispute.bank_name or '-'} | {dispute.account_number or '-'} | {dispute.account_name or '-'}</p>
            <p><b>For manual bank refund, transfer the money first before clicking.</b></p>
            <form method="post">
                <input type="hidden" name="csrfmiddlewaretoken" value="{get_token(request)}">
                <button type="submit" style="background:#28a745;color:white;padding:10px 18px;border:0;border-radius:5px;font-weight:bold;">Yes, Refund Now</button>
                <a href="/admin/dispute/dispute/" style="margin-left:10px;">Cancel</a>
            </form>
        ''')

    old_status = dispute.status
    claimed = Dispute.objects.filter(id=dispute.id).exclude(status__in=['refunded', 'rejected']).update(status='refunded')
    if not claimed:
        messages.warning(request, 'This dispute is already refunded or rejected.')
        return redirect('/admin/dispute/dispute/')
    dispute.status = 'refunded'

    shipping_fee = order.shipping_fee if order and order.shipping_fee else 0

    from decimal import Decimal
    refund_amount = Decimal(str(dispute.order_total)) - Decimal(str(shipping_fee))
    if refund_amount < 0:
        refund_amount = Decimal("0.00")

    if dispute.refund_method == 'wallet':
        with transaction.atomic():
            wallet, created = Wallet.objects.get_or_create(user=dispute.user)
            wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
            wallet.balance += refund_amount
            wallet.save(update_fields=['balance'])
            WalletTransaction.objects.create(
                user=dispute.user,
                amount=refund_amount,
                transaction_type='credit',
                description=f"Dispute #{dispute.id} refund for order {dispute.order_number}",
                order=order,
            )
            if order:
                Order.objects.filter(pk=order.pk).update(payment_status='refunded')
        dispute.admin_note = f"Refunded ₦{refund_amount} to Wallet (Product only, Shipping ₦{shipping_fee} NOT refunded)"
        dispute.save()
        messages.success(request, f'Dispute marked as Refunded - {dispute.admin_note}')
        return redirect('/admin/dispute/dispute/')

    if order and order.payment_method == 'paystack':
        success, msg = refund_via_paystack(dispute.order_number, refund_amount)
        if success:
            Order.objects.filter(pk=order.pk).update(payment_status='refunded')
            dispute.admin_note = f"Auto-refunded ₦{refund_amount} via Paystack (Product only, Shipping ₦{shipping_fee} NOT refunded)"
            dispute.save()
            messages.success(request, f'✅ Paystack refund successful - ₦{refund_amount} sent back to customer (Shipping NOT refunded)')
        else:
            dispute.admin_note = f"Paystack refund FAILED: {msg}"
            dispute.status = old_status
            dispute.save()
            messages.error(request, f'❌ Paystack refund failed: {msg} - NOT marked as refunded.')
        return redirect('/admin/dispute/dispute/')

    if order:
        Order.objects.filter(pk=order.pk).update(payment_status='refunded')
    dispute.admin_note = f"Manual bank refund ₦{refund_amount} to {dispute.bank_name} {dispute.account_number} ({dispute.account_name}) (Product only, Shipping ₦{shipping_fee} NOT refunded)"
    dispute.save()
    messages.success(request, f'Dispute marked as Refunded - {dispute.admin_note}')
    return redirect('/admin/dispute/dispute/')