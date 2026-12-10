from django.urls import path
from . import views

urlpatterns = [
    path('create/', views.create_dispute, name='create_dispute'),
    path('my/', views.my_disputes, name='my_disputes'),
    path('mark_refunded/<int:dispute_id>/', views.mark_refunded, name='mark_refunded'),
]