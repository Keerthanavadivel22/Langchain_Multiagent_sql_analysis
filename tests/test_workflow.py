"""End-to-end graph run with a fake LLM, fake SQL and in-memory checkpointer."""
import json

import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from agent import sql_agent, visualization_agent
from agent.graph import build_graph
from models import ollama_models
from persistence import users

DATA = {"success": True, "query": "SELECT month, total_revenue FROM x", "columns": ["month", "total_revenue"],
        "rows": [["2024-01", 100], ["2024-02", 150], ["2024-03", 120]], "row_count": 3, "truncated": False}


@pytest.fixture
def env(monkeypatch, sqlite_db):
    calls = []

    def fake_invoke(role, messages, retries=1):
        calls.append(role)
        if role == "sql":
            return json.dumps({"action": "execute_sql", "arguments": {"query": "SELECT month, total_revenue FROM x"}})
        if role == "analyst":
            return "Revenue peaked in February."
        return "Hello! Ask me a data question."

    monkeypatch.setattr(ollama_models, "invoke", fake_invoke)
    monkeypatch.setattr(sql_agent, "get_schema_text", lambda *a, **k: "x(month, total_revenue)")
    monkeypatch.setattr("tools.sql_tools.run_select", lambda q: {k: v for k, v in DATA.items() if k != "success"})
    monkeypatch.setattr(visualization_agent, "datawrapper_available", lambda: True)
    monkeypatch.setattr(visualization_agent, "publish_datawrapper_chart",
                        lambda df, title, ctype: {"chart_id": "abc12", "public_url": "https://dw/abc12", "embed_url": ""})
    user = users.register("tester", "supersecret")
    return calls, user["id"], build_graph(InMemorySaver())


def run(graph, uid, text, **cfg):
    config = {"configurable": {"thread_id": "t1", "user_id": uid, **cfg}}
    out = {}
    for chunk in graph.stream({"messages": [HumanMessage(content=text)], "user_request": text}, config, stream_mode="updates"):
        for update in chunk.values():
            out.update({k: v for k, v in update.items() if k != "messages"})
    return out


def test_sql_only_makes_one_model_call(env):
    calls, uid, graph = env
    out = run(graph, uid, "Show monthly revenue", include_table=True)
    assert calls == ["sql"]                       # no supervisor / finalizer model calls
    assert out["sql_success"] and "| 2024-02 | 150 |" in out["final_answer"]


def test_analysis_and_chart(env):
    calls, uid, graph = env
    out = run(graph, uid, "Analyze monthly revenue and create a line chart")
    assert calls == ["sql", "analyst"]
    assert out["chart_type"] == "line" and out["chart_id"] == "abc12"
    assert "Revenue peaked" in out["final_answer"]


def test_followup_reuses_data_without_sql(env):
    calls, uid, graph = env
    run(graph, uid, "Show monthly revenue")
    calls.clear()
    out = run(graph, uid, "plot that as a pie chart")
    assert calls == [] and out["reused_data"] and out["chart_type"] == "pie"
    assert out["plan"] == ["visualization"]


def test_no_stale_chart_next_turn(env):
    _, uid, graph = env
    run(graph, uid, "Show monthly revenue as a line chart")
    out = run(graph, uid, "Show monthly revenue")
    assert not out.get("chart_url") and not out.get("chart_spec")


def test_memory_saved_and_used(env):
    calls, uid, graph = env
    out = run(graph, uid, "Remember that amounts are in INR")
    assert out["saved_memories"] == ["amounts are in INR"] and "Noted" in out["final_answer"]
    out = run(graph, uid, "Show monthly revenue")
    assert "INR" in out["user_context"]           # loaded from long-term memory in a later turn


def test_chart_fallback_when_datawrapper_off(env):
    _, uid, graph = env
    out = run(graph, uid, "chart monthly revenue", publish_charts=False)
    assert not out.get("chart_id") and out["chart_spec"]["rows"] and "switched off" in out["chart_spec"]["note"]


def test_sql_failure_reported(env, monkeypatch):
    calls, uid, graph = env
    monkeypatch.setattr("tools.sql_tools.run_select", lambda q: (_ for _ in ()).throw(RuntimeError("Unknown column")))
    out = run(graph, uid, "Show monthly revenue")
    assert not out["sql_success"] and "Unknown column" in out["final_answer"]


def test_chat_only_uses_model(env):
    calls, uid, graph = env
    out = run(graph, uid, "thanks!")
    assert calls == ["finalizer"] and out["plan"] == []


def test_show_tables_answered_from_schema_without_model(env, monkeypatch):
    calls, uid, graph = env
    schema = {"orders": {"columns": [{"name": "order_id"}, {"name": "customer_id"}], "primary_keys": ["order_id"],
                         "foreign_keys": [{"column": "customer_id", "references_table": "customers", "references_column": "id"}]}}
    monkeypatch.setattr("database.schema.get_database_schema", lambda force=False: schema)
    out = run(graph, uid, "Show me all tables in the database.")
    assert calls == [] and out["plan"] == []
    assert "**1 table**" in out["final_answer"] and "orders" in out["final_answer"] and "customers.id" in out["final_answer"]


def test_model_retries_with_penalty_after_repeat_abort(monkeypatch):
    from models import ollama_models as om

    used = []

    class Fake:
        def __init__(self, retry): self.retry = retry
        def invoke(self, messages):
            used.append(self.retry)
            if not self.retry:
                raise RuntimeError("prediction aborted, token repeat limit reached (status code: -1)")
            class R: content = '{"action":"final_answer"}'
            return R()

    monkeypatch.setattr(om, "get_llm", lambda role, loop_retry=False: Fake(loop_retry))
    monkeypatch.setattr(om.time, "sleep", lambda s: None)
    assert om.invoke("sql", ["hi"])
    assert used == [False, True]


def test_repeat_error_message_is_friendly(monkeypatch):
    from models import ollama_models as om
    err = om._translate(RuntimeError("prediction aborted, token repeat limit reached"), "sql")
    assert "repeating itself" in str(err)


def test_not_available_when_no_matching_table(env, monkeypatch):
    calls, uid, graph = env
    monkeypatch.setattr(ollama_models, "invoke", lambda role, messages, retries=1: json.dumps(
        {"action": "final_answer", "arguments": {"answer": "NOT_AVAILABLE: There is no employees table; tables are orders, customers."}}))
    out = run(graph, uid, "Show all employees")
    assert not out["sql_success"]
    assert "no employees table" in out["final_answer"]


def test_sql_agent_uses_selected_database(env, monkeypatch):
    from database import context
    calls, uid, graph = env
    seen = []
    monkeypatch.setattr(sql_agent, "get_schema_text", lambda *a, **k: seen.append(context.current_database()) or "x(a)")
    monkeypatch.setattr(context, "list_databases", lambda force=False: ["agentdb", "company_analytics_db"])
    monkeypatch.setattr(context, "default_database", lambda: "agentdb")
    run(graph, uid, "Show monthly revenue", database="company_analytics_db")
    assert seen and seen[0] == "company_analytics_db"
    context.set_database(None)
