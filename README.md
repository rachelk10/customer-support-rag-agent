# Customer Support RAG Agent

An AI agent that answers customer questions about a course from the course material, reviews each reply before sending it, and hands difficult cases to a human.

**[Try the live demo](https://support-bot-1022416401946.me-west1.run.app)**. It is a demo: it answers in Hebrew, treats each message separately (no conversation history), and is rate limited.

## How it works

```mermaid
flowchart LR
    C["Customer<br/>chat page"] -->|"POST /contact"| R["Router<br/>classifies the message"]
    R --> W["Worker<br/>writes a reply"]
    K[("Course material<br/>embeddings index")] -->|"RAG, inquiries only"| W
    W --> E["Evaluator<br/>reviews the output"]
    E -->|"failed, up to 3 retries"| W
    E -->|"passed"| A["Reply to customer"]
    E -->|"needs a human"| F[("Firestore<br/>pending requests")]
    F <--> S["Staff page<br/>approve, edit or reject"]
    G["Google sign-in<br/>and email allowlist"] -->|"protects"| S
```

1. **Router**: an LLM call classifies the message as `greeting`, `inquiry`, `bug`, `complaint`, `spam` or `urgent_human`.
2. **Worker**: for an inquiry, it retrieves the 4 most similar chunks of course material and writes a reply. For a bug, it drafts a structured report (title, body, severity). Spam is blocked, and `urgent_human` always goes to a human.
3. **Evaluator**: a second LLM call reviews replies and bug drafts. If the output still fails after 3 retries, the request goes to a human.
4. **Human handoff**: the request is saved in Firestore. Staff sign in with Google and approve, edit or reject it on the staff page.

Every LLM step returns a typed Pydantic object, so the code never parses free text.

**Stack:** Python, FastAPI, OpenAI API, Pydantic, Firestore, Google Sign-In, Docker, GitHub Actions, Cloud Run. There is also an optional chat widget in React and TypeScript.

## Evaluation

Only a small trial run has been done so far: 6 of the 50 questions. That is too few to draw conclusions about answer quality.

| Trial run, 2026-12-31 | Result |
| --- | --- |
| Agent model / judge model | `gpt-6-luna` / `gpt-6.2-sol` |
| Right source in the top 4 results | 3 of 4 |
| Answerable questions answered correctly | 2 of 4 |
| Unanswerable questions where the agent said it does not know | 2 of 2 |
| Answers with no unsupported claims | 6 of 6 |
| Median response time | 5.92 s |
| Full 50-question run | not measured yet |

The [trial report](evals/results/20261231-101907_gpt-6-luna/report.md) shows both wrong answers. The judge's grades have not been checked by hand yet.

**How it is measured:** [50 Hebrew questions](evals/dataset.jsonl), 35 that the course material answers and 15 that it does not. [The runner](evals/run_evals.py) sends each one through the same Router, Worker and Evaluator code as the API. Retrieval is scored by hit rate and MRR against the expected sources. A separate LLM judge grades correctness and faithfulness using [a written rubric](evals/judge_rubric.md), and a random sample can be graded by hand to check the judge.

**Limits:** the dataset is small, and the index has only 14 chunks, so finding the right one in the top 4 is fairly easy. Answers can change between runs, and the LLM judge can be wrong.

To run it from the repository root (this makes paid OpenAI calls and asks for confirmation first):

```powershell
python evals/run_evals.py run --limit 6
```

Leave out `--limit 6` to run all 50 questions.

## Design decisions

- **Separate service accounts**: the app runs as `support-bot-sa` and GitHub deploys as `github-deployer`, so each identity can be limited to what it needs.
- **Secret Manager**: the OpenAI key is kept out of the code, the image and the deploy workflow.
- **Workload Identity Federation instead of a stored key**: GitHub gets short-lived Google Cloud credentials for each deploy, so there is no long-lived key to leak.
- **Firestore instead of memory**: waiting requests and the daily message counter survive restarts and deploys.
- **At most one instance**: the per-minute rate limiter keeps its counts in memory, so a second instance would allow extra messages. The cost is limited scaling.

## Current limitations

- **An approved staff reply is not sent to the customer.** It is not stored either: approving or rejecting only removes the request from the queue.
- Answer quality has been measured only in a 6-question trial, where 2 of 4 answerable questions were answered correctly.
- The Evaluator does not see the retrieved course material, so it checks relevance and tone, not facts. A retry does not receive its feedback.
- The Router's confidence score and `requires_human` flag do not trigger a handoff. An inquiry reaches a human only through the Evaluator.
- Bug reports are drafts only. No GitHub issue is opened, and the draft is saved only if the request goes to a human.
- `POST /rag/index` writes the index to local disk, so on Cloud Run a rebuilt index is lost when the instance is replaced.

## Run it locally

You need Python (CI and Docker use 3.12), an OpenAI API key and a Google Cloud project.

1. Install the dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
```

2. Create `backend/.env`:

```text
OPENAI_API_KEY=your_openai_key
OPENAI_MODEL=gpt-6-luna
# Must match the model that built the saved index
OPENAI_EMBEDDINGS_MODEL=text-embedding-3-large

GOOGLE_CLOUD_PROJECT=your_project_id
GOOGLE_CLIENT_ID=your_oauth_web_client_id
STAFF_EMAILS=first@example.com,second@example.com

# Optional, defaults shown
RATE_LIMIT_PER_MINUTE=5
DAILY_MESSAGE_LIMIT=200
```

3. Set up Google Cloud:

- Create a Firestore database in Native mode. Every chat message needs it, because of the daily limit.
- Create an OAuth client ID of type "Web application", and add `http://localhost` and `http://localhost:8000` to its authorized JavaScript origins.
- Give the local server access to Firestore:

```powershell
gcloud auth application-default login
```

4. Start the server:

```powershell
cd backend
uvicorn app:app --reload --env-file .env
```

Open `http://localhost:8000/` for the chat page or `http://localhost:8000/staff` for the staff page. The search index is already in the repository, so there is nothing to build.

### Other ways to run it

**Command line**, from `backend/`. It needs only the OpenAI settings, and asks for human approval in the terminal:

```powershell
python run.py "Your customer message here"
```

**Docker**, from the repository root:

```powershell
docker compose up --build
```

The container reads `backend/.env`. It also needs Google credentials for Firestore: mount a credentials file and set `GOOGLE_APPLICATION_CREDENTIALS`.

**React chat widget**, with the API server already running. Set `VITE_API_BASE_URL` if the API is not at `http://localhost:8000`:

```powershell
cd frontend
npm install
npm run dev
```

## API

| Endpoint | Access | Purpose |
| --- | --- | --- |
| `GET /` | Public | Chat page |
| `GET /health` | Public | Health check |
| `POST /contact` | Public, rate limited | Send a message to the agent |
| `GET /staff` | Public page, sign-in required for data | Staff review page |
| `GET /pending` | Staff | List waiting requests |
| `POST /contact/{request_id}/approve` | Staff | Approve, edit or reject a request |
| `POST /rag/index` | Staff | Rebuild the search index |
| `POST /rag/query` | Staff | Return the most relevant course material |

- **Staff access**: the server verifies the Google ID token, then checks that the email is verified and listed in `STAFF_EMAILS`. A missing or invalid token returns `401`, and an account that is not on the list returns `403`.
- **Default limits**: 5 messages per minute per IP address, 200 messages per day in total, and 1,000 characters per message.

## Tests and deployment

```powershell
cd backend
python -m pytest
```

The tests cover staff access, the review queue, rate limits, the web pages and the evaluation code. OpenAI, Google sign-in and Firestore are replaced with test doubles, so no keys are needed and no paid calls are made. They do not check answer quality.

[The CI/CD workflow](.github/workflows/ci-cd.yml) runs the tests on every push and pull request. A push to `main` also deploys to Cloud Run if the tests pass. Pull request runs cannot request Google Cloud credentials.

After a deploy, the workflow checks that `/health` returns `200` and that `/pending` without a token returns `401`. If a check fails, the job fails, but the new version is already live and must be rolled back by hand.

## Project structure

- `backend/app.py`: API and the agent loop
- `backend/nodes/`: Router, Worker, Evaluator, terminal approval and final output
- `backend/services/`: OpenAI calls and RAG
- `backend/auth.py`, `backend/rate_limit.py`, `backend/pending_store.py`: staff access, limits and Firestore storage
- `backend/index.html`, `backend/staff.html`: chat page and staff page
- `backend/run.py`, `backend/graph/workflow.py`: command-line version
- `backend/data/rag/`: course material and the search index
- `evals/`: evaluation dataset, runner, judge and metrics
- `frontend/`: optional React chat widget

## Next steps

- Send the approved reply to the customer
- Move the search index to a vector database
- Support more than one LLM provider, with fallbacks
- Add monitoring for production

## License

This repository is provided for technical evaluation and demonstration purposes.
