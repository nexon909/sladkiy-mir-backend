from django.urls import path
from .views import (
    CategoryListView,
    ProductListView,
    OrderCreateView,
    OrderDetailView,
    telegram_webhook,
    admin_create_product,
    admin_delete_product
)

urlpatterns = [
    path('categories/', CategoryListView.as_view(), name='category-list'),
    path('products/', ProductListView.as_view(), name='product-list'),
    path('products/manage/', admin_create_product, name='admin-product-create'),
    path('products/manage/<int:pk>/', admin_delete_product, name='admin-product-delete'),
    path('orders/', OrderCreateView.as_view(), name='order-create'),
    path('orders/<int:pk>/', OrderDetailView.as_view(), name='order-detail'),
    path('telegram/webhook/', telegram_webhook, name='telegram-webhook'),
]