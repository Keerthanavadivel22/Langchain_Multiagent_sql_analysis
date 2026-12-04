# Agent prompts

Copy this folder into `app/prompts/`.

Files:
- `supervisor_prompt.py`: task routing and final response rules.
- `sql_prompt.py`: read-only SQL generation rules.
- `analyst_prompt.py`: result interpretation rules.
- `visualization_prompt.py`: chart planning rules.

Example:
```python
from app.prompts.sql_prompt import SQL_AGENT_SYSTEM_PROMPT
```

Prompts guide model behaviour; they are not security controls. Continue validating
SQL in Python and use a least-privilege MySQL account.
