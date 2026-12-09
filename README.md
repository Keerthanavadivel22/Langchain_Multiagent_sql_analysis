# SQL Data Analyst – LangGraph + Streamlit

Ask questions about your MySQL database in plain English. A LangGraph workflow
(Supervisor → SQL Agent → Analyst → Visualization → Final Response) answers with
tables, insights and Datawrapper charts, remembers the conversation, and stores
every chat in MySQL.

## Quick start
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # fill in DB_* (and DATAWRAPPER_API_TOKEN if you want charts)
ollama pull qwen2.5:3b && ollama pull qwen2.5-coder:3b
python scripts/healthcheck.py   # verifies MySQL, tables, checkpointer, Ollama
streamlit run app.py            # web app   (or: python main.py  for the CLI)
```
Requires Python 3.10+, MySQL 8.0.19+ (or MariaDB 10.7+) and a running Ollama.

## Memory
| Kind | Where | What |
|---|---|---|
| Short-term | LangGraph checkpointer (`PyMySQLSaver`, tables created automatically) | Conversation + last result set of each chat, so "plot that as a pie chart" or "same for 2024" work |
| Long-term | `sqa_memories` (per user, across chats) | Facts such as "amounts are in INR". Say *"remember that …"*, state a preference ("I prefer …", "always …"), or edit them in the sidebar. Injected into SQL / analyst / answer prompts |
| History | `sqa_threads`, `sqa_messages` | Every message plus its SQL, result rows and chart, so old chats re-open exactly as they were. Multiple chats: create, switch, rename, delete, export |
![alt text](image.png)