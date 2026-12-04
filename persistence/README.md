# MySQL persistence folder

This folder provides:
1. Conversation-history CRUD using your existing `mysql.connector` connection.
2. LangGraph checkpoint persistence using `langgraph-checkpoint-mysql` + PyMySQL.
3. A graph integration example.

## Important driver distinction

Your existing application can continue using `mysql.connector` for business queries
and conversation history. However, the currently documented third-party
`langgraph-checkpoint-mysql` package does **not** support `mysql.connector`.
It supports PyMySQL for synchronous operation, so PyMySQL is used only by the
LangGraph checkpoint saver. Both drivers can connect to the same MySQL database.

Package reference:
https://pypi.org/project/langgraph-checkpoint-mysql/

The package requires MySQL >= 8.0.19 (or MariaDB >= 10.7.1).
The package documentation says to call `setup()` on first use.

## Install

```bash
pip install "langgraph-checkpoint-mysql[pymysql]"
pip install PyMySQL
```

Keep your existing dependencies:
```bash
pip install mysql-connector-python python-dotenv langgraph
```

## Environment variables

Use your existing DB settings if available:
```env
DB_HOST=localhost
DB_PORT=3306
DB_USER=your_mysql_user
DB_PASSWORD=your_mysql_password
DB_NAME=agentdb
```

Optional separate checkpoint database credentials:
```env
CHECKPOINT_DB_HOST=localhost
CHECKPOINT_DB_PORT=3306
CHECKPOINT_DB_USER=your_mysql_user
CHECKPOINT_DB_PASSWORD=your_mysql_password
CHECKPOINT_DB_NAME=agentdb
```

Never commit `.env`. Add it to `.gitignore`.

## Required existing connection contract

`app/database/connection.py` must expose:
```python
def get_connection():
    return mysql.connector.connect(
        host=...,
        user=...,
        password=...,
        database=...
    )
```
The history functions expect this function to return a fresh connection.

## Create the history table

```python
from app.persistence.mysql_history import ensure_history_table
ensure_history_table()
```

## Compile your graph with persistence

```python
from app.persistence.mysql_checkpointer import mysql_checkpointer
from app.agent.graph import build_graph

with mysql_checkpointer() as checkpointer:
    graph = build_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "conversation-001"}}
    result = graph.invoke(
        {"messages": [HumanMessage(content="Show total sales")]},
        config=config,
    )
```

Your graph builder must accept a checkpointer:
```python
def build_graph(checkpointer=None):
    workflow = StateGraph(AgentState)
    # add nodes and edges ...
    return workflow.compile(checkpointer=checkpointer)
```

Reuse the same `thread_id` for follow-up messages in the same conversation.
Use a different `thread_id` for a new conversation.

## Conversation history vs checkpoint

- `agent_conversation_history` is a simple readable audit/history table.
- LangGraph checkpoint tables store full graph state, including messages and node
  state needed to resume a thread.
- They are related but not interchangeable. Do not manually edit LangGraph's
  internal checkpoint tables.

## Notes

- This integration is synchronous. Do not use `.ainvoke()` with this synchronous
  saver; use `.invoke()` unless you configure an async saver.
- For production, add authentication/authorization around thread IDs and consider
  retention, encryption, and backups.
- Test with a development database before connecting to important data.
