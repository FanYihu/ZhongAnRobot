from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from contextlib import suppress
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import quote_plus

import dingtalk_stream
import websockets
from dingtalk_stream import AckMessage, CardCallbackMessage

from app.services.chat_engine import ChatEngine


logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
DOTENV_PATH = BACKEND_DIR / ".env"
END_SESSION_COMMANDS = {"结束对话", "结束会话", "重新开始报价"}
CARD_ACTION_PREFIX = "za_"


def load_env_file(path: Path) -> Dict[str, str]:
    if not path.exists():
        return {}

    config: Dict[str, str] = {}
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            config[key.strip()] = value.strip().strip('"').strip("'")
    return config


class DingTalkQuoteBotHandler(dingtalk_stream.ChatbotHandler):
    """DingTalk chatbot callback handler backed by the existing ChatEngine."""

    def __init__(self, chat_engine: ChatEngine, bot_logger: Optional[logging.Logger] = None) -> None:
        super().__init__()
        self.chat_engine = chat_engine
        self._chat_lock: Optional[asyncio.Lock] = None
        self._card_contexts: Dict[str, Dict[str, Any]] = {}
        self._processed_messages: Dict[str, float] = {}
        self._message_dedupe_ttl_seconds = 300
        if bot_logger:
            self.logger = bot_logger

    def _get_chat_lock(self) -> asyncio.Lock:
        if self._chat_lock is None:
            self._chat_lock = asyncio.Lock()
        return self._chat_lock

    async def process(self, callback: dingtalk_stream.CallbackMessage):
        incoming_message = dingtalk_stream.ChatbotMessage.from_dict(callback.data)
        text = self._extract_text(incoming_message)
        session_id = self._extract_session_id(incoming_message)
        if not text or not session_id:
            return AckMessage.STATUS_OK, "ignored"

        dedupe_key = self._message_dedupe_key(incoming_message, session_id, text)
        if self._is_duplicate_message(dedupe_key):
            self.logger.info("Ignored duplicate DingTalk message: %s", dedupe_key)
            return AckMessage.STATUS_OK, "ignored"

        if self.chat_engine.is_redundant_after_quote(text, session_id):
            self.logger.info("Ignored redundant DingTalk message after quote: %s", text)
            return AckMessage.STATUS_OK, "ignored"

        async with self._get_chat_lock():
            if text not in END_SESSION_COMMANDS and self.chat_engine.is_redundant_after_quote(text, session_id):
                self.logger.info("Ignored queued redundant DingTalk message after quote: %s", text)
                return AckMessage.STATUS_OK, "ignored"

            try:
                if text in END_SESSION_COMMANDS:
                    response = await asyncio.to_thread(self.chat_engine.reset_session, session_id)
                    await self._send_card_reply(
                        incoming_message,
                        session_id,
                        response["message"],
                        self._buttons_for_response(response),
                    )
                else:
                    response = await asyncio.to_thread(
                        self.chat_engine.handle_message,
                        text,
                        session_id,
                    )
                    await self._send_card_reply(
                        incoming_message,
                        session_id,
                        response["message"],
                        self._buttons_for_response(response),
                    )
                reply = response["message"]
            except Exception as exc:
                self.logger.exception("DingTalk bot failed to process message")
                reply = f"抱歉，这次处理失败了：{exc}"
                await asyncio.to_thread(self.reply_text, reply, incoming_message)

        return AckMessage.STATUS_OK, "OK"

    async def process_card_callback(self, callback_message: CardCallbackMessage):
        action_id = self._extract_action_id(callback_message.content)
        if not action_id:
            return AckMessage.STATUS_OK, "ignored"

        context = self._card_contexts.get(callback_message.card_instance_id)
        if not context:
            self.logger.warning("Unknown DingTalk card callback instance: %s", callback_message.card_instance_id)
            return AckMessage.STATUS_OK, "ignored"

        incoming_message = context["incoming_message"]
        session_id = context["session_id"]

        async with self._get_chat_lock():
            if action_id == "za_quote_restart":
                response = await asyncio.to_thread(self.chat_engine.reset_session, session_id)
                await self._send_card_reply(
                    incoming_message,
                    session_id,
                    response["message"],
                    self._buttons_for_response(response),
                )
            else:
                self.logger.warning("Unknown DingTalk card action id: %s", action_id)

        return AckMessage.STATUS_OK, "OK"

    def _extract_text(self, incoming_message: dingtalk_stream.ChatbotMessage) -> str:
        text_content = getattr(incoming_message, "text", None)
        return (getattr(text_content, "content", "") or "").strip()

    def _extract_session_id(self, incoming_message: dingtalk_stream.ChatbotMessage) -> str:
        conversation_id = getattr(incoming_message, "conversation_id", "") or ""
        sender_id = getattr(incoming_message, "sender_id", "") or ""
        if conversation_id and sender_id:
            return f"{conversation_id}:{sender_id}"
        return conversation_id or sender_id or getattr(incoming_message, "message_id", "")

    async def _send_card_reply(
        self,
        incoming_message: dingtalk_stream.ChatbotMessage,
        session_id: str,
        markdown: str,
        button_list: Optional[list] = None,
    ) -> None:
        if button_list:
            card = await asyncio.to_thread(
                self.reply_markdown_button,
                incoming_message,
                markdown,
                button_list,
                "",
                "中安 AI 报价助手",
            )
        else:
            card = await asyncio.to_thread(
                self.reply_markdown_card,
                markdown,
                incoming_message,
                "中安 AI 报价助手",
            )
        self._remember_card_context(card, incoming_message, session_id)

    def _remember_card_context(
        self,
        ai_card,
        incoming_message: Optional[dingtalk_stream.ChatbotMessage] = None,
        session_id: Optional[str] = None,
    ) -> None:
        card_instance_id = getattr(ai_card, "card_instance_id", "")
        if not card_instance_id:
            return
        existing = self._card_contexts.get(card_instance_id, {})
        if incoming_message is not None:
            existing["incoming_message"] = incoming_message
        if session_id is not None:
            existing["session_id"] = session_id
        if existing:
            self._card_contexts[card_instance_id] = existing

    def _buttons_for_response(self, response: Dict[str, Any]) -> list:
        if response.get("quote_ready"):
            return [
                self._card_button("重新开始报价", "za_quote_restart", "blue"),
            ]

        return []

    def _card_button(self, text: str, action_id: str, color: str = "blue") -> Dict[str, Any]:
        return {
            "text": text,
            "color": color,
            "id": action_id,
            "request": True,
        }

    def _extract_action_id(self, content: Any) -> str:
        if isinstance(content, dict):
            for key in ("actionId", "action_id", "id", "buttonId", "button_id"):
                value = content.get(key)
                if isinstance(value, str) and value.startswith(CARD_ACTION_PREFIX):
                    return value
            action_ids = content.get("actionIds")
            if isinstance(action_ids, list):
                for value in action_ids:
                    if isinstance(value, str) and value.startswith(CARD_ACTION_PREFIX):
                        return value
            for value in content.values():
                action_id = self._extract_action_id(value)
                if action_id:
                    return action_id
        elif isinstance(content, list):
            for item in content:
                action_id = self._extract_action_id(item)
                if action_id:
                    return action_id
        elif isinstance(content, str) and content.startswith(CARD_ACTION_PREFIX):
            return content
        return ""

    def _message_dedupe_key(
        self,
        incoming_message: dingtalk_stream.ChatbotMessage,
        session_id: str,
        text: str,
    ) -> str:
        message_id = getattr(incoming_message, "message_id", "") or ""
        if message_id:
            return f"message:{message_id}"
        return f"fallback:{session_id}:{text}"

    def _is_duplicate_message(self, dedupe_key: str) -> bool:
        now = time.monotonic()
        expired_keys = [
            key
            for key, timestamp in self._processed_messages.items()
            if now - timestamp > self._message_dedupe_ttl_seconds
        ]
        for key in expired_keys:
            self._processed_messages.pop(key, None)

        if dedupe_key in self._processed_messages:
            return True

        self._processed_messages[dedupe_key] = now
        return False


class DingTalkCardCallbackHandler(dingtalk_stream.CallbackHandler):
    """Handle DingTalk interactive card button callbacks."""

    def __init__(self, quote_handler: DingTalkQuoteBotHandler) -> None:
        super().__init__()
        self.quote_handler = quote_handler

    async def process(self, callback: dingtalk_stream.CallbackMessage):
        card_callback = CardCallbackMessage.from_dict(callback.data)
        return await self.quote_handler.process_card_callback(card_callback)


class DingTalkBotService:
    """Manage the DingTalk Stream connection inside the FastAPI process."""

    def __init__(self, chat_engine: Optional[ChatEngine] = None) -> None:
        self._chat_engine = chat_engine
        self._client: Optional[dingtalk_stream.DingTalkStreamClient] = None
        self._task: Optional[asyncio.Task[None]] = None
        self._stop_requested = False
        self._config = self._load_config()

    @property
    def enabled(self) -> bool:
        enabled = self._config["enabled"].lower() in {"1", "true", "yes", "on"}
        return enabled and bool(self._config["client_id"] and self._config["client_secret"])

    def _load_config(self) -> Dict[str, str]:
        file_config = load_env_file(DOTENV_PATH)
        keys = {
            "enabled": ("DINGTALK_BOT_ENABLED",),
            "client_id": ("DINGTALK_CLIENT_ID", "DINGTALK_APP_KEY"),
            "client_secret": ("DINGTALK_CLIENT_SECRET", "DINGTALK_APP_SECRET"),
        }

        def pick(*names: str) -> str:
            for name in names:
                value = os.environ.get(name) or file_config.get(name)
                if value:
                    return value
            return ""

        return {key: pick(*names) for key, names in keys.items()}

    def _get_chat_engine(self) -> ChatEngine:
        if self._chat_engine is None:
            self._chat_engine = ChatEngine()
        return self._chat_engine

    def _build_client(self) -> dingtalk_stream.DingTalkStreamClient:
        credential = dingtalk_stream.Credential(
            self._config["client_id"],
            self._config["client_secret"],
        )
        client = dingtalk_stream.DingTalkStreamClient(credential)
        handler = DingTalkQuoteBotHandler(self._get_chat_engine(), logger)
        card_handler = DingTalkCardCallbackHandler(handler)
        client.register_callback_handler(dingtalk_stream.ChatbotMessage.TOPIC, handler)
        client.register_callback_handler(dingtalk_stream.ChatbotMessage.DELEGATE_TOPIC, handler)
        client.register_callback_handler(dingtalk_stream.CallbackHandler.TOPIC_CARD_CALLBACK, card_handler)
        return client

    async def start(self) -> None:
        if not self.enabled or self._task:
            return

        self._stop_requested = False
        self._client = self._build_client()
        self._task = asyncio.create_task(self._run_forever())
        logger.info("DingTalk bot Stream connection started")

    async def stop(self) -> None:
        self._stop_requested = True
        if self._client and getattr(self._client, "websocket", None):
            with suppress(Exception):
                await self._client.websocket.close()

        task = self._task
        self._task = None
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self._client = None

    async def _run_forever(self) -> None:
        assert self._client is not None

        while not self._stop_requested:
            keepalive_task: Optional[asyncio.Task[Any]] = None
            try:
                connection = await asyncio.to_thread(self._client.open_connection)
                if not connection:
                    logger.error("DingTalk bot failed to open Stream connection")
                    await asyncio.sleep(10)
                    continue

                logger.info("DingTalk bot Stream endpoint is %s", connection.get("endpoint"))
                uri = f'{connection["endpoint"]}?ticket={quote_plus(connection["ticket"])}'
                async with websockets.connect(uri) as websocket:
                    self._client.websocket = websocket
                    keepalive_task = asyncio.create_task(self._client.keepalive(websocket))
                    async for raw_message in websocket:
                        if self._stop_requested:
                            break
                        json_message = json.loads(raw_message)
                        asyncio.create_task(self._client.background_task(json_message))
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("DingTalk bot Stream connection failed, will retry")
                await asyncio.sleep(5)
            finally:
                if keepalive_task:
                    keepalive_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await keepalive_task
