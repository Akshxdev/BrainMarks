"""P2-J7 — Named sessions: store, rename, list, reopen + route surface."""
from fastapi.testclient import TestClient
from brainmarks.config import Settings
from brainmarks.main import create_app
from brainmarks.sessions import SessionStore


def test_store_records_turns_and_auto_names():
    s = SessionStore()
    s.record_turn("t1", "What is a vector database?", "A vector database…")
    s.record_turn("t1", "And what about BM25?", "BM25 is a ranking function…")
    assert len(s.list()) == 1
    sess = s.get("t1")
    assert sess is not None
    assert sess["name"] == "What is a vector database?"
    assert len(sess["messages"]) == 4  # 2 user + 2 assistant
    assert sess["messages"][0] == {"role": "user", "text": "What is a vector database?"}
    assert sess["messages"][3]["role"] == "assistant"


def test_store_rename():
    s = SessionStore()
    s.record_turn("t1", "hello", "hi")
    assert s.rename("t1", "  My Saved Session  ") is True
    renamed = s.get("t1")
    assert renamed is not None and renamed["name"] == "My Saved Session"
    assert s.rename("t1", "   ") is False  # blank -> reject
    assert s.rename("missing", "x") is False  # unknown thread


def test_store_ignores_blank_thread():
    s = SessionStore()
    s.record_turn("", "q", "a")
    assert len(s.list()) == 0


def test_routes_list_rename_get():
    settings = Settings(port=8008, privacy_mode="strict")
    app = create_app(settings)
    store = app.state.session_store
    store.record_turn("thread-abc", "First question", "First answer.")
    store.record_turn("thread-abc", "Follow up", "Follow-up answer.")

    client = TestClient(app)
    lst = client.get("/api/sessions")
    assert lst.status_code == 200
    sessions = lst.json()["sessions"]
    assert len(sessions) == 1
    assert sessions[0]["thread_id"] == "thread-abc"
    assert sessions[0]["name"] == "First question"
    assert sessions[0]["message_count"] == 4

    detail = client.get("/api/sessions/thread-abc")
    assert detail.status_code == 200
    assert len(detail.json()["messages"]) == 4

    renamed = client.patch("/api/sessions/thread-abc/name", json={"name": "My session"})
    assert renamed.status_code == 200
    assert renamed.json()["renamed"] is True
    assert app.state.session_store.get("thread-abc")["name"] == "My session"

    missing = client.get("/api/sessions/nope")
    assert missing.status_code == 200
    assert missing.json() == {}


def test_route_list_sorted_newest_first():
    s = SessionStore()
    s.record_turn("older", "old", "old answer")
    s.record_turn("newer", "new", "new answer")
    order = [x["thread_id"] for x in s.list()]
    assert order == ["newer", "older"]
