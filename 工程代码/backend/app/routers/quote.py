from fastapi import APIRouter, HTTPException

from app.models.schemas import QuoteCalculateRequest
from app.services.calculator import PricingCalculator


router = APIRouter(prefix="/api/quote", tags=["quote"])
calculator = PricingCalculator()


@router.get("/options")
def get_quote_options():
    return calculator.get_options()


@router.post("/calculate")
def calculate_quote(payload: QuoteCalculateRequest):
    try:
        return calculator.calc_price(
            systems=payload.systems,
            emp=payload.emp,
            risks=payload.risks,
            audit_type=payload.audit_type,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
