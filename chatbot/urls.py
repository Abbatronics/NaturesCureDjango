from django.urls import path
from . import views

urlpatterns = [
    # Customer Chatbot + Payment
    path('api/', views.chat_api, name='chat_api'),
    path('pay/', views.create_payment, name='create_payment'),
    path('payment-success/', views.payment_success, name='payment_success'),

    # Live Chat - Customer polling
    path('live-chat/poll/<int:session_id>/', views.live_chat_poll, name='live_chat_poll'),
    path('live-chat/page-ping/', views.page_ping, name='page_ping'),
    path('live-chat/send-agent/<int:session_id>/', views.live_chat_send_agent, name='live_chat_send_agent'),

    # Agent Dashboard
    path('agent/', views.agent_dashboard, name='agent_dashboard'),
    path('agent/chat/<int:session_id>/', views.agent_chat_room, name='agent_chat_room'),
    path('agent/send/<int:session_id>/', views.agent_send, name='agent_send'),
    path('agent/end/<int:session_id>/', views.agent_end_chat, name='agent_end_chat'),
    path('agent/check-new/', views.agent_check_new, name='agent_check_new'),
    path('agent/profile/', views.agent_profile_edit, name='agent_profile_edit'),
    path('live-chat/back-to-ai/<int:session_id>/', views.customer_back_to_ai, name='customer_back_to_ai'),
    
]