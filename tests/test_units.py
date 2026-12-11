import pytest

from agent import intent
from agent.action_parser import parse_agent_action
from tools.data_facts import dataset_facts, markdown_table
from tools.sql_tools import _apply_row_cap, validate_read_only_sql


# ---------- SQL validation ----------
@pytest.mark.parametrize("q", [
    "SELECT * FROM orders", "select 1;", "WITH t AS (SELECT 1) SELECT * FROM t",
    "SELECT REPLACE(name,'a','b') FROM customers", "SELECT 'DROP TABLE x' AS s",
    "SELECT a -- trailing comment\nFROM t",
])
def test_valid(q):
    assert validate_read_only_sql(q)

@pytest.mark.parametrize("q", [
    "DELETE FROM orders", "SELECT 1; DROP TABLE x", "SELECT /*! DROP TABLE x */ 1",
    "SELECT * FROM orders INTO OUTFILE '/tmp/x'", "SELECT SLEEP(10)",
    "SELECT * FROM sqa_users", "SELECT * FROM `sqa_users`", "SELECT * FROM mysql.user",
    "SELECT * FROM information_schema.tables", "SELECT * FROM checkpoints",
    "UPDATE a SET b=1", "SELECT 1 # hidden", "SELECT 'unterminated",
    "SELECT * FROM t FOR UPDATE", "",
])
def test_blocked(q):
    with pytest.raises(ValueError):
        validate_read_only_sql(q)

def test_comment_removed_from_executed_text():
    assert "--" not in validate_read_only_sql("SELECT a -- hi\nFROM t")

def test_row_cap():
    assert _apply_row_cap("SELECT * FROM t ORDER BY a", 100).endswith("LIMIT 101")
    assert _apply_row_cap("SELECT * FROM t LIMIT 5", 100) == "SELECT * FROM t LIMIT 5"
    assert _apply_row_cap("SELECT * FROM t LIMIT 5000", 100).startswith("SELECT * FROM (")


# ---------- intent ----------
def test_intent_basic():
    f = intent.classify("Show monthly revenue", False)
    assert not f["needs_chart"] and not f["needs_analysis"] and not f["chat_only"]
    f = intent.classify("Analyze revenue trends and create a line chart", False)
    assert f["needs_chart"] and f["needs_analysis"]

def test_intent_memory_and_chat():
    assert intent.extract_memory("Remember that amounts are in INR.") == "amounts are in INR"
    assert intent.extract_memory("My name is Ravi") == "My name is Ravi"
    assert intent.extract_memory("What is my name?") is None
    assert intent.classify("remember that FY starts in April", True)["chat_only"]
    assert intent.classify("thanks!", False)["chat_only"]
    assert intent.classify("what did I ask before?", True)["chat_only"]

def test_intent_followup_reuse():
    assert intent.classify("plot that as a pie chart", True)["reuse_data"]
    assert not intent.classify("plot that as a pie chart", False)["reuse_data"]
    assert not intent.classify("chart revenue by month", True)["reuse_data"]
    assert intent.classify("why did it drop?", True)["reuse_data"]


# ---------- action parser ----------
def test_parser():
    a = parse_agent_action('```json\n{"action":"execute_sql","arguments":{"query":"SELECT 1"}}\n```')
    assert a["arguments"]["query"] == "SELECT 1"
    assert parse_agent_action('Sure! {"action":"execute_sql","query":"SELECT 2"}')["arguments"]["query"] == "SELECT 2"
    for bad in ["", "no json", '{"action":"drop"}', '{"action":"execute_sql","arguments":{}}']:
        with pytest.raises(ValueError):
            parse_agent_action(bad)


# ---------- data facts ----------
def test_facts_and_table():
    ds = {"columns": ["month", "revenue"], "rows": [["2024-01", 100], ["2024-02", 150], ["2024-03", 120]]}
    facts = dataset_facts(ds)
    assert "total=370" in facts and "+50.0%" in facts and "-20.0%" in facts
    assert "max at '2024-02'" in facts
    t = markdown_table(ds["columns"], ds["rows"], 2)
    assert "| 2024-01 | 100 |" in t and "first 2 of 3" in t


def test_schema_questions_detected():
    for q in ["Show me all tables in the database.", "list tables", "What columns does orders have?",
              "describe the schema"]:
        assert intent.classify(q, False)["schema"], q
    for q in ["Show monthly revenue", "Top 5 customers by spending", "count the orders table rows per customer"]:
        assert not intent.classify(q, False)["schema"], q


def test_prefers_charts_note():
    from agent import intent
    assert intent.prefers_charts("- i prefer charts with every possible question")
    assert intent.prefers_charts("- always show a chart")
    assert not intent.prefers_charts("- i work in sales")
    assert not intent.prefers_charts("- no charts please")


def test_database_context_and_cross_db_guard(monkeypatch):
    import pytest
    from database import context
    from tools import sql_tools

    monkeypatch.setattr(context, "list_databases", lambda force=False: ["shop", "hr"])
    context.set_database("shop")
    assert context.current_database() == "shop"
    sql_tools._reject_other_databases("SELECT * FROM customers")
    with pytest.raises(ValueError):
        sql_tools._reject_other_databases("SELECT * FROM hr.employees")
    with pytest.raises(ValueError):
        sql_tools._reject_other_databases("SELECT * FROM `hr`.`employees`")
    sql_tools._reject_other_databases("SELECT * FROM shop.customers")
    monkeypatch.setattr(context, "default_database", lambda: "shop")
    assert context.resolve_database("HR") == "hr"
    assert context.resolve_database("mysql; DROP") == "shop"
    context.set_database(None)
