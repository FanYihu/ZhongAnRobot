from __future__ import annotations

import json
import uuid
from typing import Any, Dict, Optional

from app.services.calculator import PricingCalculator
from app.services.deepseek_client import DeepSeekClient
from app.services.knowledge_prompt import build_system_prompt, load_industry_context


class ChatEngine:
    """Stateful DeepSeek chat engine using quote_context only."""

    def __init__(
        self,
        calculator: Optional[PricingCalculator] = None,
        deepseek_client: Optional[DeepSeekClient] = None,
    ) -> None:
        self.calculator = calculator or PricingCalculator()
        self.deepseek_client = deepseek_client or DeepSeekClient()
        self.system_prompt = build_system_prompt(load_industry_context())
        self.sessions: Dict[str, Dict[str, Any]] = {}

    def handle_message(self, message: str, session_id: Optional[str] = None) -> Dict[str, Any]:
        if not self.deepseek_client.enabled:
            raise RuntimeError("DEEPSEEK_API_KEY 未配置，聊天助手必须使用 DeepSeek API")

        session = self._get_or_create_session(session_id)
        session["history"].append({"role": "user", "content": message})

        state_update = self._ask_deepseek_for_state_update(session)
        self._apply_state_update(session, state_update)

        if self._quote_ready(session["quote_context"]):
            quote = self.calculator.calc_price(
                systems=session["quote_context"]["systems"],
                emp=session["quote_context"]["emp_count"],
                risks=session["quote_context"]["risks"],
                audit_type=session["quote_context"]["audit_type"],
            )
            session["quote"] = quote
            reply = self._ask_deepseek_to_present_quote(session, quote)
        else:
            quote = None
            reply = state_update.get("assistant_message") or self._fallback_question(session["quote_context"])

        session["history"].append({"role": "assistant", "content": reply})
        return self._response(session, reply, quote)

    def get_session(self, session_id: Optional[str] = None) -> Dict[str, Any]:
        session = self._get_or_create_session(session_id)
        message = session["history"][-1]["content"] if session["history"] else ""
        return self._response(session, message, session.get("quote"))

    def reset_session(self, session_id: Optional[str] = None) -> Dict[str, Any]:
        if session_id and session_id in self.sessions:
            del self.sessions[session_id]
        session = self._get_or_create_session(None)
        return self._response(session, "会话已重置，请提供企业认证信息。", None)

    def _ask_deepseek_for_state_update(self, session: Dict[str, Any]) -> Dict[str, Any]:
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "system", "content": self._state_prompt(session)},
            *session["history"],
        ]
        result = self.deepseek_client.chat(
            messages=messages,
            tools=[self._state_update_tool_schema()],
            tool_choice={"type": "function", "function": {"name": "update_quote_context"}},
        )
        assistant_message = result["choices"][0]["message"]
        tool_calls = assistant_message.get("tool_calls") or []
        if not tool_calls:
            return {"assistant_message": assistant_message.get("content") or ""}

        arguments = tool_calls[0]["function"].get("arguments") or "{}"
        return json.loads(arguments)

    def _ask_deepseek_to_present_quote(self, session: Dict[str, Any], quote: Dict[str, Any]) -> str:
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "system", "content": self._state_prompt(session)},
            *session["history"],
            {
                "role": "system",
                "content": (
                    "报价工具已由后端执行。请基于以下 JSON 用客户能理解的话说明报价。"
                    "语气要缓和、详细、自然，像一位专业顾问在解释报价。"
                    "不要重新计算，不要更改数字，不要要求客户确认风险等级。\n"
                    + json.dumps(quote, ensure_ascii=False)
                ),
            },
        ]
        result = self.deepseek_client.chat(messages=messages)
        return result["choices"][0]["message"].get("content") or self._quote_reply(quote)

    def _state_prompt(self, session: Dict[str, Any]) -> str:
        state = {
            "quote_context": session["quote_context"],
            "missing_fields": self._missing_fields(session["quote_context"]),
        }
        return (
            "【当前会话状态】\n"
            + json.dumps(state, ensure_ascii=False, indent=2)
            + "\n\n请根据最新用户消息更新 quote_context_patch，并给出下一句面向客户的回复。"
            + "已收集字段不要重复询问；缺失字段优先补齐；行业不明确时追问业务细节。"
            + "如果信息足够可以开始测算报价，就在 assistant_message 里明确说明。"
        )

    def _state_update_tool_schema(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": "update_quote_context",
                "description": "抽取本轮对话中已确认的信息，返回 quote_context 增量和下一句客户回复。不要计算报价。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "assistant_message": {
                            "type": "string",
                            "description": "面向客户的下一句回复。信息不足时只问一个主要问题；信息齐全时说明正在测算。",
                        },
                        "quote_context_patch": {
                            "type": "object",
                            "properties": {
                                "company": {"type": ["string", "null"]},
                                "business": {"type": ["string", "null"]},
                                "industry": {"type": ["string", "null"]},
                                "industry_code": {"type": ["string", "null"]},
                                "emp_count": {"type": ["integer", "null"], "minimum": 1, "maximum": 10700},
                                "systems": {
                                    "type": "array",
                                    "items": {"type": "string", "enum": ["Q", "E", "H"]},
                                },
                                "audit_type": {"type": ["string", "null"], "enum": ["initial", "super", "re", None]},
                                "risks": {
                                    "type": "object",
                                    "properties": {
                                        "Q": {"type": "string", "enum": ["L1", "L2", "L3"]},
                                        "E": {"type": "string", "enum": ["L1", "L2", "L3"]},
                                        "H": {"type": "string", "enum": ["L1", "L2", "L3"]},
                                    },
                                    "additionalProperties": False,
                                },
                                "confidence": {"type": ["string", "null"], "enum": ["high", "low", None]},
                                "reason": {"type": ["string", "null"]},
                            },
                            "additionalProperties": False,
                        },
                    },
                    "required": ["assistant_message", "quote_context_patch"],
                    "additionalProperties": False,
                },
            },
        }

    def _apply_state_update(self, session: Dict[str, Any], state_update: Dict[str, Any]) -> None:
        patch = state_update.get("quote_context_patch") or {}
        if isinstance(patch, str):
            patch = json.loads(patch)
        context = session["quote_context"]

        for key in ("company", "business", "industry", "industry_code", "audit_type", "confidence", "reason"):
            if key in patch and patch[key]:
                context[key] = patch[key]

        if patch.get("emp_count"):
            context["emp_count"] = patch["emp_count"]

        if "systems" in patch and patch["systems"]:
            context["systems"] = self._normalize_systems(patch["systems"])

        if "risks" in patch and patch["risks"]:
            risks = context.setdefault("risks", {})
            for system, risk in patch["risks"].items():
                if risk:
                    risks[system] = risk

    def _quote_ready(self, quote_context: Dict[str, Any]) -> bool:
        systems = quote_context.get("systems") or []
        risks = quote_context.get("risks") or {}
        return bool(
            quote_context.get("emp_count")
            and systems
            and quote_context.get("audit_type")
            and all(risks.get(system) for system in systems)
        )

    def _missing_fields(self, quote_context: Dict[str, Any]) -> list[str]:
        missing = []
        if not quote_context.get("business") and not quote_context.get("industry"):
            missing.append("business")
        systems = quote_context.get("systems") or []
        risks = quote_context.get("risks") or {}
        if not systems or not all(risks.get(system) for system in systems):
            missing.append("industry_risks")
        if not quote_context.get("emp_count"):
            missing.append("emp_count")
        if not systems:
            missing.append("systems")
        if not quote_context.get("audit_type"):
            missing.append("audit_type")
        return missing

    def _fallback_question(self, quote_context: Dict[str, Any]) -> str:
        if not quote_context.get("business") and not quote_context.get("industry"):
            return "请先告诉我企业主要产品、服务或业务模式。"
        if not quote_context.get("emp_count"):
            return "请问认证有效人员有多少？"
        if not quote_context.get("systems"):
            return "请问计划认证 Q、E、H 哪些体系？"
        if not quote_context.get("audit_type"):
            return "请问是初审、监督审核，还是再认证？"
        return "请继续补充企业认证信息。"

    def _normalize_systems(self, systems: List[str]) -> List[str]:
        normalized = []
        for system in systems:
            upper = system.upper()
            if upper in ("Q", "E", "H") and upper not in normalized:
                normalized.append(upper)
        return sorted(normalized, key={"Q": 0, "E": 1, "H": 2}.get)

    def _get_or_create_session(self, session_id: Optional[str]) -> Dict[str, Any]:
        if session_id and session_id in self.sessions:
            return self.sessions[session_id]

        new_id = session_id or uuid.uuid4().hex
        session = {
            "session_id": new_id,
            "quote_context": {
                "company": None,
                "business": None,
                "industry": None,
                "industry_code": None,
                "emp_count": None,
                "systems": [],
                "audit_type": None,
                "risks": {},
                "confidence": None,
                "reason": None,
            },
            "history": [],
            "quote": None,
        }
        self.sessions[new_id] = session
        return session

    def _quote_reply(self, quote: Dict[str, Any]) -> str:
        systems = "+".join(quote["systems"])
        mandays = quote.get("mandays") or {}
        breakdown = quote.get("breakdown") or []
        breakdown_text = "；".join(
            f"{item['item']} {item['amount']}元"
            for item in breakdown
            if item.get("item") and item.get("amount") is not None
        )
        manday_text = ", ".join(
            f"{key.upper()} {value} 人日"
            for key, value in mandays.items()
            if key in {"Q", "E", "H"} and value is not None
        )
        parts = [
            f"我先按{quote['audit_type_label']}来给您测算。",
            f"这次涉及 {systems} 三个体系，按当前人数档位 {quote['employee_tier']} 计算。",
        ]
        if manday_text:
            parts.append(f"对应的人日数大致是：{manday_text}。")
        if breakdown_text:
            parts.append(f"费用构成上，主要包括 {breakdown_text}。")
        parts.append(
            f"综合下来，当前报价区间是 ¥{quote['price_low']:,} - ¥{quote['price_high']:,}。"
        )
        parts.append("其中人日数可以理解为审核投入的工作量，通常会影响审核费的计算。")
        parts.append("如果您愿意，我也可以继续把这份报价拆成更细的明细给您看。")
        return "".join(parts)

    def _response(self, session: Dict[str, Any], message: str, quote: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "session_id": session["session_id"],
            "message": message,
            "quote_context": session["quote_context"],
            "quote_ready": quote is not None,
            "quote": quote,
        }
