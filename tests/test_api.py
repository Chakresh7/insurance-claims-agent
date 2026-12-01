import pytest

from claim_agent import extraction
from claim_agent.extraction import ExtractionResult
from claim_agent.pipeline import AssessmentRun
from schemas.claim import ClaimAssessment
from storage.object_store import StorageError
from tests.conftest import make_pdf


class FakeStorage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self.fail_put = False

    async def put(self, key: str, content: bytes) -> None:
        if self.fail_put:
            raise StorageError("object storage unreachable")
        self.files[key] = content

    async def delete(self, key: str) -> None:
        self.deleted.append(key)
        self.files.pop(key, None)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Never reach Neon Object Storage or the model in these tests."""
    storage = FakeStorage()

    async def fake_extraction(document_type: str, text: str) -> ExtractionResult:
        return ExtractionResult(
            status="extracted",
            data={"service_start_date": "2026-11-01", "amount": "40000"}
            if document_type == "hospital_bill"
            else {"admission_date": "2026-11-01"},
            error=None,
        )

    monkeypatch.setattr("api.app.put_pdf", storage.put)
    monkeypatch.setattr("api.app.delete_pdf", storage.delete)
    monkeypatch.setattr("api.app.run_extraction", fake_extraction)
    return storage


def new_claim(claim_id: str, **overrides) -> dict:
    body = {
        "claim_id": claim_id,
        "customer_id": "CUST-3001",
        "policy_number": "POL-10042",
        "claim_type": "hospitalization",
        "claim_amount": "40000.00",
        "hospital_id": "HOSP-99",
        "admission_date": "2026-11-01",
    }
    body.update(overrides)
    return body


def upload(client, claim_id, document_type, pdf=None, filename="doc.pdf"):
    files = {
        "file": (filename, pdf if pdf is not None else make_pdf(), "application/pdf")
    }
    return client.post(
        f"/claims/{claim_id}/documents",
        data={"document_type": document_type},
        files=files,
    )


def test_create_and_get_claim(client):
    response = client.post("/claims", json=new_claim("CLM-T-001"))
    assert response.status_code == 201
    assert response.json()["documents"] == []

    fetched = client.get("/claims/CLM-T-001")
    assert fetched.status_code == 200
    assert fetched.json()["policy_number"] == "POL-10042"


def test_duplicate_claim_is_rejected(client):
    client.post("/claims", json=new_claim("CLM-T-002"))
    response = client.post("/claims", json=new_claim("CLM-T-002"))
    assert response.status_code == 409


def test_unknown_policy_is_rejected(client):
    response = client.post(
        "/claims", json=new_claim("CLM-T-003", policy_number="POL-NOPE")
    )
    assert response.status_code == 422


def test_non_positive_amount_is_rejected(client):
    response = client.post("/claims", json=new_claim("CLM-T-004", claim_amount="0"))
    assert response.status_code == 422


def test_missing_claim_returns_404(client):
    assert client.get("/claims/CLM-NONE").status_code == 404
    assert upload(client, "CLM-NONE", "hospital_bill").status_code == 404


def test_upload_extracts_fields_and_stores_file(client, offline):
    client.post("/claims", json=new_claim("CLM-T-010"))
    response = upload(client, "CLM-T-010", "hospital_bill")

    assert response.status_code == 201
    body = response.json()
    assert body["extraction_status"] == "extracted"
    assert body["extraction_error"] is None
    assert body["extracted_data"]["service_start_date"] == "2026-11-01"
    assert len(offline.files) == 1
    assert next(iter(offline.files)).startswith("claims/CLM-T-010/hospital_bill/")


def test_failed_extraction_keeps_upload_and_records_error(client, monkeypatch):
    async def failing(document_type, text):
        return ExtractionResult(
            status="extraction_failed",
            data=None,
            error="Could not extract fields: service_start_date missing",
        )

    monkeypatch.setattr("api.app.run_extraction", failing)
    client.post("/claims", json=new_claim("CLM-T-011"))
    response = upload(client, "CLM-T-011", "hospital_bill")

    assert response.status_code == 201
    assert response.json()["extraction_status"] == "extraction_failed"
    assert "service_start_date missing" in response.json()["extraction_error"]
    assert response.json()["extracted_data"] is None


def test_blank_pdf_is_flagged_for_ocr(client, monkeypatch):
    monkeypatch.setattr("api.app.run_extraction", extraction.run_extraction)
    client.post("/claims", json=new_claim("CLM-T-012"))
    response = upload(client, "CLM-T-012", "hospital_bill", pdf=make_pdf(""))

    assert response.status_code == 201
    assert response.json()["extraction_status"] == "needs_ocr"


def test_prescription_needs_no_model_call(client, monkeypatch):
    monkeypatch.setattr("api.app.run_extraction", extraction.run_extraction)
    client.post("/claims", json=new_claim("CLM-T-013"))
    response = upload(client, "CLM-T-013", "medical_prescription")

    assert response.status_code == 201
    assert response.json()["extraction_status"] == "extracted"
    assert response.json()["extracted_data"] == {}


def test_unknown_document_type_is_rejected(client):
    client.post("/claims", json=new_claim("CLM-T-014"))
    assert upload(client, "CLM-T-014", "lab_report").status_code == 422


def test_non_pdf_file_is_rejected(client):
    client.post("/claims", json=new_claim("CLM-T-015"))
    response = upload(client, "CLM-T-015", "hospital_bill", pdf=b"hello world")
    assert response.status_code == 422


def test_storage_outage_returns_503(client, offline):
    client.post("/claims", json=new_claim("CLM-T-016"))
    offline.fail_put = True
    response = upload(client, "CLM-T-016", "hospital_bill")
    assert response.status_code == 503


def test_reupload_replaces_row_and_deletes_old_file(client, offline):
    client.post("/claims", json=new_claim("CLM-T-017"))
    upload(client, "CLM-T-017", "medical_prescription", filename="first.pdf")
    first_key = next(iter(offline.files))
    upload(client, "CLM-T-017", "medical_prescription", filename="second.pdf")

    documents = client.get("/claims/CLM-T-017").json()["documents"]
    assert len(documents) == 1
    assert documents[0]["original_filename"] == "second.pdf"
    assert offline.deleted == [first_key]


def test_assessment_endpoint_returns_run(client, monkeypatch):
    async def fake_assess(claim_id: str) -> AssessmentRun:
        return AssessmentRun(
            assessment=ClaimAssessment(
                claim_id=claim_id,
                status="ready_for_human_review",
                risk_level="low",
                summary="Stubbed for test.",
                recommended_next_action="Review.",
            ),
            requests=3,
            input_tokens=100,
            output_tokens=20,
            fallback_from=None,
        )

    monkeypatch.setattr("api.app.assess_claim", fake_assess)
    response = client.post("/claims/CLM-T-017/assessment")

    assert response.status_code == 200
    body = response.json()
    assert body["assessment"]["claim_id"] == "CLM-T-017"
    assert body["assessment"]["human_approval_required"] is True
    assert body["requests"] == 3


def test_assessment_for_missing_claim_returns_404(client):
    assert client.post("/claims/CLM-MISSING/assessment").status_code == 404


def test_pdf_text_is_extracted():
    text = extraction.extract_pdf_text(make_pdf("Room charges 85000"))
    assert "Room charges 85000" in text
