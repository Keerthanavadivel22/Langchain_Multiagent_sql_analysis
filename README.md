# SQL Multi-Agent Data Analyst

## Introduction

The **SQL Multi-Agent Data Analyst** is an AI-powered application that lets you talk to a MySQL database in plain English.

Ask a question such as "Show monthly revenue" and specialised AI agents write and run the SQL, analyse the results and create charts. The app also supports user login, chat history and long-term memory.

## Quick Start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # fill in DB_* (and DATAWRAPPER_API_TOKEN if you want charts)
ollama pull qwen2.5:3b && ollama pull qwen2.5-coder:3b
python scripts/healthcheck.py   # verifies MySQL, tables, checkpointer, Ollama
streamlit run app.py            # web app   (or: python main.py  for the CLI)
```

Requires Python 3.10+, MySQL 8.0.19+ (or MariaDB 10.7+) and a running Ollama.

## Database

The application uses a MySQL database named `agentdb` with these tables:

| Table | Description |
|---|---|
| `customers` | Stores customer details and registration information. |
| `orders` | Stores customer order details and order dates. |
| `order_items` | Stores products, quantities, and unit prices for each order. |
| `products` | Stores product names and prices. |
| `categories` | Stores product category information. |
| `payments` | Stores payment dates, amounts, and payment methods. |

**Relationships**

- Customers → Orders (One-to-Many)
- Orders → Order Items (One-to-Many)
- Products → Order Items (One-to-Many)
- Categories → Products (One-to-Many)
- Orders → Payments (One-to-Many)

A separate application database stores user accounts, chat history, long-term memory and LangGraph checkpoints.

## Tech Stack

- Python
- LangChain and LangGraph
- Ollama (Qwen models)
- MySQL
- Streamlit
- Datawrapper
- Pandas

## Workflow

1. **Supervisor Agent:** Understands the question and decides which agents to run.
2. **SQL Agent:** Writes the SQL query, runs it on MySQL and fixes errors.
3. **Analyst Agent:** Explains the results, trends and insights.
4. **Visualization Agent:** Chooses a chart type and creates the chart with Datawrapper.
5. **Finalizer Agent:** Combines everything into the final answer.

`User Question → Supervisor → SQL Agent → Analyst Agent → Visualization Agent → Final Response`

The supervisor runs only the agents the question needs.

## Memory

| Kind | Where | What |
|---|---|---|
| Short-term | LangGraph checkpointer (`PyMySQLSaver`, tables created automatically) | Conversation and last result set of each chat, so "plot that as a pie chart" or "same for 2024" work |
| Long-term | `sqa_memories` (per user, across chats) | Facts such as "amounts are in INR". Say "remember that …", state a preference ("I prefer …", "always …"), or edit them in the sidebar. Injected into the SQL, analyst and answer prompts |
| History | `sqa_threads`, `sqa_messages` | Every message plus its SQL, result rows and chart, so old chats reopen exactly as they were. Multiple chats: create, switch, rename, delete, export |<img width="975" height="595" alt="0db87f84-8259-4ab2-8a44-dba4520f25ed" src="https://github.com/user-attachments/assets/01e0bf14-0037-4e5c-a250-91080b7dbae7" />


<img width="1344" height="678" alt="image" src="https://github.com/user-attachments/assets/7eeb77c4-7c51-4d82-9e81-0f6ee2af55ae" />

<img width="975" height="595" alt="image" src="https://github.com/user-attachments/assets/35c2b7fd-9c78-4100-a7fb-1f99741c9d74" />

