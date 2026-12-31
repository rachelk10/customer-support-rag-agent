from datetime import datetime, timezone

from google.cloud import firestore

from models import AgentState

_db = None


def _client():
    global _db
    if _db is None:
        _db = firestore.Client()
    return _db


def _doc(request_id: str):
    return _client().collection("pending_requests").document(request_id)


def save(request_id: str, state: AgentState) -> None:
    data = state.model_dump(mode="json")
    data["created_at"] = datetime.now(timezone.utc).isoformat()
    _doc(request_id).set(data)


def pop(request_id: str) -> AgentState | None:
    doc = _doc(request_id)
    snap = doc.get()
    if not snap.exists:
        return None
    data = snap.to_dict()
    data.pop("created_at", None)
    state = AgentState.model_validate(data)
    doc.delete()
    return state


def list_pending(limit: int = 50) -> list[dict]:
    """Pending requests, oldest first, with only what the staff page shows."""
    items = []
    for snap in _client().collection("pending_requests").limit(limit).stream():
        data = snap.to_dict()
        items.append({
            "request_id": snap.id,
            "message": data["request"]["message"],
            "category": (data.get("router_decision") or {}).get("category"),
            "suggested_reply": (data.get("worker_output") or {}).get("reply_text"),
            "created_at": data.get("created_at", ""),
        })
    return sorted(items, key=lambda item: item["created_at"])


def count_today() -> int:
    """Add one to today's message counter and return the new total."""
    day = datetime.now(timezone.utc).date().isoformat()
    ref = _client().collection("daily_usage").document(day)

    @firestore.transactional
    def add_one(transaction):
        snap = ref.get(transaction=transaction)
        total = (snap.to_dict() or {}).get("count", 0) + 1 if snap.exists else 1
        transaction.set(ref, {"count": total})
        return total

    return add_one(_client().transaction())
