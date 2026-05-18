from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional


BASE_DIR = Path(__file__).resolve().parents[3]
DEFAULT_MANDAYS_PATH = BASE_DIR / "结构化上下文" / "三体系不同风险等级和人数规模人日表.json"


SYSTEM_NAMES = {
    "Q": "质量管理体系",
    "E": "环境管理体系",
    "H": "职业健康安全管理体系",
}

AUDIT_TYPE_LABELS = {
    "initial": "初审",
    "super": "监督审核",
    "re": "再认证",
}

RISK_LABELS = {
    "L1": "一级（高风险）",
    "L2": "二级",
    "L3": "三级",
}


class PricingCalculator:
    """Pure rule-based pricing calculator.

    The formulas mirror 工程代码/核价计算引擎/人日表报价计算器.html.
    No AI or network calls are allowed in this class.
    """

    CERT_FEES = {
        "single": {"initial": 1500, "super": 1500, "re": 1500},
        "double": {"initial": 3000, "super": 3000, "re": 3000},
        "qeh_l2": {"initial": 3000, "super": 1500, "re": 3000},
        "triple": {"initial": 4500, "super": 4500, "re": 4500},
    }

    def __init__(self, mandays_path: Optional[Path] = None) -> None:
        self.mandays_path = Path(mandays_path) if mandays_path else DEFAULT_MANDAYS_PATH
        self.base_days: Dict[str, Dict[str, Dict[str, float]]] = self._load_base_days(self.mandays_path)
        self.range_defs = self._build_range_defs(self.base_days["Q"])

    def _load_base_days(self, path: Path) -> Dict[str, Dict[str, Dict[str, float]]]:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        for system in ("Q", "E", "H"):
            if system not in data:
                raise ValueError(f"基础人日表缺少体系: {system}")
        return data

    def _build_range_defs(self, q_days: Mapping[str, Mapping[str, float]]) -> List[Dict[str, Any]]:
        range_defs = []
        for label in q_days.keys():
            if label.startswith("≤"):
                max_count = int(label[1:])
            else:
                max_count = int(label.split("-")[1])
            range_defs.append({"label": label, "max": max_count})
        return range_defs

    def get_employee_tier(self, emp_count: int) -> str:
        if emp_count < 1:
            raise ValueError("认证有效人员数量必须大于等于 1")

        for range_def in self.range_defs:
            if emp_count <= range_def["max"]:
                return range_def["label"]

        max_supported = self.range_defs[-1]["max"]
        raise ValueError(f"当前人日规则支持最多 {max_supported} 人")

    def round_manday(self, x: float) -> float:
        whole = math.floor(x)
        fraction = x - whole
        if fraction >= 0.8 - 1e-9:
            return float(whole + 1)
        if fraction >= 0.3 - 1e-9:
            return whole + 0.5
        return float(whole)

    def calc_single_system(self, system: str, emp: int, risk: str, audit_type: str = "initial") -> Dict[str, Any]:
        self._validate_system(system)
        self._validate_risk(risk)
        self._validate_audit_type(audit_type)

        tier = self.get_employee_tier(emp)
        base_manday = float(self.base_days[system][tier][risk])
        factor = 0.64 if system != "Q" and risk == "L1" else 0.56
        initial_manday = self.round_manday(base_manday * factor)
        supervision_manday = self._stage_manday(initial_manday, "super")
        recert_manday = self._stage_manday(initial_manday, "re")
        selected_manday = self._stage_manday(initial_manday, audit_type)

        return {
            "system": system,
            "risk": risk,
            "employee_tier": tier,
            "base_manday": base_manday,
            "factor": factor,
            "manday_initial": initial_manday,
            "manday_supervision": supervision_manday,
            "manday_recert": recert_manday,
            "selected_manday": selected_manday,
        }

    def calc_price(self, systems: List[str], emp: int, risks: Mapping[str, str], audit_type: str) -> Dict[str, Any]:
        normalized_systems = self._normalize_systems(systems)
        self._validate_audit_type(audit_type)
        tier = self.get_employee_tier(emp)

        single_results = []
        for system in normalized_systems:
            risk = risks.get(system)
            if risk is None:
                raise ValueError(f"缺少 {system} 体系风险等级")
            single_results.append(self.calc_single_system(system, emp, risk, "initial"))

        system_initial_mandays = {
            item["system"]: item["manday_initial"]
            for item in single_results
        }
        subtotal = sum(system_initial_mandays.values())
        final_initial_manday = self.round_manday(subtotal * 0.8) if len(normalized_systems) > 1 else subtotal
        stage_manday = self._stage_manday(final_initial_manday, audit_type)

        audit_fee = int(stage_manday * 700)
        cert_fee = self._cert_fee(normalized_systems, risks, audit_type)
        price_low = audit_fee + cert_fee
        price_high = price_low + 700

        breakdown = self._build_breakdown(normalized_systems, single_results, final_initial_manday, stage_manday, audit_fee, cert_fee)

        return {
            "mandays": {
                **system_initial_mandays,
                "subtotal": subtotal,
                "final": final_initial_manday,
            },
            "audit_fee": audit_fee,
            "cert_fee": cert_fee,
            "price_low": price_low,
            "price_high": price_high,
            "stage_manday": stage_manday,
            "price_upper_delta": 700,
            "breakdown": breakdown,
            "audit_type": audit_type,
            "audit_type_label": AUDIT_TYPE_LABELS[audit_type],
            "systems": normalized_systems,
            "employee_count": emp,
            "employee_tier": tier,
            "risks": {system: risks[system] for system in normalized_systems},
        }

    def get_options(self) -> Dict[str, Any]:
        return {
            "systems": [
                {"value": system, "label": label}
                for system, label in SYSTEM_NAMES.items()
            ],
            "risks": [
                {"value": risk, "label": label}
                for risk, label in RISK_LABELS.items()
            ],
            "audit_types": [
                {"value": audit_type, "label": label}
                for audit_type, label in AUDIT_TYPE_LABELS.items()
            ],
            "employee_tiers": self.range_defs,
            "max_employee_count": self.range_defs[-1]["max"],
            "cert_fee_rules": self.CERT_FEES,
        }

    def _stage_manday(self, initial_manday: float, audit_type: str) -> float:
        self._validate_audit_type(audit_type)
        if audit_type == "initial":
            return initial_manday
        if audit_type == "super":
            return max(1.0, self.round_manday(initial_manday / 3))
        return max(1.0, self.round_manday(initial_manday * 2 / 3))

    def _cert_fee(self, systems: List[str], risks: Mapping[str, str], audit_type: str) -> int:
        if len(systems) == 1:
            fee_key = "single"
        elif len(systems) == 3:
            fee_key = "triple"
        elif set(systems) == {"Q", "E"} or set(systems) == {"Q", "H"}:
            other_system = "E" if "E" in systems else "H"
            fee_key = "qeh_l2" if risks[other_system] == "L2" else "double"
        elif set(systems) == {"E", "H"}:
            fee_key = "double"
        else:
            raise ValueError(f"不支持的体系组合: {systems}")

        return self.CERT_FEES[fee_key][audit_type]

    def _build_breakdown(
        self,
        systems: List[str],
        single_results: List[Dict[str, Any]],
        final_initial_manday: float,
        stage_manday: float,
        audit_fee: int,
        cert_fee: int,
    ) -> List[Dict[str, Any]]:
        if len(systems) == 1:
            system = systems[0]
            return [
                {
                    "item": f"{system} {SYSTEM_NAMES[system]}审核费",
                    "manday": stage_manday,
                    "amount": audit_fee,
                },
                {
                    "item": "证书管理费（单体系）",
                    "manday": None,
                    "amount": cert_fee,
                },
            ]

        breakdown = []
        ratio = stage_manday / final_initial_manday if final_initial_manday else 0
        for item in single_results:
            system = item["system"]
            manday = self.round_manday(item["manday_initial"] * 0.8 * ratio)
            breakdown.append(
                {
                    "item": f"{system} {SYSTEM_NAMES[system]}审核费",
                    "manday": manday,
                    "amount": int(manday * 700),
                }
            )

        allocated = sum(row["amount"] for row in breakdown)
        if breakdown and allocated != audit_fee:
            breakdown[-1]["amount"] += audit_fee - allocated
            breakdown[-1]["manday"] = breakdown[-1]["amount"] / 700

        breakdown.append(
            {
                "item": f"证书管理费（{len(systems)}体系）",
                "manday": None,
                "amount": cert_fee,
            }
        )
        return breakdown

    def _normalize_systems(self, systems: List[str]) -> List[str]:
        if not systems:
            raise ValueError("至少需要选择一个认证体系")

        normalized = []
        for system in systems:
            upper = system.upper()
            self._validate_system(upper)
            if upper not in normalized:
                normalized.append(upper)

        return sorted(normalized, key={"Q": 0, "E": 1, "H": 2}.get)

    def _validate_system(self, system: str) -> None:
        if system not in ("Q", "E", "H"):
            raise ValueError(f"不支持的体系: {system}")

    def _validate_risk(self, risk: str) -> None:
        if risk not in ("L1", "L2", "L3"):
            raise ValueError(f"不支持的风险等级: {risk}")

    def _validate_audit_type(self, audit_type: str) -> None:
        if audit_type not in AUDIT_TYPE_LABELS:
            raise ValueError(f"不支持的审核阶段: {audit_type}")
