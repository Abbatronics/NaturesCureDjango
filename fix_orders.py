from store.models import Order, OrderItem, Product

orders = Order.objects.filter(payment_method='paystack', status='confirmed')
fixed_count = 0
skipped_count = 0

for order in orders:
    if OrderItem.objects.filter(order=order).exists():
        skipped_count += 1
        continue
    note = order.note or ""
    product_name = ""
    if "Product:" in note:
        try:
            product_name = note.split("Product:")[1].split("|")[0].strip()
        except Exception:
            product_name = ""
    product_obj = None
    if product_name:
        product_obj = Product.objects.filter(name__iexact=product_name).first()
        if not product_obj:
            product_obj = Product.objects.filter(name__icontains=product_name).first()
    if product_obj:
        OrderItem.objects.create(
            order=order,
            product_name=product_obj.name,
            product_id=product_obj.pk,
            image=product_obj.image.url if product_obj.image else "",
            variant="Default",
            price=order.total,
            quantity=1,
            subtotal=order.total,
        )
        fixed_count += 1
        print(f"Fixed: {order.order_number} -> {product_obj.name}")
    else:
        print(f"Could not find product for {order.order_number} - Note: {note}")

print(f"Fixed: {fixed_count} orders")
print(f"Already had items, skipped: {skipped_count} orders")
print("Done")