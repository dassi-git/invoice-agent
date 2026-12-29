"""החילוץ, עם לקוח מזויף במקום ה-API: ניסיון חוזר, סירוב, עלות, ו-Batch. בלי מפתח ובלי כסף."""
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from invoice_agent import batch, pipeline
from invoice_agent import extract as ex
from tests.test_checks import EXPECTED, to_invoice

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "samples" / "inv_01.pdf"
GOOD = to_invoice(EXPECTED[0])


def reply(stop="end_turn", parsed=GOOD, tokens=(1000, 100)):
    return NS(stop_reason=stop, parsed_output=parsed, usage=NS(input_tokens=tokens[0], output_tokens=tokens[1]))


class FakeClient:
    """מחזיר את התשובות לפי הסדר, ושומר מה נשלח."""
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []
        self.beta = NS(messages=NS(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_success_and_cost():
    client = FakeClient(reply())
    result = ex.extract(PDF, client)
    assert result.invoice == GOOD
    assert result.cost_usd == pytest.approx((1000 * 4 + 100 * 20) / 1e6)
    sent = client.calls[0]
    assert sent["fallbacks"] == "default" and sent["output_format"] is ex.Invoice
    assert sent["messages"][0]["content"][0]["type"] == "document"


def test_schema_failure_is_retried_and_both_attempts_are_paid():
    client = FakeClient(reply("schema_enforcement_failed", None), reply())
    result = ex.extract(PDF, client)
    assert len(client.calls) == 2 and result.invoice == GOOD
    assert result.input_tokens == 2000  # הניסיון שנזרק נספר בעלות


def test_broken_json_is_retried():
    bad = ValidationError.from_exception_data("Invoice", [])
    client = FakeClient(bad, reply())
    assert ex.extract(PDF, client).invoice == GOOD


def test_refusal_is_not_retried():
    client = FakeClient(reply("refusal", None), reply())
    with pytest.raises(ex.ExtractionError) as err:
        ex.extract(PDF, client)
    assert len(client.calls) == 1 and "refusal" in str(err.value)
    assert err.value.cost_usd > 0


def test_gives_up_after_two_attempts():
    client = FakeClient(reply("max_tokens", None), reply("max_tokens", None))
    with pytest.raises(ex.ExtractionError):
        ex.extract(PDF, client)
    assert len(client.calls) == ex.ATTEMPTS


def test_failed_invoice_does_not_stop_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(pipeline, "SAMPLE_CACHE", tmp_path / "none")

    def fake_extract(path):
        if path.name == "inv_02.pdf":
            raise ex.ExtractionError("inv_02.pdf: refusal", 0.01)
        return ex.Extraction(to_invoice(next(e for e in EXPECTED if e["file"] == path.name)), 1000, 100)
    monkeypatch.setattr(pipeline, "extract", fake_extract)
    files = [ROOT / "samples" / n for n in ("inv_01.pdf", "inv_02.pdf", "inv_03.pdf")]
    res = pipeline.run(files, db_path=tmp_path / "t.db")
    assert set(res.invoices) == {"inv_01.pdf", "inv_03.pdf"} and "inv_02.pdf" in res.errors
    assert res.cost_usd == pytest.approx(2 * 0.006 + 0.01)
    # הרצה שנייה: מה שהצליח נקרא מהמטמון, ורק מה שנכשל נשלח שוב
    called = []
    monkeypatch.setattr(pipeline, "extract", lambda p: called.append(p.name) or fake_extract(p))
    pipeline.run(files, db_path=tmp_path / "t.db")
    assert called == ["inv_02.pdf"]


# ---------- Batch ----------

def message(text, stop="end_turn"):
    return NS(stop_reason=stop, content=[NS(type="text", text=text)], usage=NS(input_tokens=1000, output_tokens=100))


def test_batch_requests_skip_cached_and_repeated_files(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "CACHE", tmp_path)
    monkeypatch.setattr(pipeline, "SAMPLE_CACHE", tmp_path / "none")
    a, b = ROOT / "samples/inv_01.pdf", ROOT / "samples/inv_02.pdf"
    pipeline.cache_path(a).write_text("{}", encoding="utf-8")       # a כבר חולץ
    reqs = batch.build_requests([a, b, b])
    assert [r["custom_id"] for r in reqs] == [pipeline.cache_path(b).stem]
    params = reqs[0]["params"]
    assert params["output_config"]["format"]["type"] == "json_schema"
    assert "fallbacks" not in params  # ה-Batch API לא מקבל את הפרמטר


def test_batch_collect_saves_good_results_only(tmp_path, monkeypatch):
    monkeypatch.setattr(batch, "CACHE", tmp_path)
    items = [
        NS(custom_id="good", result=NS(type="succeeded", message=message(GOOD.model_dump_json()))),
        NS(custom_id="cut", result=NS(type="succeeded", message=message('{"supplier_name": "x"'))),
        NS(custom_id="schema", result=NS(type="succeeded", message=message("", "schema_enforcement_failed"))),
        NS(custom_id="gone", result=NS(type="expired")),
    ]
    client = NS(messages=NS(batches=NS(results=lambda _id: items)))
    res = batch.collect("b1", client)
    assert res.saved == ["good"] and set(res.failed) == {"cut", "schema", "gone"}
    assert [p.stem for p in tmp_path.iterdir()] == ["good"]
    assert res.cost_usd == pytest.approx(3 * (1000 * 4 + 100 * 20) / 1e6 * 0.5)  # שלוש תשובות, בחצי מחיר
