"""Telegram Bot API — minimal httpx mijozi (qo'shimcha kutubxona yo'q).

Xato: `TelegramError(description, code)`. Testlar `api_for` ni soxta mijoz bilan almashtiradi.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Optional

import httpx


class TelegramError(Exception):
    def __init__(self, description: str, code: int = 0):
        super().__init__(description)
        self.description = description
        self.code = code


class TelegramApi:
    def __init__(self, token: str, *, timeout: float = 15.0):
        self.token = token
        self.base = f"https://api.telegram.org/bot{token}"
        self.timeout = timeout

    async def call(self, method: str, *, files: Optional[dict] = None, **params: Any) -> Any:
        payload = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in params.items() if v is not None}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, read=self.timeout + 30)) as client:
                r = await client.post(f"{self.base}/{method}", data=payload, files=files)
        except httpx.HTTPError as e:
            raise TelegramError(f"Telegram'ga ulanmadi: {str(e)[:120]}")
        try:
            body = r.json()
        except ValueError:
            raise TelegramError(f"Telegram javobi tushunarsiz (HTTP {r.status_code})", r.status_code)
        if not body.get("ok"):
            raise TelegramError(str(body.get("description") or f"HTTP {r.status_code}"), int(body.get("error_code") or r.status_code))
        return body.get("result")

    # ---- bot ----
    async def get_me(self) -> dict:
        return await self.call("getMe")

    async def set_webhook(self, url: str, secret: str) -> Any:
        return await self.call("setWebhook", url=url, secret_token=secret, allowed_updates=["message", "callback_query"], drop_pending_updates=True)

    async def delete_webhook(self) -> Any:
        return await self.call("deleteWebhook", drop_pending_updates=False)

    async def get_webhook_info(self) -> dict:
        return await self.call("getWebhookInfo")

    async def get_updates(self, offset: Optional[int], timeout: int = 25) -> list:
        return await self.call("getUpdates", offset=offset, timeout=timeout, allowed_updates=["message", "callback_query"]) or []

    async def set_my_commands(self, commands: list[dict]) -> Any:
        return await self.call("setMyCommands", commands=commands)

    async def set_my_description(self, description: str) -> Any:
        return await self.call("setMyDescription", description=description)

    async def set_my_short_description(self, short_description: str) -> Any:
        return await self.call("setMyShortDescription", short_description=short_description)

    # ---- messages ----
    async def send_message(self, chat_id: int, text: str, reply_markup: Optional[dict] = None) -> dict:
        return await self.call("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML", disable_web_page_preview=True, reply_markup=reply_markup)

    async def edit_message_text(self, chat_id: int, message_id: int, text: str, reply_markup: Optional[dict] = None) -> Any:
        return await self.call("editMessageText", chat_id=chat_id, message_id=message_id, text=text, parse_mode="HTML",
                               disable_web_page_preview=True, reply_markup=reply_markup)

    async def edit_reply_markup(self, chat_id: int, message_id: int, reply_markup: Optional[dict] = None) -> Any:
        return await self.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id, reply_markup=reply_markup or {"inline_keyboard": []})

    async def send_photo(self, chat_id: int, photo: bytes, caption: Optional[str] = None, reply_markup: Optional[dict] = None,
                         *, filename: str = "banner.jpg", mime: str = "image/jpeg") -> dict:
        return await self.call("sendPhoto", files={"photo": (filename, photo, mime)}, chat_id=chat_id, caption=caption,
                               parse_mode="HTML" if caption else None, reply_markup=reply_markup)

    async def set_chat_menu_button(self, menu_button: dict, chat_id: Optional[int] = None) -> Any:
        """Chat pastidagi «Menu» tugmasi: `{"type": "web_app", "text": …, "web_app": {"url": …}}` yoki `{"type": "commands"}`.
        `chat_id` berilmasa — botning hamma chatlari uchun sukut (mijoz boti — do'kon ilovasi)."""
        return await self.call("setChatMenuButton", chat_id=chat_id, menu_button=menu_button)

    async def answer_callback(self, callback_query_id: str, text: Optional[str] = None, show_alert: bool = False) -> Any:
        return await self.call("answerCallbackQuery", callback_query_id=callback_query_id, text=text, show_alert=show_alert or None)

    async def delete_message(self, chat_id: int, message_id: int) -> Any:
        return await self.call("deleteMessage", chat_id=chat_id, message_id=message_id)

    # ---- files (kuryer yuborgan rasm) ----
    async def get_file(self, file_id: str) -> dict:
        """`file_path` va `file_size` — yuklab olish uchun (Bot API chegarasi 20 MB)."""
        return await self.call("getFile", file_id=file_id)

    async def download_file(self, file_path: str, *, max_bytes: int = 20 * 1024 * 1024) -> bytes:
        url = f"https://api.telegram.org/file/bot{self.token}/{file_path}"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, read=self.timeout + 45)) as client:
                r = await client.get(url)
        except httpx.HTTPError as e:
            raise TelegramError(f"Telegram'dan fayl olinmadi: {str(e)[:120]}")
        if r.status_code != 200:
            raise TelegramError(f"Telegram fayli topilmadi (HTTP {r.status_code})", r.status_code)
        if len(r.content) > max_bytes:
            raise TelegramError("Fayl juda katta")
        return r.content


def api_for(token: str) -> TelegramApi:
    """Token → mijoz. Testlar shu funksiyani soxta mijoz bilan almashtiradi."""
    return TelegramApi(token)


ApiFactory = Callable[[str], TelegramApi]
