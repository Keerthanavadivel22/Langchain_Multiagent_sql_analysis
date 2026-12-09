import pytest

from persistence import chats, long_term_memory as ltm, users


def test_users(sqlite_db):
    u = users.register("Alice", "supersecret")
    assert u["username"] == "alice"
    assert users.authenticate("alice", "supersecret")["id"] == u["id"]
    assert users.authenticate("alice", "wrong") is None
    assert users.authenticate("nobody", "x") is None
    with pytest.raises(ValueError):
        users.register("alice", "supersecret")
    with pytest.raises(ValueError):
        users.register("bob", "short")


def test_chats_isolation_and_artifacts(sqlite_db):
    a = users.register("alice", "supersecret"); b = users.register("bobby", "supersecret")
    t = chats.create_thread(a["id"], "Revenue by month " * 10)
    assert len(t["title"]) <= chats.TITLE_MAX
    chats.add_message(t["thread_id"], "user", "hi")
    chats.add_message(t["thread_id"], "assistant", "yo", {"sql_query": "SELECT 1", "chart": {"url": "u"}})
    msgs = chats.get_messages(a["id"], t["thread_id"])
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["artifacts"]["sql_query"] == "SELECT 1"
    assert chats.get_messages(b["id"], t["thread_id"]) == []          # other user sees nothing
    assert not chats.rename_thread(b["id"], t["thread_id"], "x")
    assert chats.rename_thread(a["id"], t["thread_id"], "New name")
    assert chats.list_threads(a["id"])[0]["title"] == "New name"
    assert "```sql" in chats.export_markdown("T", msgs)
    assert not chats.delete_thread(b["id"], t["thread_id"])
    assert chats.delete_thread(a["id"], t["thread_id"])
    assert chats.list_threads(a["id"]) == []


def test_memory(sqlite_db):
    ltm.put(1, "Amounts are in INR"); ltm.put(1, "amounts are in inr")   # duplicate collapses
    ltm.put(1, "Fiscal year starts in April"); ltm.put(2, "other user")
    assert len(ltm.list_memories(1)) == 2
    assert "INR" in ltm.render_for_prompt(1, "revenue")
    assert "other user" not in ltm.render_for_prompt(1)
    item = ltm.list_memories(1)[0]
    assert not ltm.delete(2, item["id"]) and ltm.delete(1, item["id"])


def test_schema_file_splits_into_clean_statements():
    from pathlib import Path
    text = "\n".join(l for l in Path("persistence/schema.sql").read_text().splitlines()
                     if not l.strip().startswith("--"))
    parts = [p.strip() for p in text.split(";") if p.strip()]
    assert len(parts) == 4 and all(p.startswith("CREATE TABLE IF NOT EXISTS sqa_") for p in parts)
