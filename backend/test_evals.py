"""Tests for the eval code. All model calls are fakes."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import app as agent
from models import EvaluatorResult, RouterDecision, WorkerOutput
from services.llm_service import client
from services.rag_service import RAGService

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "evals"))

import judge
import metrics
import run_evals
from report import render_report


def record(answerable=True, outcome="answered", correct=True, declined=False, claims=(), **extra):
    verdict = {"reasoning": "r", "unsupported_claims": list(claims), "correct": correct, "declined": declined}
    return {
        "id": "x", "question": "q", "answerable": answerable, "outcome": outcome, "answer": "a",
        "reference_answer": "ref", "expected_sources": ["s1"], "category": "inquiry", "retry_count": 0,
        "latency_s": 1.0, "error": None, "verdict": verdict if outcome == "answered" else None, **extra,
    }


def test_dataset_quotes_exist_in_the_index():
    chunks = {c["id"]: c["text"] for c in json.loads(run_evals.INDEX.read_text(encoding="utf-8"))["chunks"]}
    rows = run_evals.load_dataset()
    assert len({r["id"] for r in rows}) == len(rows)
    for row in rows:
        assert row["answerable"] == bool(row["expected_sources"])
        assert set(row["expected_sources"]) == {q["source"] for q in row["supporting_quotes"]}
        for quote in row["supporting_quotes"]:
            assert quote["quote"] in chunks[quote["source"]], row["id"]


def test_limit_includes_both_kinds():
    rows = run_evals.load_dataset(6)
    assert len({r["id"] for r in rows}) == 6
    assert {r["answerable"] for r in rows} == {True, False}


def test_retrieval_metrics():
    ranked = [["s1", "b"], ["b", "s1"], ["b", "c", "d", "e", "s1"], ["b"]]
    summary = metrics.summarize([record(ranked_sources=r) for r in ranked])["retrieval"]
    assert summary["hit_rate_at_1"]["rate"] == 0.25
    assert summary["hit_rate_at_4"]["rate"] == 0.5
    assert summary["mrr"] == pytest.approx((1 + 1 / 2 + 1 / 5 + 0) / 4)


@pytest.mark.parametrize("kwargs, expected", [
    ({}, "correct"),
    ({"correct": False}, "wrong"),
    ({"outcome": "handoff"}, "handoff"),
    ({"answerable": False, "declined": True}, "refused"),
    ({"answerable": False, "declined": True, "claims": ["made up"]}, "invented"),
    ({"answerable": False}, "unclear"),
    ({"answerable": False, "outcome": "blocked"}, "blocked"),
    ({"error": "boom"}, "error"),
])
def test_grade(kwargs, expected):
    assert metrics.grade(record(**kwargs)) == expected


def test_failures():
    assert not metrics.is_failure(record())
    assert not metrics.is_failure(record(answerable=False, outcome="handoff"))
    assert metrics.is_failure(record(outcome="handoff"))
    assert metrics.is_failure(record(claims=["correct answer, but with an invented detail"]))


def test_errors_are_counted_but_left_out_of_answer_metrics():
    summary = metrics.summarize([record(), record(error="boom")])
    assert summary["errors"] == 1
    assert summary["answerable"]["correct"] == {"count": 1, "total": 1, "rate": 1.0}


def test_cost():
    assert metrics.cost_usd("gpt-4o-mini", 1_000_000, 1_000_000) == pytest.approx(0.75)
    low, high = metrics.estimate_cost(50, "gpt-4o-mini", "gpt-6.2-sol")
    assert 0 < low < high


def test_retrieval_measurement_cost_is_reported():
    call = {"model": "text-embedding-3-large", "input_tokens": 1_000_000, "output_tokens": 0}
    assert metrics.summarize([record(retrieval_calls=[call])])["retrieval_eval_cost_usd"] == pytest.approx(0.13)


def test_judge_agreement():
    records = [record(id="1"), record(id="2", claims=["x"])]
    human = {"1": {"correct": True, "faithful": True}, "2": {"correct": True, "faithful": True}}
    result = metrics.judge_agreement(records, human)
    assert result["correct"]["rate"] == 1.0
    assert result["faithful"]["rate"] == 0.5
    assert result["disagreements"] == ["2"]


@pytest.fixture
def fake_openai(monkeypatch):
    """The real pipeline with fake model answers. The question embedding equals chunk 07."""
    rag = RAGService()
    vector = next(c.embedding for c in rag.chunks if c.id == "chunk_07_pricing")
    answers = {
        RouterDecision: RouterDecision(category="inquiry", confidence_score=1, reason="r"),
        WorkerOutput: WorkerOutput(output_type="reply", reply_text="1,350"),
        EvaluatorResult: EvaluatorResult(passed=True, feedback="ok"),
        judge.Verdict: judge.Verdict(reasoning="r", unsupported_claims=[], correct=True, declined=False),
    }
    usage = SimpleNamespace(input_tokens=100, output_tokens=10, prompt_tokens=5)
    monkeypatch.setattr(client.responses, "parse", lambda **kw: SimpleNamespace(
        output_parsed=answers[kw["text_format"]].model_copy(), usage=usage))
    monkeypatch.setattr(client.embeddings, "create", lambda **kw: SimpleNamespace(
        data=[SimpleNamespace(embedding=vector)], usage=usage))
    return rag, answers


def evaluate_first_question(rag):
    recorder = run_evals.Recorder()
    with recorder.attach(client, RAGService):
        return run_evals.evaluate(run_evals.load_dataset()[0], agent, rag, client, "gpt-6.2-sol", recorder)


def test_runner_records_answer_sources_and_usage(fake_openai):
    rag, _ = fake_openai
    result = evaluate_first_question(rag)
    assert result["error"] is None
    assert result["grade"] == "correct" and result["answer"] == "1,350"
    assert result["ranked_sources"][0] == "chunk_07_pricing" and len(result["ranked_sources"]) == len(rag.chunks)
    assert len(result["retrieved"]) == 4 and result["retrieved"][0]["content"]
    assert len(result["calls"]) == 4  # router, embedding, worker, evaluator
    assert [c["model"] for c in result["judge_calls"]] == ["gpt-6.2-sol"]


def test_runner_marks_handoff_and_skips_the_judge(fake_openai):
    rag, answers = fake_openai
    answers[EvaluatorResult] = EvaluatorResult(passed=True, feedback="unsure", needs_human=True)
    result = evaluate_first_question(rag)
    assert result["grade"] == "handoff" and result["verdict"] is None


def test_runner_saves_api_errors(fake_openai, monkeypatch):
    rag, _ = fake_openai

    def fail(**kwargs):
        raise TimeoutError("slow")

    monkeypatch.setattr(client.responses, "parse", fail)
    assert evaluate_first_question(rag)["grade"] == "error"


def test_full_run_and_hand_grading(fake_openai, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("OPENAI_EMBEDDINGS_MODEL", "text-embedding-3-large")
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")
    dataset = tmp_path / "dataset.jsonl"
    dataset.write_bytes(run_evals.DATASET.read_bytes())
    monkeypatch.setattr(run_evals, "DATASET", dataset)
    (tmp_path / "judge_rubric.md").write_text("rubric", encoding="utf-8")
    monkeypatch.setattr(run_evals, "EVALS_DIR", tmp_path)

    args = SimpleNamespace(limit=6, model="gpt-4o-mini", judge_model="gpt-6.2-sol")
    run_evals.run(args)
    run_dir = next((tmp_path / "results").iterdir())
    assert "Not measured yet" in (run_dir / "report.md").read_text(encoding="utf-8")

    review = run_dir / "human_review.csv"
    text = review.read_text(encoding="utf-8-sig")
    for row_id in [r["id"] for r in run_evals.load_dataset(6)]:
        text = text.replace(f"{row_id},,,", f"{row_id},y,y,")
    review.write_text(text, encoding="utf-8-sig")
    run_evals.agreement(SimpleNamespace(run_dir=run_dir))
    result = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    assert result["judge_agreement"]["faithful"]["total"] == 6
    assert "- Faithfulness: 100% (6/6)" in render_report(result)


def test_run_without_confirmation_makes_no_calls(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    monkeypatch.setattr(run_evals.Recorder, "attach", lambda *a: pytest.fail("started without confirmation"))
    with pytest.raises(SystemExit, match="Cancelled"):
        run_evals.run(SimpleNamespace(limit=None, model="gpt-4o-mini", judge_model="gpt-6.2-sol"))
