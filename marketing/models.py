from django.db import models
from django.contrib.auth import get_user_model
from store.models import Product

User = get_user_model()

class Customer(models.Model):
    name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email

class MarketingMessage(models.Model):
    subject = models.CharField(max_length=255, default="New From NaturesCure 🌿")
    message = models.TextField()
    products = models.ManyToManyField(Product, blank=True)
    send_at = models.DateTimeField(null=True, blank=True, help_text="Leave empty to send now, or pick date/time to schedule")
    sent_to_count = models.IntegerField(default=0)
    is_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.subject