"""Run the evals by hand. This makes paid OpenAI calls and asks before starting.

    python evals/run_evals.py run --limit 6
    python evals/run_evals.py run
    python evals/run_evals.py agreement evals/results/<run>
"""

import argparse
import csv
import hashlib
import json
import logging
import os
import random
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent
ROOT = EVALS_DIR.parent
sys.path[:0] = [str(EVALS_DIR), str(ROOT / "backend")]

import judge
import metrics
from report import render_report

DATASET = EVALS_DIR / "dataset.jsonl"
INDEX = ROOT / "backend/data/rag/processed/rag_index.json"
EMBEDDINGS_MODEL = "text-embedding-3-large"  # the model the saved index was built with
HUMAN_SAMPLE = 10


def load_dataset(limit: int | None = None) -> list[dict]:
    rows = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not limit or limit >= len(rows):
        return rows
    # Evenly spaced, so a small run has both answerable and unanswerable questions.
    return [rows[(2 * i + 1) * len(rows) // (2 * limit)] for i in range(limit)]


class Recorder:
    """Collects token usage and retrieved text without changing backend code."""

    def __init__(self):
        self.calls: list[dict] = []
        self.retrieved: list[dict] = []

    def take_calls(self) -> list[dict]:
        calls, self.calls = self.calls, []
        return calls

    @contextmanager
    def attach(self, client, rag_class):
        parse, embed, query = client.responses.parse, client.embeddings.create, rag_class.query

        def recorded_parse(**kwargs):
            response = parse(**kwargs)
            usage = response.usage
            self.calls.append({
                "model": kwargs["model"],
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
            })
            return response

        def recorded_embed(**kwargs):
            response = embed(**kwargs)
            self.calls.append({
                "model": kwargs["model"], "input_tokens": response.usage.prompt_tokens, "output_tokens": 0,
            })
            return response

        def recorded_query(rag, question, top_k=5):
            docs = query(rag, question, top_k)
            self.retrieved = [doc.model_dump() for doc in docs]
            return docs

        client.responses.parse, client.embeddings.create = recorded_parse, recorded_embed
        rag_class.query = recorded_query
        try:
            yield self
        finally:
            client.responses.parse, client.embeddings.create = parse, embed
            rag_class.query = query


def evaluate(row: dict, agent, rag, client, judge_model: str, recorder: Recorder) -> dict:
    """Run one question. An API failure is saved as an error and does not stop the run."""
    record = {**row, "error": None, "verdict": None}
    recorder.take_calls()
    try:
        if row["answerable"]:
            # Rank all chunks, separately from the agent. The agent retrieves only for
            # inquiries, so a routing mistake must not look like a retrieval mistake.
            docs = rag.query(row["question"], top_k=len(rag.chunks))
            record["ranked_sources"] = [doc.source for doc in docs]
        record["retrieval_calls"] = recorder.take_calls()

        recorder.retrieved = []
        start = time.perf_counter()
        state, needs_human = agent._run_until_hitl(row["question"])
        record["latency_s"] = round(time.perf_counter() - start, 3)
        record["calls"] = recorder.take_calls()
        record["retrieved"] = recorder.retrieved

        worker = state.worker_output
        record["category"] = state.router_decision.category.value
        record["retry_count"] = state.retry_count
        record["evaluator_feedback"] = state.evaluator_result.feedback
        if needs_human:
            # The customer gets no answer here; staff see the text as a suggestion.
            record["outcome"], record["answer"] = "handoff", worker.reply_text
        else:
            blocked = worker.output_type.value == "blocked"
            record["outcome"] = "blocked" if blocked else "answered"
            record["answer"] = agent.EndNode().run(state)

        if record["outcome"] == "answered":
            verdict = judge.grade(client, judge_model, row, record["answer"], record["retrieved"])
            record["verdict"] = verdict.model_dump()
            record["judge_calls"] = recorder.take_calls()
    except Exception as exc:
        record["error"] = f"{type(exc).__name__}: {exc}"
        record.setdefault("calls", recorder.take_calls())
    record["grade"] = metrics.grade(record)
    return record


def write_human_sample(path: Path, records: list[dict], seed: int) -> None:
    """Random judged answers for hand grading. The judge's grades are not shown."""
    judged = [r for r in records if r["verdict"]]
    sample = random.Random(seed).sample(judged, min(HUMAN_SAMPLE, len(judged)))
    # utf-8-sig so that Excel shows Hebrew correctly.
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "human_correct (y/n)", "human_faithful (y/n)",
                         "question", "agent_answer", "reference_answer", "retrieved_text"])
        for r in sample:
            retrieved = "\n\n".join(f"[{d['source']}]\n{d['content']}" for d in r["retrieved"])
            writer.writerow([r["id"], "", "", r["question"], r["answer"], r["reference_answer"], retrieved])


def read_human_grades(path: Path) -> dict[str, dict[str, bool]]:
    values = {"y": True, "n": False}
    grades = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in list(csv.reader(handle))[1:]:
            correct, faithful = row[1].strip().lower(), row[2].strip().lower()
            if correct not in values or faithful not in values:
                raise SystemExit(f"{row[0]}: fill both columns with y or n")
            grades[row[0]] = {"correct": values[correct], "faithful": values[faithful]}
    return grades


def save(run_dir: Path, result: dict) -> None:
    (run_dir / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def sha256(path: Path) -> str:
    # Ignore line endings, which differ between Windows and Linux checkouts.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]


def run(args: argparse.Namespace) -> None:
    unknown = {args.model, args.judge_model} - metrics.PRICES.keys()
    if unknown:
        raise SystemExit(f"Add a price to evals/metrics.py for: {', '.join(sorted(unknown))}")

    rows = load_dataset(args.limit)
    low, high = metrics.estimate_cost(len(rows), args.model, args.judge_model)
    print(f"Questions: {len(rows)} | agent: {args.model} | judge: {args.judge_model}")
    print(f"Rough cost estimate: ${low:.2f} (no retries) to ${high:.2f} (all retries)")
    try:
        confirmed = input("Type yes to start the paid run: ").strip().lower() == "yes"
    except EOFError:
        confirmed = False
    if not confirmed:
        raise SystemExit("Cancelled. No calls were made.")

    # Set before the backend is imported. Values in .env do not override these.
    os.environ["OPENAI_MODEL"] = args.model
    os.environ["OPENAI_EMBEDDINGS_MODEL"] = EMBEDDINGS_MODEL
    import app as agent
    from services.llm_service import client
    from services.rag_service import RAGService

    logging.getLogger("app").setLevel(logging.WARNING)
    rag = RAGService()
    if not rag.chunks:
        raise SystemExit("The RAG index is empty. Stopping, so it is not rebuilt.")

    started = datetime.now(timezone.utc)
    run_dir = EVALS_DIR / "results" / f"{started:%Y%m%d-%H%M%S}_{args.model}"
    run_dir.mkdir(parents=True)
    result = {
        "meta": {
            "started_at": started.isoformat(timespec="seconds"),
            "provider": "openai",
            "model": args.model,
            "judge_model": args.judge_model,
            "embeddings_model": EMBEDDINGS_MODEL,
            "limit": args.limit,
            "index_chunks": len(rag.chunks),
            "git_commit": git("rev-parse", "--short", "HEAD"),
            "uncommitted_changes": bool(git("status", "--porcelain", "--", "backend", "evals/*.py", "evals/*.md")),
            "dataset_sha256": sha256(DATASET),
            "index_sha256": sha256(INDEX),
            "rubric_sha256": sha256(EVALS_DIR / "judge_rubric.md"),
            "human_sample_seed": random.randrange(1_000_000),
        },
        "summary": None,
        "judge_agreement": None,
        "records": [],
    }

    recorder = Recorder()
    with recorder.attach(client, RAGService):
        for number, row in enumerate(rows, 1):
            record = evaluate(row, agent, rag, client, args.judge_model, recorder)
            result["records"].append(record)
            save(run_dir, result)  # after every question, so a crash loses nothing paid for
            print(f"[{number}/{len(rows)}] {row['id']}: {record['grade']}")

    result["summary"] = metrics.summarize(result["records"])
    save(run_dir, result)
    write_human_sample(run_dir / "human_review.csv", result["records"], result["meta"]["human_sample_seed"])
    (run_dir / "report.md").write_text(render_report(result), encoding="utf-8")
    cost = sum(result["summary"][key] for key in ("agent_cost_usd", "retrieval_eval_cost_usd", "judge_cost_usd"))
    print(f"Actual cost from token usage: ${cost:.4f}\nSaved to {run_dir}")


def agreement(args: argparse.Namespace) -> None:
    result = json.loads((args.run_dir / "results.json").read_text(encoding="utf-8"))
    human = read_human_grades(args.run_dir / "human_review.csv")
    result["judge_agreement"] = metrics.judge_agreement(result["records"], human)
    save(args.run_dir, result)
    (args.run_dir / "report.md").write_text(render_report(result), encoding="utf-8")
    print(json.dumps(result["judge_agreement"], indent=2))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Evals for the support agent")
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", help="run the evals (paid)")
    run_parser.add_argument("--limit", type=int, help="run only this many questions")
    run_parser.add_argument("--model", default="gpt-6-luna", help="agent model")
    run_parser.add_argument("--judge-model", default="gpt-6.2-sol")
    run_parser.set_defaults(func=run)

    agreement_parser = commands.add_parser("agreement", help="compare hand grades with the judge (free)")
    agreement_parser.add_argument("run_dir", type=Path)
    agreement_parser.set_defaults(func=agreement)

    args = parser.parse_args()
    if getattr(args, "limit", None) is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    args.func(args)


if __name__ == "__main__":
    main()
