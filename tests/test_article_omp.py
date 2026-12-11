from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.main import app
from app.services.omp_article_parser import extract_omp_systematics


@pytest.mark.parametrize("dash", ["-", "\u2013"])
def test_energy_range(dash):
    text = f"Woods{dash}Saxon potential, energy range 10{dash}50 MeV"
    result = extract_omp_systematics(text)
    assert result["formula_count"] == 1
    assert result["applicability_ranges"] == [
        {"quantity": "energy", "minimum": 10, "maximum": 50, "unit": "MeV"}
    ]


def test_koning_delaroche_pdf_and_text():
    path = (
        Path(__file__).resolve().parents[1]
        / "app/reference_data/omp_articles/Koning_Delaroche_2003_proton.pdf"
    )
    text = "\n".join(page.extract_text() for page in PdfReader(path).pages)
    client = TestClient(app)
    options = {"save": False, "use_llm": False}
    parsed = client.post("/api/articles/parse-text", json={**options, "text": text})
    uploaded = client.post(
        "/api/articles/parse-file", data=options, files={"file": (path.name, path.read_bytes())}
    )
    assert parsed.status_code == uploaded.status_code == 200
    a, b = [response.json()["omp_systematics"] for response in (parsed, uploaded)]
    assert a["formula_evidence"] == b["formula_evidence"]
    assert a["formula_count"] == 3
    assert any("Woods\u2013Saxon" in line for line in a["formula_evidence"])
    # 231 и 310 в ссылке на Nuclear Physics A713 обозначают страницы
    assert not a["applicability_ranges"] and not b["applicability_ranges"]
