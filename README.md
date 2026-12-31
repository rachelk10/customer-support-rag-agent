# Customer Support RAG Agent

### Professional Overview

An AI customer support agent that answers questions about a course from its source material, checks its own answers, and hands difficult cases to a human.

It combines:  
- **FastAPI** for REST API exposure  
- **OpenAI** for structured LLM decision making and embeddings  
- **Retrieval-Augmented Generation (RAG)** for grounded answers from source material  
- **Human-in-the-loop (HITL)** escalation for sensitive cases and answers that fail evaluation  
- **Google Sign-In (OpenID Connect)** to protect the staff page and staff endpoints  
- **Cloud Firestore** to store requests waiting for a human and the daily usage counter  

---

## Key Capabilities

- **Intelligent request routing**: classifies incoming contact messages into `greeting`, `inquiry`, `bug`, `complaint`, `spam`, or `urgent_human`.
- **RAG-based knowledge grounding**: semantic search over course material with chunking, embeddings, and relevance ranking.
- **Structured LLM output**: uses Pydantic-driven structured responses for deterministic downstream processing.
- **Automated quality evaluation**: a second LLM call evaluates each response, with up to 3 retries before escalating to a human.
- **Bug report drafts**: turns bug messages into a structured issue draft (title, body, severity). It does not open an issue in GitHub.
- **Human review workflow**: staff can approve, edit, or reject waiting requests on a web page.
- **Staff authentication**: verifies Google ID tokens on the server and allows only the emails in `STAFF_EMAILS`.
- **Persistent review queue**: waiting requests are stored in Firestore, so they survive a server restart.
- **Usage limits**: 5 messages per minute per IP address, 200 messages per day in total, and 1,000 characters per message.
- **Modular agent graph**: clean node-based pipeline for Router → Worker → Evaluator → HITL → End.

---

## Architecture

The project is organized around a modular agent workflow:

1. **RouterNode**  
   - Uses LLM classification to determine request category and whether human review is required.
2. **WorkerNode**  
   - Executes the appropriate action based on routing, including RAG retrieval for inquiries and bug report generation for bug tickets.
3. **EvaluatorNode**  
   - Runs a second LLM pass to verify output quality and decide if retry or escalation is needed.
4. **HITLNode**  
   - Asks for approval in the terminal when using the CLI. In the API, the request is saved to Firestore and reviewed on the staff page.
5. **EndNode**  
   - Finalizes the response output after the pipeline completes.

### Authentication and storage

1. A customer sends a message to `POST /contact`. If it needs a human, the full agent state is saved in the Firestore collection `pending_requests`.
2. A staff member opens `/staff` and signs in with Google. The browser sends the Google ID token as a `Bearer` token.
3. The server verifies the token's signature, expiry, and audience (`GOOGLE_CLIENT_ID`), then checks that the email is verified and listed in `STAFF_EMAILS`. A missing or invalid token returns `401`; an account that is not on the list returns `403`.
4. Approving or rejecting the request removes it from the queue.

### Current limitations

- The approved reply is returned to the staff member's browser. It is not sent to the customer.
- The per-minute limit is kept in memory, so it is accurate only with a single server instance. The daily limit is stored in Firestore.
- Each message is answered separately, with no conversation history.

---

## Technology Stack

- `Python`  
- `FastAPI`  
- `OpenAI` Python client  
- `Pydantic` for strong typed models  
- `google-auth` for ID token verification  
- `google-cloud-firestore` for storage  
- `pytest` for tests  
- `React` and `TypeScript` for the separate chat widget  
- `Docker`  
- `python-dotenv` for config management  

---

## Project Structure

- `backend/app.py` — REST API entrypoint for contact routing, HITL approval, and RAG operations
- `backend/auth.py` — Google ID token verification and staff allowlist
- `backend/pending_store.py` — Firestore storage for waiting requests and the daily counter
- `backend/rate_limit.py` — per-minute and daily message limits
- `backend/index.html` — public chat page
- `backend/staff.html` — staff review page
- `backend/test_auth.py`, `backend/test_staff.py` — automated tests
- `backend/run.py` — CLI entrypoint for local workflow execution
- `backend/config.py` — runtime settings and environment configuration
- `backend/models.py` — domain definitions for router decisions, worker outputs, evaluator results, and approval state
- `backend/services/llm_service.py` — OpenAI integration, structured responses, text embeddings
- `backend/services/rag_service.py` — semantic chunking, embedding generation, vector search, and retrieval
- `backend/nodes/` — node implementations for routing, work execution, evaluation, human handoff, and finalization
- `backend/graph/workflow.py` — orchestrates the agent pipeline for the CLI
- `frontend/` — separate React chat widget

---

## Installation

1. Create and activate a Python virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. Install dependencies:

```powershell
pip install -r backend/requirements.txt
```

3. Create `backend/.env`:

```text
OPENAI_API_KEY=your_openai_key
OPENAI_MODEL=gpt-4o-mini
OPENAI_EMBEDDINGS_MODEL=text-embedding-3-large

GOOGLE_CLOUD_PROJECT=your_project_id
GOOGLE_CLIENT_ID=your_oauth_web_client_id
STAFF_EMAILS=first@example.com,second@example.com

# Optional, defaults shown
RATE_LIMIT_PER_MINUTE=5
DAILY_MESSAGE_LIMIT=200
```

4. Set up Google Cloud:

- Create a Firestore database in Native mode. `POST /contact` needs it for every message, because of the daily limit.
- Create an OAuth client ID of type "Web application" and add your site's address (for local use, `http://localhost` and `http://localhost:8000`) to the authorized JavaScript origins.
- Give the local server access to Firestore:

```powershell
gcloud auth application-default login
```

---

## Running the Platform

### API server

```powershell
cd backend
uvicorn app:app --reload --env-file .env
```

Then open `http://localhost:8000/` for the chat page or `http://localhost:8000/staff` for the staff page.

### React chat widget (optional)

```powershell
cd frontend
npm install
npm run dev -- --host 0.0.0.0
```

The frontend chat widget connects to `http://localhost:8000` by default. Set `VITE_API_BASE_URL` to change it.

### CLI workflow

```powershell
cd backend
python run.py "Your incoming customer message here"
```

The CLI needs only the OpenAI settings.

---

## Tests

```powershell
cd backend
python -m pytest
```

The 12 tests cover staff authentication (`401` and `403` cases), access to the review queue, rate limits, message length, and the two web pages. Google sign-in, Firestore, and the agent itself are replaced with test doubles, so the tests do not check answer quality or a real Firestore connection. `backend/conftest.py` sets dummy environment values, so no real keys are needed and no paid calls are made.

---

## CI/CD

`.github/workflows/ci-cd.yml` runs the tests on every push and pull request. A push to `main` also deploys to Cloud Run, but only if the tests pass.

- **No stored keys**: GitHub signs in to Google Cloud with Workload Identity Federation. Google Cloud accepts only push events from the `main` branch of this repository.
- **Separate deployer account**: it can deploy the service, but it cannot change who is allowed to access it.
- **Pull requests**: they run only the tests and get no cloud credentials, including pull requests from forks.
- **Settings**: the workflow sets the service account, port, and `max-instances=1`. Environment variables, the secret, and public access are kept from the running service.
- **Check after deploy**: `/health` must return `200`, and `/pending` without a token must return `401`. If not, the job fails, but the new revision is already live and must be rolled back manually.

---

## Docker Support

### Build the image

```powershell
docker build -t agent-evaluation .
```

### Run the container

```powershell
docker run --rm -p 8000:8000 --env-file backend/.env agent-evaluation
```

### Or use Docker Compose

```powershell
docker compose up --build
```

> Both options read `backend/.env`. The container also needs Google credentials for Firestore: use a service account when running on Google Cloud, or mount a credentials file and set `GOOGLE_APPLICATION_CREDENTIALS` when running locally.

---

## Endpoints

| Endpoint | Access | Purpose |
| --- | --- | --- |
| `GET /` | Public | Chat page |
| `GET /health` | Public | Health check |
| `POST /contact` | Public, rate limited | Send a message to the agent |
| `GET /staff` | Public page, sign-in required for data | Staff review page |
| `GET /pending` | Staff | List waiting requests |
| `POST /contact/{request_id}/approve` | Staff | Approve, edit, or reject a request |
| `POST /rag/index` | Staff | Rebuild the semantic index |
| `POST /rag/query` | Staff | Retrieve the most relevant course material |

---

## Why This Project Stands Out

- **Advanced AI orchestration**: the system uses multiple LLM phases to route, generate, and verify output.
- **Grounded responses**: RAG retrieval bases answers on real course content and reduces hallucination.
- **Safety-first design**: human fallback is embedded into the workflow for uncertain or sensitive cases.
- **Engineering maturity**: typed models, structured outputs, and clear separation of concerns keep the codebase maintainable.

---

## Hiring-Focused Takeaways

If you are evaluating this project for recruitment, note that it demonstrates:

- Practical experience with modern AI and LLM integration
- Capability to build modular, maintainable agent systems
- Understanding of retrieval-augmented generation and semantic search
- Ability to design safe workflows with human oversight
- Strong API-first thinking and clean architecture

---

## Future Enhancements

Potential next steps include:

- sending the approved reply back to the customer  
- extending RAG storage to a real vector database  
- supporting multiple LLM providers with fallbacks  
- adding logging / telemetry for production observability

---

## License

This repository is provided for technical evaluation and demonstration purposes.
