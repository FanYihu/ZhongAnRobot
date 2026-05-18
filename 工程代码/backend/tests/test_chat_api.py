from app.services.chat_engine import ChatEngine


class FakeContextDeepSeekClient:
    enabled = True

    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools=None, tool_choice="auto"):
        self.calls += 1
        if tools:
            latest_user = next(msg["content"] for msg in reversed(messages) if msg["role"] == "user")
            if "焊接材料" in latest_user:
                arguments = {
                    "assistant_message": "请问认证有效人员有多少？",
                    "quote_context_patch": {
                        "business": "焊接材料生产",
                        "industry": "其他未另分类的金属制品的制造",
                        "industry_code": "17.12.05",
                        "systems": ["Q", "E", "H"],
                        "risks": {"Q": "L2", "E": "L2", "H": "L2"},
                        "confidence": "high",
                        "reason": "焊接材料生产属于金属制品制造",
                    },
                }
            elif "24人" in latest_user:
                arguments = {
                    "assistant_message": "请问是初审、监督审核，还是再认证？",
                    "quote_context_patch": {"emp_count": 24},
                }
            else:
                arguments = {
                    "assistant_message": "我开始测算报价。",
                    "quote_context_patch": {"audit_type": "initial"},
                }
            return {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_state",
                                    "type": "function",
                                    "function": {
                                        "name": "update_quote_context",
                                        "arguments": __import__("json").dumps(arguments, ensure_ascii=False),
                                    },
                                }
                            ],
                        }
                    }
                ]
            }

        return {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "按您提供的信息测算，报价区间为 ¥8,000 - ¥8,700。",
                    }
                }
            ]
        }


def test_quote_context_updates_and_quotes():
    engine = ChatEngine(deepseek_client=FakeContextDeepSeekClient())

    first = engine.handle_message("我们做焊接材料生产，想做QEH三体系")
    assert first["quote_context"]["business"] == "焊接材料生产"
    assert first["quote_context"]["systems"] == ["Q", "E", "H"]
    assert first["quote_context"]["emp_count"] is None
    assert first["quote_ready"] is False

    second = engine.handle_message("24人", first["session_id"])
    assert second["quote_context"]["emp_count"] == 24
    assert second["quote_context"]["audit_type"] is None
    assert second["quote_ready"] is False

    third = engine.handle_message("初审", first["session_id"])
    assert third["quote_context"]["audit_type"] == "initial"
    assert third["quote_ready"] is True
    assert third["quote"]["price_low"] == 8000
    assert third["quote"]["price_high"] == 8700
    assert "8,000" in third["message"]


class LowConfidenceDeepSeekClient:
    enabled = True

    def chat(self, messages, tools=None, tool_choice="auto"):
        return {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_state",
                                "type": "function",
                                "function": {
                                    "name": "update_quote_context",
                                    "arguments": (
                                        '{"assistant_message":"请问是生产制造还是贸易销售？",'
                                        '"quote_context_patch":{"business":"焊接材料","confidence":"low"}}'
                                    ),
                                },
                            }
                        ],
                    }
                }
            ]
        }


def test_low_confidence_keeps_asking():
    engine = ChatEngine(deepseek_client=LowConfidenceDeepSeekClient())

    data = engine.handle_message("我们做焊接材料")

    assert data["quote_context"]["business"] == "焊接材料"
    assert data["quote_context"]["confidence"] == "low"
    assert data["quote_ready"] is False
    assert "生产制造" in data["message"]


class DisabledDeepSeekClient:
    enabled = False


def test_chat_requires_deepseek_api_key():
    engine = ChatEngine(deepseek_client=DisabledDeepSeekClient())

    try:
        engine.handle_message("24人，QEH三体系，L2，初审")
    except RuntimeError as exc:
        assert "DEEPSEEK_API_KEY" in str(exc)
    else:
        raise AssertionError("Expected RuntimeError")
