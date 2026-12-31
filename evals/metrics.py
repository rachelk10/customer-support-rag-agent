"""Metric code for the evals. Pure functions: no network, no files."""

from statistics import mean, median

# USD per 1M tokens (input, output), standard tier, checked 2026-12-31:
# https://developers.openai.com/api/docs/pricing
# Cached-input discounts are ignored, so real costs can be a little lower.
PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.2-sol": (2.00, 10.00),
    "text-embedding-3-large": (0.13, 0.0),
}

# Rough token guesses per call (input, output), used only before a run.
# Reasoning models also bill hidden reasoning tokens, so the output guess is high.
CALL_TOKENS = {
    "router": (900, 300),
    "worker": (4000, 600),
    "evaluator": (900, 300),
    "judge": (4000, 1500),
}
MAX_ATTEMPTS = 4  # one try plus three retries, as in app.py


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = PRICES[model]
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def calls_cost(calls: list[dict]) -> float:
    return sum(cost_usd(c["model"], c["input_tokens"], c["output_tokens"]) for c in calls)


def estimate_cost(questions: int, model: str, judge_model: str) -> tuple[float, float]:
    """Rough cost of a run: (no retries, every question uses all retries)."""

    def total(attempts: int) -> float:
        agent = cost_usd(model, *CALL_TOKENS["router"]) + attempts * (
            cost_usd(model, *CALL_TOKENS["worker"]) + cost_usd(model, *CALL_TOKENS["evaluator"])
        )
        return questions * (agent + cost_usd(judge_model, *CALL_TOKENS["judge"]))

    return total(1), total(MAX_ATTEMPTS)


def first_relevant_rank(ranked: list[str], expected: list[str]) -> int | None:
    """1-based rank of the first expected source, or None if it is missing."""
    return next((i for i, source in enumerate(ranked, 1) if source in expected), None)


def is_faithful(record: dict) -> bool:
    return not record["verdict"]["unsupported_claims"]


def grade(record: dict) -> str:
    """One label per question.

    Answerable:   correct | wrong
    Unanswerable: refused | invented | unclear (no invention, but no clear refusal)
    Both:         handoff | blocked | error
    """
    if record.get("error"):
        return "error"
    if record["outcome"] != "answered":
        return record["outcome"]
    verdict = record["verdict"]
    if record["answerable"]:
        return "correct" if verdict["correct"] else "wrong"
    if not is_faithful(record):
        return "invented"
    return "refused" if verdict["declined"] else "unclear"


def is_failure(record: dict) -> bool:
    if grade(record) not in ("correct", "refused") and not (
        grade(record) == "handoff" and not record["answerable"]
    ):
        return True
    return bool(record.get("verdict")) and not is_faithful(record)


def ratio(count: int, total: int) -> dict:
    return {"count": count, "total": total, "rate": round(count / total, 4) if total else None}


def summarize(records: list[dict]) -> dict:
    ranked = [r for r in records if r["answerable"] and r.get("ranked_sources")]
    ranks = [first_relevant_rank(r["ranked_sources"], r["expected_sources"]) for r in ranked]

    ok = [r for r in records if not r.get("error")]
    answerable = [r for r in ok if r["answerable"]]
    unanswerable = [r for r in ok if not r["answerable"]]
    judged = [r for r in ok if r.get("verdict")]
    judged_answerable = [r for r in judged if r["answerable"]]

    def count(rows: list[dict], label: str) -> dict:
        return ratio(sum(grade(r) == label for r in rows), len(rows))

    latencies = [r["latency_s"] for r in ok]
    agent_calls = [c for r in records for c in r.get("calls", [])]
    retrieval_calls = [c for r in records for c in r.get("retrieval_calls", [])]
    judge_calls = [c for r in records for c in r.get("judge_calls", [])]

    return {
        "questions": len(records),
        "errors": len(records) - len(ok),
        "retrieval": {
            "hit_rate_at_1": ratio(sum(rank == 1 for rank in ranks), len(ranks)),
            "hit_rate_at_4": ratio(sum(bool(rank) and rank <= 4 for rank in ranks), len(ranks)),
            "mrr": round(mean(1 / rank if rank else 0 for rank in ranks), 4) if ranks else None,
        },
        "routed_to_inquiry": ratio(sum(r["category"] == "inquiry" for r in answerable), len(answerable)),
        "answerable": {label: count(answerable, label) for label in ("correct", "wrong", "handoff", "blocked")},
        "unanswerable": {
            label: count(unanswerable, label)
            for label in ("refused", "handoff", "invented", "unclear", "blocked")
        },
        "faithful": ratio(sum(is_faithful(r) for r in judged), len(judged)),
        "faithful_answerable": ratio(sum(is_faithful(r) for r in judged_answerable), len(judged_answerable)),
        "retries_used": sum(r["retry_count"] for r in ok),
        "latency_s": {
            "mean": round(mean(latencies), 2),
            "median": round(median(latencies), 2),
            "max": round(max(latencies), 2),
        } if latencies else None,
        "agent_tokens": {
            "input": sum(c["input_tokens"] for c in agent_calls),
            "output": sum(c["output_tokens"] for c in agent_calls),
        },
        "agent_cost_usd": round(calls_cost(agent_calls), 5),
        "retrieval_eval_cost_usd": round(calls_cost(retrieval_calls), 6),
        "judge_cost_usd": round(calls_cost(judge_calls), 5),
    }


def judge_agreement(records: list[dict], human: dict[str, dict[str, bool]]) -> dict:
    """Compare hand grades {id: {"correct": bool, "faithful": bool}} with the judge."""
    by_id = {r["id"]: r for r in records}
    disagreements, correct, faithful, both = [], 0, 0, 0
    for id_, grades in human.items():
        record = by_id[id_]
        same_correct = grades["correct"] == (grade(record) in ("correct", "refused"))
        same_faithful = grades["faithful"] == is_faithful(record)
        correct += same_correct
        faithful += same_faithful
        both += same_correct and same_faithful
        if not (same_correct and same_faithful):
            disagreements.append(id_)
    total = len(human)
    return {
        "correct": ratio(correct, total),
        "faithful": ratio(faithful, total),
        "both": ratio(both, total),
        "disagreements": disagreements,
    }
