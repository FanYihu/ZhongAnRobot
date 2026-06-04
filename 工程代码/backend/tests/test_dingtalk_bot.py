import asyncio

from dingtalk_stream import CardCallbackMessage

from app.services.dingtalk_bot import DingTalkQuoteBotHandler


class FakeChatEngine:
    def __init__(self):
        self.calls = []
        self.reset_calls = []
        self.next_message = None
        self.next_quote_context = {}
        self.next_quote_ready = False
        self.next_pending_quote_confirmation = False
        self.has_quote = False

    def handle_message(self, message, session_id=None):
        self.calls.append((message, session_id))
        if self.next_quote_ready:
            self.has_quote = True
        return {
            "session_id": session_id,
            "message": self.next_message or f"已收到：{message}",
            "quote_context": self.next_quote_context,
            "quote_ready": self.next_quote_ready,
            "quote": {"price_low": 1, "price_high": 2} if self.next_quote_ready else None,
            "pending_quote_confirmation": self.next_pending_quote_confirmation,
        }

    async def handle_message_stream(self, message, session_id=None, on_chunk=None):
        self.calls.append((message, session_id))
        final_message = self.next_message or f"已收到：{message}"
        if self.next_quote_ready:
            self.has_quote = True
        if on_chunk:
            await on_chunk(final_message)
        return {
            "session_id": session_id,
            "message": final_message,
            "quote_context": self.next_quote_context,
            "quote_ready": self.next_quote_ready,
            "quote": {"price_low": 1, "price_high": 2} if self.next_quote_ready else None,
            "pending_quote_confirmation": self.next_pending_quote_confirmation,
        }

    def reset_session(self, session_id=None):
        self.reset_calls.append(session_id)
        self.has_quote = False
        return {
            "session_id": session_id,
            "message": "会话已重置，请提供企业认证信息。",
            "quote_context": {},
            "quote_ready": False,
            "quote": None,
            "pending_quote_confirmation": False,
        }

    def is_redundant_after_quote(self, message, session_id=None):
        normalized = "".join(message.split()).lower()
        return self.has_quote and normalized in {"没有特殊情况", "确认", "好的", "ok"}


class RecordingDingTalkHandler(DingTalkQuoteBotHandler):
    def __init__(self, chat_engine):
        super().__init__(chat_engine)
        self.cards = []
        self.replies = []

    def reply_markdown_card(self, markdown, incoming_message, title="", logo="", at_sender=False, at_all=False):
        card = RecordingMarkdownCard(incoming_message.conversation_id, title, markdown, [])
        self.cards.append(card)
        return card

    def reply_markdown_button(self, incoming_message, markdown, button_list, tips="", title="", logo=""):
        card = RecordingMarkdownCard(incoming_message.conversation_id, title, markdown, button_list)
        self.cards.append(card)
        return card

    def reply_text(self, text, incoming_message):
        self.replies.append((incoming_message.conversation_id, text))
        return {"ok": True}


class RecordingMarkdownCard:
    next_id = 1

    def __init__(self, conversation_id, title, markdown, buttons):
        self.conversation_id = conversation_id
        self.title = title
        self.markdown = markdown
        self.buttons = buttons
        self.card_instance_id = f"card_{RecordingMarkdownCard.next_id}"
        RecordingMarkdownCard.next_id += 1


class Callback:
    next_message_id = 1

    def __init__(self, text, message_id=None, sender_id="sender_123", conversation_id="conversation_123"):
        if message_id is None:
            message_id = f"message_{Callback.next_message_id}"
            Callback.next_message_id += 1
        self.data = {
            "msgtype": "text",
            "text": {"content": text},
            "conversationId": conversation_id,
            "senderId": sender_id,
            "senderStaffId": "staff_123",
            "messageId": message_id,
            "sessionWebhook": "https://example.com/webhook",
        }


def test_dingtalk_bot_uses_chat_engine_and_conversation_id():
    chat_engine = FakeChatEngine()
    chat_engine.next_message = "已收到"
    handler = RecordingDingTalkHandler(chat_engine)

    status, message = asyncio.run(handler.process(Callback("24人，QEH三体系，L2，初审")))

    assert status == 200
    assert message == "OK"
    assert chat_engine.calls == [("24人，QEH三体系，L2，初审", "conversation_123:sender_123")]
    assert handler.replies == []
    assert len(handler.cards) == 1
    card = handler.cards[0]
    assert card.conversation_id == "conversation_123"
    assert card.title == "中安 AI 报价助手"
    assert card.markdown == "已收到"
    assert card.buttons == []


def test_dingtalk_bot_separates_senders_in_same_group():
    chat_engine = FakeChatEngine()
    handler = RecordingDingTalkHandler(chat_engine)

    asyncio.run(handler.process(Callback("A用户报价", sender_id="sender_a")))
    asyncio.run(handler.process(Callback("B用户报价", sender_id="sender_b")))

    assert chat_engine.calls == [
        ("A用户报价", "conversation_123:sender_a"),
        ("B用户报价", "conversation_123:sender_b"),
    ]


def test_dingtalk_bot_end_session_command_resets_current_conversation():
    chat_engine = FakeChatEngine()
    handler = RecordingDingTalkHandler(chat_engine)

    status, message = asyncio.run(handler.process(Callback("结束对话")))

    assert status == 200
    assert message == "OK"
    assert chat_engine.calls == []
    assert chat_engine.reset_calls == ["conversation_123:sender_123"]
    assert handler.replies == []
    assert len(handler.cards) == 1
    card = handler.cards[0]
    assert card.conversation_id == "conversation_123"
    assert card.markdown == "会话已重置，请提供企业认证信息。"
    assert card.buttons == []


def test_dingtalk_bot_does_not_add_system_selection_buttons_before_quote():
    chat_engine = FakeChatEngine()
    chat_engine.next_message = "请问计划认证 Q、E、H 哪些体系？"
    chat_engine.next_quote_context = {"systems": []}
    handler = RecordingDingTalkHandler(chat_engine)

    status, message = asyncio.run(handler.process(Callback("汽车销售，50人")))

    assert status == 200
    assert message == "OK"
    buttons = handler.cards[0].buttons
    assert buttons == []


def test_dingtalk_bot_does_not_add_quote_confirmation_buttons():
    chat_engine = FakeChatEngine()
    chat_engine.next_message = "如果以上信息无误，请回复「确认」或「生成报价」，我再为您生成正式报价。"
    chat_engine.next_quote_context = {"systems": ["Q"]}
    chat_engine.next_pending_quote_confirmation = True
    handler = RecordingDingTalkHandler(chat_engine)

    status, message = asyncio.run(handler.process(Callback("初审")))

    assert status == 200
    assert message == "OK"
    buttons = handler.cards[0].buttons
    assert buttons == []


def test_dingtalk_bot_adds_only_restart_button_after_final_quote():
    chat_engine = FakeChatEngine()
    chat_engine.next_message = "感谢您的确认，报价已生成。如需重新生成报价请告诉我。"
    chat_engine.next_quote_context = {"systems": ["Q"]}
    chat_engine.next_quote_ready = True
    chat_engine.next_pending_quote_confirmation = False
    handler = RecordingDingTalkHandler(chat_engine)

    status, message = asyncio.run(handler.process(Callback("确认")))

    assert status == 200
    assert message == "OK"
    buttons = handler.cards[0].buttons
    assert [button["text"] for button in buttons] == ["重新开始报价"]


def test_dingtalk_card_callback_restarts_quote():
    chat_engine = FakeChatEngine()
    chat_engine.next_message = "报价已生成"
    chat_engine.next_quote_ready = True
    handler = RecordingDingTalkHandler(chat_engine)

    asyncio.run(handler.process(Callback("焊接材料生产，24人，QEH，初审，没有特殊情况")))
    first_card_id = handler.cards[0].card_instance_id

    callback = CardCallbackMessage()
    callback.card_instance_id = first_card_id
    callback.content = {"actionIds": ["za_quote_restart"]}

    status, message = asyncio.run(handler.process_card_callback(callback))

    assert status == 200
    assert message == "OK"
    assert chat_engine.reset_calls == ["conversation_123:sender_123"]
    assert len(handler.cards) == 2


def test_dingtalk_bot_ignores_duplicate_message_id():
    chat_engine = FakeChatEngine()
    handler = RecordingDingTalkHandler(chat_engine)
    callback = Callback("汽车销售，50人，Q，初审", message_id="same_message")

    assert asyncio.run(handler.process(callback)) == (200, "OK")
    assert asyncio.run(handler.process(callback)) == (200, "ignored")

    assert chat_engine.calls == [("汽车销售，50人，Q，初审", "conversation_123:sender_123")]
    assert len(handler.cards) == 1


def test_dingtalk_bot_ignores_redundant_confirmation_after_quote():
    chat_engine = FakeChatEngine()
    chat_engine.next_message = "报价已生成"
    chat_engine.next_quote_ready = True
    handler = RecordingDingTalkHandler(chat_engine)

    assert asyncio.run(handler.process(Callback("汽车销售，50人，Q，初审，没有特殊情况"))) == (200, "OK")
    assert asyncio.run(handler.process(Callback("没有特殊情况"))) == (200, "ignored")

    assert chat_engine.calls == [("汽车销售，50人，Q，初审，没有特殊情况", "conversation_123:sender_123")]
    assert len(handler.cards) == 1
