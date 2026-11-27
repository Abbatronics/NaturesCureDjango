from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("store", "0007_order_orderitem"),
    ]

    operations = [
        migrations.AlterField(
            model_name="order",
            name="payment_method",
            field=models.CharField(
                choices=[
                    ("cod", "Pay on Delivery"),
                    ("paystack", "Paystack - Pay Now"),
                    ("flutterwave", "Flutterwave - Pay Now"),
                    ("transfer", "Direct Bank Transfer"),
                    ("opay", "OPay"),
                ],
                default="cod",
                max_length=20,
            ),
        ),
    ]
