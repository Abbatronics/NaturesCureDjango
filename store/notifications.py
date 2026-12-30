import threading
from django.core.mail import send_mail
from django.conf import settings
from django.contrib.auth import get_user_model
from .models import Notification

User = get_user_model()

MESSAGES = {
    'pending': ("Order Received ✅", "We have received your order {order_number}. We will confirm it shortly."),
    'confirmed': ("Payment Confirmed ✅", "We have confirmed your payment for order {order_number}. Thank you!"),
    'processing': ("Order Processing ⚙️", "Your order {order_number} is now being processed. We are preparing it for delivery."),
    'shipped': ("Order Shipped 🚚", "Good news! Your order {order_number} has left our store and is on its way to you."),
    'delivered': ("Delivered 🎉", "Your order {order_number} has been delivered. Thank you for shopping with NaturesCure!"),
    'cancelled': ("Order Cancelled ❌", "Sorry, your order {order_number} has been cancelled. Please contact us if you need assistance."),
}

def _send_email_async(subject, message, recipient):
    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient],
            fail_silently=True,
        )
    except Exception as e:
        print(f"Email failed: {e}")

def notify_order_status(order, old_status=None):
    status = order.status
    if old_status == status:
        return
    if status not in MESSAGES:
        return
    title, msg_template = MESSAGES[status]
    message = msg_template.format(order_number=order.order_number)
    if Notification.objects.filter(order_number=order.order_number, title=title).exists():
        return
    user = None
    if order.email:
        user = User.objects.filter(email__iexact=order.email).first()
    Notification.objects.create(
        user=user,
        email=order.email,
        phone=getattr(order, 'phone', ''),
        title=title,
        message=message,
        order_number=order.order_number,
    )
    if order.email:
        threading.Thread(
            target=_send_email_async,
            args=(
                f"{title} - Order {order.order_number}",
                f"Hi {order.customer_name},\n\n{message}\n\nYou can track your order from your dashboard.",
                order.email,
            ),
            daemon=True,
        ).start()