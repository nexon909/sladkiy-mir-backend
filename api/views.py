import os
import requests
from django.views.decorators.csrf import csrf_exempt
from rest_framework import generics, status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from .models import Category, Product, Order
from .serializers import CategorySerializer, ProductSerializer, OrderCreateSerializer
from .telegram import (
    send_telegram_notification,
    send_client_message,
    edit_admin_message,
    format_order_text,
    get_bot_token,
    get_admin_chat_id
)


class CategoryListView(generics.ListAPIView):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer


class ProductListView(generics.ListAPIView):
    queryset = Product.objects.filter(is_available=True)
    serializer_class = ProductSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        category = self.request.query_params.get('category')
        if category:
            queryset = queryset.filter(category__slug=category)
        return queryset


# Секретный PIN-код для управления товарами с сайта (совпадает с фронтендом)
ADMIN_PIN_CODE = os.getenv('SITE_ADMIN_PIN', '2026')


@api_view(['POST'])
@parser_classes([MultiPartParser, FormParser])
def admin_create_product(request):
    """Создание нового товара прямо с сайта (с загрузкой картинки)"""
    pin = request.headers.get('X-Admin-Pin') or request.data.get('admin_pin')
    if str(pin) != str(ADMIN_PIN_CODE):
        return Response({'detail': 'Неверный PIN-код администратора'}, status=status.HTTP_403_FORBIDDEN)

    category_slug = request.data.get('category_slug', 'cakes')
    category_obj, _ = Category.objects.get_or_create(
        slug=category_slug,
        defaults={'name': category_slug.capitalize()}
    )

    data = request.data.copy()
    data['category'] = category_obj.id

    serializer = ProductSerializer(data=data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['DELETE'])
def admin_delete_product(request, pk):
    """Удаление товара с витрины по ID"""
    pin = request.headers.get('X-Admin-Pin')
    if str(pin) != str(ADMIN_PIN_CODE):
        return Response({'detail': 'Неверный PIN-код администратора'}, status=status.HTTP_403_FORBIDDEN)

    try:
        product = Product.objects.get(pk=pk)
        product.delete()
        return Response({'ok': True}, status=status.HTTP_204_NO_CONTENT)
    except Product.DoesNotExist:
        return Response({'detail': 'Товар не найден'}, status=status.HTTP_404_NOT_FOUND)


class OrderCreateView(generics.CreateAPIView):
    queryset = Order.objects.all()
    serializer_class = OrderCreateSerializer

    def perform_create(self, serializer):
        order = serializer.save()
        send_telegram_notification(order)


class OrderDetailView(generics.RetrieveAPIView):
    """Позволяет сайту проверять актуальный статус заказа (Принят / В пути / Отклонен)"""
    queryset = Order.objects.all()
    serializer_class = OrderCreateSerializer


@api_view(['POST'])
@csrf_exempt
def telegram_webhook(request):
    """Обработчик нажатий кнопок и сообщений в Telegram-боте"""
    data = request.data
    token = get_bot_token()

    # 1. Если пользователь написал боту /start (для привязки уведомлений)
    if 'message' in data:
        msg = data['message']
        chat_id = str(msg['chat']['id'])
        text = msg.get('text', '').strip()

        if text.startswith('/start'):
            welcome_text = (
                f"👋 <b>Добро пожаловать в кондитерскую «Сладкий Мир»!</b>\n\n"
                f"Ваш личный код для уведомлений о заказах: <code>{chat_id}</code>\n\n"
                f"Мы автоматически сообщим вам сюда, как только ваш заказ примут и отправят с курьером! 🎂🚚"
            )
            send_client_message(chat_id, welcome_text)
            return Response({"ok": True})

        # 2. Если админ вводит причину отклонения заказа
        admin_chat_id = str(get_admin_chat_id())
        if chat_id == admin_chat_id:
            pending_order = Order.objects.filter(status='AWAITING_REASON').order_by('-id').first()
            if pending_order:
                pending_order.status = 'CANCELLED'
                pending_order.cancel_reason = text
                pending_order.save()

                send_client_message(
                    chat_id,
                    f"❌ <b>Заказ №{pending_order.id} отклонён.</b>\nПричина: <i>{text}</i>"
                )

                if pending_order.telegram_chat_id:
                    send_client_message(
                        pending_order.telegram_chat_id,
                        f"😔 <b>К сожалению, ваш заказ №{pending_order.id} в «Сладкий Мир» был отклонён.</b>\n\n"
                        f"📝 <b>Причина:</b> {text}\n\n"
                        f"Вы можете оформить новый заказ на сайте или связаться с нами."
                    )
                return Response({"ok": True})

    # 3. Обработка нажатий на inline-кнопки (Принять / В пути / Отклонить)
    if 'callback_query' in data:
        callback = data['callback_query']
        callback_id = callback['id']
        callback_data = callback.get('data', '')
        chat_id = callback['message']['chat']['id']
        message_id = callback['message']['message_id']

        # Отвечаем Telegram, чтобы убрать часики загрузки на кнопке
        requests.post(
            f"https://api.telegram.org/bot{token}/answerCallbackQuery",
            json={"callback_query_id": callback_id}
        )

        try:
            action, order_id_str = callback_data.split('_')
            order = Order.objects.get(id=int(order_id_str))
        except Exception:
            return Response({"ok": True})

        if action == 'accept':
            order.status = 'PROCESSING'
            order.save()

            new_text = format_order_text(order, "✅ <b>ЗАКАЗ ПРИНЯТ (Готовится)</b>")
            next_keyboard = {
                "inline_keyboard": [
                    [{"text": "🚚 Заказ уже в пути", "callback_data": f"delivering_{order.id}"}]
                ]
            }
            edit_admin_message(chat_id, message_id, new_text, next_keyboard)

            if order.telegram_chat_id:
                send_client_message(
                    order.telegram_chat_id,
                    f"🎉 <b>Ваш заказ №{order.id} принят кондитерской «Сладкий Мир»!</b>\n"
                    f"Наши кондитеры уже начали его готовить 🎂"
                )

        elif action == 'delivering':
            order.status = 'DELIVERING'
            order.save()

            new_text = format_order_text(order, "🚚 <b>ЗАКАЗ В ПУТИ (Передан курьеру)</b>")
            next_keyboard = {
                "inline_keyboard": [
                    [{"text": "🏁 Заказ доставлен", "callback_data": f"completed_{order.id}"}]
                ]
            }
            edit_admin_message(chat_id, message_id, new_text, next_keyboard)

            if order.telegram_chat_id:
                send_client_message(
                    order.telegram_chat_id,
                    f"🚚 <b>Отличные новости! Ваш заказ №{order.id} уже в пути!</b>\n"
                    f"Курьер скоро будет по адресу: <i>{order.address}</i>."
                )

        elif action == 'completed':
            order.status = 'COMPLETED'
            order.save()

            new_text = format_order_text(order, "🏁 <b>ЗАКАЗ УСПЕШНО ДОСТАВЛЕН</b>")
            edit_admin_message(chat_id, message_id, new_text, None)

            if order.telegram_chat_id:
                send_client_message(
                    order.telegram_chat_id,
                    f"🍰 <b>Ваш заказ №{order.id} доставлен!</b>\n"
                    f"Приятного аппетита! Будем рады видеть вас снова в «Сладкий Мир» ❤️"
                )

        elif action == 'reject':
            order.status = 'AWAITING_REASON'
            order.save()

            new_text = format_order_text(order, "⏳ <b>ОТКЛОНЕНИЕ ЗАКАЗА...</b>")
            edit_admin_message(chat_id, message_id, new_text, None)

            send_client_message(
                chat_id,
                f"✍️ <b>Напишите ответным сообщением причину отклонения заказа №{order.id}</b>\n"
                f"<i>(Например: «К сожалению, выбранный торт закончился»)</i>:"
            )

    return Response({"ok": True})