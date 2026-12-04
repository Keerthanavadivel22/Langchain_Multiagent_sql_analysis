"""
Compatibility module.

The previous single-LLM/tool-calling graph used call_model().
The multi-agent graph now registers specialist nodes directly.
Keep this module so older imports do not fail.
"""
from agent.supervisor import supervisor_plan, finalize_response
from agent.sql_agent import sql_agent_node
from agent.analyst_agent import analyst_agent_node
from agent.visualization_agent import visualization_agent_node

# Legacy alias. New graph.py does not use this alias.
call_model = supervisor_plan
