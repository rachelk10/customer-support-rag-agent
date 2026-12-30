from google.cloud import firestore

from models import AgentState

_db = None


def _doc(request_id: str):
    global _db
    if _db is None:
        _db = firestore.Client()
    return _db.collection("pending_requests").document(request_id)


def save(request_id: str, state: AgentState) -> None:
    _doc(request_id).set(state.model_dump(mode="json"))


def pop(request_id: str) -> AgentState | None:
    doc = _doc(request_id)
    snap = doc.get()
    if not snap.exists:
        return None
    doc.delete()
    return AgentState.model_validate(snap.to_dict())
