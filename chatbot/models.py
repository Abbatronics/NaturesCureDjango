from django.db import models
from django.conf import settings

class LiveChatSession(models.Model):
    STATUS_CHOICES = [
        ('waiting', 'Waiting for Agent'),
        ('active', 'Active - Agent Joined'),
        ('closed', 'Closed'),
    ]
    customer_name = models.CharField(max_length=200, default="")
    phone = models.CharField(max_length=20, default="")
    email = models.EmailField(blank=True, default="")
    client_id = models.CharField(max_length=200, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='waiting')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_new_request = models.BooleanField(default=False)
    current_page = models.CharField(max_length=500, blank=True, default='')

    def __str__(self):
        return f"{self.customer_name} - {self.status}"

class LiveChatMessage(models.Model):
    session = models.ForeignKey(LiveChatSession, on_delete=models.CASCADE, related_name='messages')
    sender = models.CharField(max_length=20, choices=[('customer', 'Customer'), ('agent', 'Agent'), ('system', 'System')])
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.sender}: {self.message[:50]}"

class AgentProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    display_name = models.CharField(max_length=100, default="NaturesCure Agent")
    intro_message = models.CharField(max_length=300, default="Hello, my name is Abba. How can I help you today?")
    avatar = models.ImageField(upload_to='agent_avatars/', blank=True, null=True)

    def __str__(self):
        return self.display_name

# chatbot/models.py - ADD THIS
from django.db import models
from django.utils import timezone

class LiveVisitor(models.Model):
    session_key = models.CharField(max_length=100, unique=True)
    ip = models.CharField(max_length=50, blank=True, null=True)
    page = models.CharField(max_length=500, blank=True, null=True, default="/")
    user_agent = models.CharField(max_length=500, blank=True, null=True)
    is_staff = models.BooleanField(default=False)
    last_seen = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.page} - {self.last_seen.strftime('%H:%M:%S')}"

    class Meta:
        ordering = ['-last_seen']