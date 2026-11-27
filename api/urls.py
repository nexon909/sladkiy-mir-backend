from django.urls import path
from .views import (
    CategoryListView,
    ProductListView,
    OrderCreateView,
    OrderDetailView,
    telegram_webhook
)

urlpatterns = [
    path('categories/', CategoryListView.as_view(), name='category-list'),
    path('products/', ProductListView.as_view(), name='product-list'),
    path('orders/', OrderCreateView.as_view(), name='order-create'),
    path('orders/<int:pk>/', OrderDetailView.as_view(), name='order-detail'),
    path('telegram/webhook/', telegram_webhook, name='telegram-webhook'),
]