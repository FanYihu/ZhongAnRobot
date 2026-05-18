from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_quote_calculate_ouguang():
    response = client.post(
        "/api/quote/calculate",
        json={
            "systems": ["Q", "E", "H"],
            "emp": 24,
            "risks": {"Q": "L2", "E": "L2", "H": "L2"},
            "audit_type": "initial",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["price_low"] == 8000
    assert data["price_high"] == 8700


def test_quote_options():
    response = client.get("/api/quote/options")

    assert response.status_code == 200
    data = response.json()
    assert data["max_employee_count"] == 10700
    assert data["employee_tiers"][0]["label"] == "≤15"
    assert data["employee_tiers"][-1]["label"] == "8501-10700"
    assert data["cert_fee_rules"]["qeh_l2"]["super"] == 1500


def test_quote_calculate_validation_error():
    response = client.post(
        "/api/quote/calculate",
        json={
            "systems": ["Q"],
            "emp": 10701,
            "risks": {"Q": "L2"},
            "audit_type": "initial",
        },
    )

    assert response.status_code == 400
    assert "最多 10700 人" in response.json()["detail"]
