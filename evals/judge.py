"""LLM judge: grades one answer against judge_rubric.md."""

from pathlib import Path

from pydantic import BaseModel

RUBRIC = (Path(__file__).parent / "judge_rubric.md").read_text(encoding="utf-8")


class Verdict(BaseModel):
    reasoning: str
    unsupported_claims: list[str]
    correct: bool
    declined: bool


def build_messages(row: dict, answer: str, retrieved: list[dict]) -> list[dict]:
    sources = "\n\n".join(f"[{doc['source']}]\n{doc['content']}" for doc in retrieved)
    user = (
        f"<question>\n{row['question']}\n</question>\n\n"
        f"<reference_answer>\n{row['reference_answer']}\n</reference_answer>\n\n"
        f"<retrieved_source_text>\n{sources or '(nothing was retrieved)'}\n</retrieved_source_text>\n\n"
        f"<agent_answer>\n{answer}\n</agent_answer>"
    )
    return [{"role": "system", "content": RUBRIC}, {"role": "user", "content": user}]


def grade(client, model: str, row: dict, answer: str, retrieved: list[dict]) -> Verdict:
    # Calls OpenAI directly, not LLMService, so the judge stays the same
    # whichever model or provider the agent uses.
    response = client.responses.parse(
        model=model, input=build_messages(row, answer, retrieved), text_format=Verdict
    )
    if response.output_parsed is None:
        raise ValueError("The judge returned no structured output")
    return response.output_parsed
