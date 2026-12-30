from django.db import models
from django.conf import settings

class Wallet(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    balance = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} - ₦{self.balance}"

class Dispute(models.Model):
    REASON_CHOICES = [
        ('wrong', 'Wrong Item'),
        ('damaged', 'Damaged / Broken'),
        ('expired', 'Expired Product'),
        ('not_described', 'Not As Described'),
        ('changed_mind', 'Changed Mind'),
    ]
    REFUND_METHOD = [
        ('bank', 'Bank Transfer'),
        ('wallet', 'NaturesCure Wallet'),
    ]
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('picked_up', 'Picked Up'),
        ('refunded', 'Refunded'),
        ('dispute', 'Dispute Opened'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    # We use text, not ForeignKey, because you don't have orders app
    order_number = models.CharField(max_length=100, help_text="e.g. NC-1234")
    order_total = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    product_name = models.CharField(max_length=200)
    reason = models.CharField(max_length=20, choices=REASON_CHOICES)
    want = models.CharField(max_length=20, choices=[('refund','Refund'), ('replacement','Replacement')], default='refund')
    refund_method = models.CharField(max_length=10, choices=REFUND_METHOD, default='bank')
    bank_name = models.CharField(max_length=100, blank=True, null=True)
    account_number = models.CharField(max_length=20, blank=True, null=True)
    account_name = models.CharField(max_length=100, blank=True, null=True)
    photo = models.ImageField(upload_to='disputes/', blank=True, null=True)
    comment = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    admin_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user} - {self.product_name} - {self.status}"

class WalletTransaction(models.Model):
    TYPE_CHOICES = [('credit', 'Credit'), ('debit', 'Debit')]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='wallet_transactions')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    transaction_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    description = models.CharField(max_length=255, blank=True)
    order = models.ForeignKey('store.Order', on_delete=models.SET_NULL, null=True, blank=True, related_name='wallet_transactions')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['-created_at']
    def __str__(self):
        return f"{self.user} {self.transaction_type} ₦{self.amount}"