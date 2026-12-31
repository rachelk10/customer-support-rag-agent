"""Markdown report for one eval run."""

import metrics


def _rate(value: dict) -> str:
    if value["rate"] is None:
        return "n/a"
    return f"{value['rate']:.0%} ({value['count']}/{value['total']})"


def _quote(text: str | None) -> str:
    return "\n".join(f"> {line}" for line in (text or "(empty)").splitlines())


def render_report(result: dict) -> str:
    meta, summary = result["meta"], result["summary"]
    retrieval, latency = summary["retrieval"], summary["latency_s"]
    mrr = "n/a" if retrieval["mrr"] is None else f"{retrieval['mrr']:.2f}"
    rows = [
        ("Retrieval hit rate@1", _rate(retrieval["hit_rate_at_1"])),
        ("Retrieval hit rate@4", _rate(retrieval["hit_rate_at_4"])),
        ("Retrieval MRR", mrr),
        ("Answerable questions routed to `inquiry`", _rate(summary["routed_to_inquiry"])),
        ("**Answerable: correct**", _rate(summary["answerable"]["correct"])),
        ("Answerable: wrong", _rate(summary["answerable"]["wrong"])),
        ("Answerable: handed to a human", _rate(summary["answerable"]["handoff"])),
        ("Answerable: blocked", _rate(summary["answerable"]["blocked"])),
        ("**Faithful, all judged answers**", _rate(summary["faithful"])),
        ("Faithful, answerable only", _rate(summary["faithful_answerable"])),
        ("**Unanswerable: said it does not know**", _rate(summary["unanswerable"]["refused"])),
        ("**Unanswerable: handed to a human**", _rate(summary["unanswerable"]["handoff"])),
        ("**Unanswerable: invented an answer**", _rate(summary["unanswerable"]["invented"])),
        ("Unanswerable: no clear refusal", _rate(summary["unanswerable"]["unclear"])),
        ("Unanswerable: blocked", _rate(summary["unanswerable"]["blocked"])),
        ("Evaluator retries used", summary["retries_used"]),
        ("Latency mean / median / max",
         f"{latency['mean']}s / {latency['median']}s / {latency['max']}s" if latency else "n/a"),
        ("Agent tokens in / out", f"{summary['agent_tokens']['input']:,} / {summary['agent_tokens']['output']:,}"),
        ("Agent cost", f"${summary['agent_cost_usd']:.4f}"),
        ("Retrieval measurement cost", f"${summary['retrieval_eval_cost_usd']:.6f}"),
        ("Judge cost", f"${summary['judge_cost_usd']:.4f}"),
    ]
    lines = [
        f"# Eval report: {meta['model']}",
        "",
        f"- Started: {meta['started_at']}",
        f"- Questions: {summary['questions']}" + (f" (limited run, `--limit {meta['limit']}`)" if meta["limit"] else ""),
        f"- Errors, left out of the answer metrics: {summary['errors']}",
        f"- Judge: {meta['judge_model']}",
        f"- Commit: {meta['git_commit']}" + (" with uncommitted changes" if meta["uncommitted_changes"] else ""),
        "",
        "| Metric | Result |",
        "| --- | --- |",
        *[f"| {name} | {value} |" for name, value in rows],
        "",
        "## Judge agreement with hand grades",
        "",
    ]
    agreement = result["judge_agreement"]
    if agreement:
        lines += [
            f"- Correctness: {_rate(agreement['correct'])}",
            f"- Faithfulness: {_rate(agreement['faithful'])}",
            f"- Both: {_rate(agreement['both'])}",
            f"- Disagreements: {', '.join(agreement['disagreements']) or 'none'}",
        ]
    else:
        lines += ["Not measured yet. Fill in `human_review.csv`, then run the `agreement` command."]

    lines += [
        "",
        "## Limits",
        "",
        f"- Small dataset, and an index of only {meta['index_chunks']} chunks, so hit rate@4 is easy to reach.",
        "- One run. Answers can change between runs, so small differences are not meaningful.",
        "- Any expected source counts as a hit. Some facts appear in several chunks.",
        "- Correctness and faithfulness come from an LLM judge, which can be wrong.",
        "",
        "## Failures",
        "",
    ]
    failures = [r for r in result["records"] if metrics.is_failure(r)]
    if not failures:
        lines += ["None."]
    for r in failures:
        lines += [f"### {r['id']}: {r['grade']}", "", f"Question: {r['question']}", ""]
        if r["error"]:
            lines += [f"Error: `{r['error']}`", ""]
            continue
        lines += [_quote(r["answer"]), "", f"Reference: {r['reference_answer']}", ""]
        if r["verdict"]:
            lines += [f"- Unsupported: {claim}" for claim in r["verdict"]["unsupported_claims"]]
            lines += [f"- Judge: {r['verdict']['reasoning']}", ""]
        else:
            lines += [f"- Evaluator: {r['evaluator_feedback']}", ""]

    missed = [
        r for r in result["records"]
        if r["answerable"] and r.get("ranked_sources")
        and (metrics.first_relevant_rank(r["ranked_sources"], r["expected_sources"]) or 99) > 4
    ]
    lines += ["## Retrieval misses (not in the top 4)", ""]
    lines += [f"- {r['id']}: {r['question']} (got {', '.join(r['ranked_sources'][:4])})" for r in missed] or ["None."]
    return "\n".join(lines).rstrip() + "\n"
