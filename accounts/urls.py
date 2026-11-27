from django.urls import path
from . import views

urlpatterns = [
    
    path('signup-otp/', views.send_otp_view, name='send_otp'),
    path('verify-otp/', views.verify_otp_view, name='verify_otp'),
    path('set-preference/', views.set_preference, name='set_preference'),
]
