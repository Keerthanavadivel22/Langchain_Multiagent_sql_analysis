START
  |
  v
+--------+
|  LLM   |
+--------+
    |
    | Tool needed?
    |
   Yes -------------------+
    |                     |
    v                     |
+---------+               |
|  TOOLS  |               |
+---------+               |
    |                     |
    +----------->---------+
              |
              v
            LLM
              |
         No Tool Call
              |
              v
             END
























# SQL Data Analyst Agent

A local SQL + Python data-analysis agent using MySQL, Ollama, LangChain tools and LangGraph.
It can inspect the database schema, run read-only SQL queries, summarize query results,
and create charts from SQL result sets.

## 1. Requirements

- Python 3.10+
- MySQL server with a database such as `agentdb`
- Ollama installed and running

## 2. Setup

```bash
python -m venv env
# Windows PowerShell:
env\Scripts\Activate.ps1
# macOS/Linux:
source env/bin/activate

pip install -r requirements.txt
```

Copy `.env.example` to `.env` and enter your own MySQL credentials.
Do not commit `.env` or share it.

Pull a local model:

```bash
ollama pull llama3.2:3b
```

Start Ollama if it is not already running, then run:

```bash
python main.py
```

## 3. MySQL permissions

Prefer a dedicated read-only account rather than `root`. Run as a MySQL administrator,
replacing the password with a new strong password:

```sql
CREATE USER 'analyst_readonly'@'localhost' IDENTIFIED BY 'CHANGE_TO_A_STRONG_PASSWORD';
GRANT SELECT, SHOW VIEW ON agentdb.* TO 'analyst_readonly'@'localhost';
FLUSH PRIVILEGES;
```

Then put that account's details in `.env`.

## 4. Example questions

- List the tables and columns in my database.
- Show total revenue by month.
- Find the top 10 customers by total order value.
- Compare sales by product category and create a bar chart.
- Show the monthly trend of orders as a line chart.
- Calculate average, minimum and maximum values for `amount` in the `orders` table.

Use actual table and column names from your database.

## 5. Safety notes

- The SQL tool accepts one read-only `SELECT` or `WITH ... SELECT` statement.
- It rejects multiple statements and common write/DDL commands.
- It applies a row limit.
- Use a MySQL account that has only SELECT privileges. Application-side validation is
  an additional safeguard, not a substitute for database permissions.
- The LLM's SQL may be incorrect. Review important results and queries.

## 6. Visualization

The chart tool executes a read-only SQL query, then uses Pandas and Matplotlib to save
a chart under `outputs/charts/`. It returns the chart file path.
Supported chart types: `bar`, `line`, `scatter`, `hist`.
