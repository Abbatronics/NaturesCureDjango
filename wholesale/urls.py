from django.urls import path
from . import views

urlpatterns = [
    path('', views.wholesale_list, name='wholesale_list'),
    path('<slug:slug>/', views.wholesale_detail, name='wholesale_detail'),
    path('product/<slug:slug>/', views.wholesale_detail, name='wholesale_detail_product'),
    path('<slug:slug>/add/', views.add_wholesale_to_cart, name='add_wholesale_to_cart'),
    path('product/<slug:slug>/add/', views.add_wholesale_to_cart, name='add_wholesale_to_cart_product'),
]