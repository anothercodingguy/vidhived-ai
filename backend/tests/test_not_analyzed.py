"""When the AI fails, clauses must be marked as not analyzed, never given a made-up score.

No real AI calls: the Groq client and call_groq_api are replaced with fakes.
"""
import io
import json
from types import SimpleNamespace
from unittest.mock import patch

import docx
import fitz  # PyMuPDF
import pytest

from app.models import db, Document
from app.routes import _run_analysis_background
from app.services import analyze_clause_worker

GOOD_CLAUSE = "1. Payment. The client will pay the vendor four thousand dollars every month."
BAD_CLAUSE = "2. Liability. The client accepts unlimited liability for losses of every kind."


def fake_groq(client, messages, response_format=None):
    """Score the payment clause, and fail for everything else, like a Groq outage would."""
    if response_format and "1. Payment." in messages[0]["content"]:
        answer = {"score": 0.2, "category": "Green", "type": "Payment", "explanation": "Normal payment term"}
        message = SimpleNamespace(content=json.dumps(answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])
    raise RuntimeError("secret internal error from Groq")


@pytest.fixture
def analyze(app, client, tmp_path):
    """Run the real analysis on a PDF with the given clauses and return the API's answer."""
    def run(clauses):
        pdf = fitz.open()
        page = pdf.new_page()
        for i, text in enumerate(clauses):
            page.insert_textbox(fitz.Rect(72, 72 + i * 100, 520, 140 + i * 100), text)
        path = tmp_path / "contract.pdf"
        pdf.save(path)

        db.session.add(Document(id="doc-1", filename="contract.pdf", status="processing"))
        db.session.commit()
        with patch("app.services.get_groq_client", return_value=object()), \
                patch("app.services.call_groq_api", side_effect=fake_groq):
            _run_analysis_background(app, "doc-1", str(path))
        db.session.expire_all()
        return client.get("/document/doc-1").get_json()
    return run


def test_failed_clause_has_no_score_and_others_keep_theirs(analyze):
    good, bad = analyze([GOOD_CLAUSE, BAD_CLAUSE])["analysis"]

    assert (good["category"], good["score"]) == ("Green", 0.2)
    assert (bad["category"], bad["score"]) == ("NotAnalyzed", None)


def test_answer_without_a_score_is_not_analyzed():
    message = SimpleNamespace(content='{"category": "Red", "type": "Liability"}')
    answer = SimpleNamespace(choices=[SimpleNamespace(message=message)])
    with patch("app.services.call_groq_api", return_value=answer):
        result = analyze_clause_worker(BAD_CLAUSE, client=object())

    assert (result["category"], result["score"]) == ("NotAnalyzed", None)


def test_error_details_are_not_shown_to_visitors(analyze):
    result = analyze([BAD_CLAUSE])

    assert result["status"] == "completed"
    assert "secret internal error" not in json.dumps(result)


def test_summary_counts_only_analyzed_clauses(analyze):
    summary = analyze([GOOD_CLAUSE, BAD_CLAUSE])["documentSummary"]

    assert "Clauses analyzed: 1 of 2" in summary
    assert "Medium risk: 0" in summary


def test_word_report_marks_the_clause_as_not_analyzed(analyze, client):
    analyze([GOOD_CLAUSE, BAD_CLAUSE])

    response = client.get("/export/doc-1/docx")

    assert response.status_code == 200
    headings = [p.text for p in docx.Document(io.BytesIO(response.data)).paragraphs if p.style.name == "Heading 2"]
    assert headings == ["[Not analyzed] General"]
