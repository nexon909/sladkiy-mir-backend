import os
import requests


def get_bot_token():
    return os.getenv('TELEGRAM_BOT_TOKEN', '')


def get_admin_chat_id():
    return os.getenv('TELEGRAM_CHAT_ID', '')


def format_order_text(order, status_banner=""):
    if order.lat and order.lng:
        google_maps_url = f"https://maps.google.com/?q={order.lat:.6f},{order.lng:.6f}"
        yandex_maps_url = f"https://yandex.ru/maps/?pt={order.lng:.6f},{order.lat:.6f}&z=16"
        maps_text = (
            f"🗺 <b>Локация покупателя:</b>\n"
            f"👉 <a href='{google_maps_url}'>Google Maps</a> | "
            f"<a href='{yandex_maps_url}'>Yandex Maps</a>"
        )
    else:
        maps_text = "🗺 <b>Локация:</b> Не указана"

    items_text = ""
    for item in order.items.all():
        items_text += f"• <b>{item.product_name}</b> — {item.quantity} шт. ({item.price:,.0f} сум)\n"

    delivery_date_str = order.delivery_date.strftime('%d.%m.%Y') if order.delivery_date else 'Не указана'

    header = f"{status_banner}\n\n" if status_banner else ""

    return (
        f"{header}"
        f"🍰 <b>ЗАКАЗ №{order.id}</b>\n\n"
        f"👤 <b>Клиент:</b> {order.customer_name}\n"
        f"📞 <b>Телефон:</b> {order.phone}\n"
        f"💬 <b>Telegram:</b> {order.telegram or 'Не указан'}\n"
        f"📍 <b>Адрес:</b> {order.address}\n"
        f"📅 <b>Дата доставки:</b> {delivery_date_str}\n"
        f"⏰ <b>Время доставки:</b> {order.delivery_slot}\n\n"
        f"📦 <b>Состав заказа:</b>\n{items_text}\n"
        f"💰 <b>ИТОГО:</b> <b>{order.total_amount:,.0f} сум</b>\n"
        f"💬 <b>Комментарий:</b> {order.notes or 'Нет'}\n\n"
        f"{maps_text}"
    )


def send_telegram_notification(order):
    token = get_bot_token()
    chat_id = get_admin_chat_id()

    if not token or not chat_id:
        print("Telegram Token или Chat ID не настроены в .env")
        return False

    message = format_order_text(order, "🔔 <b>НОВЫЙ ЗАКАЗ!</b>")

    # Inline-кнопки для администратора
    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "✅ Принять заказ", "callback_data": f"accept_{order.id}"},
                {"text": "❌ Отклонить", "callback_data": f"reject_{order.id}"}
            ]
        ]
    }

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        'chat_id': chat_id,
        'text': message,
        'parse_mode': 'HTML',
        'disable_web_page_preview': True,
        'reply_markup': reply_markup
    }

    try:
        response = requests.post(url, json=payload, timeout=5)
        return response.ok
    except Exception as e:
        print(f"Ошибка отправки в Telegram: {e}")
        return False


def send_client_message(chat_id, text):
    """Отправляет уведомление о статусе заказа напрямую клиенту"""
    token = get_bot_token()
    if not token or not chat_id:
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        'chat_id': chat_id,
        'text': text,
        'parse_mode': 'HTML'
    }
    try:
        requests.post(url, json=payload, timeout=5)
        return True
    except Exception as e:
        print(f"Ошибка отправки клиенту: {e}")
        return False


def edit_admin_message(chat_id, message_id, new_text, reply_markup=None):
    """Обновляет сообщение и кнопки у администратора после нажатия"""
    token = get_bot_token()
    if not token:
        return

    url = f"https://api.telegram.org/bot{token}/editMessageText"
    payload = {
        'chat_id': chat_id,
        'message_id': message_id,
        'text': new_text,
        'parse_mode': 'HTML',
        'disable_web_page_preview': True
    }
    if reply_markup:
        payload['reply_markup'] = reply_markup

    try:
        requests.post(url, json=payload, timeout=5)
    except Exception as e:
        print(f"Ошибка обновления сообщения админа: {e}")