"""
Example integration. Adjust the import path for your actual graph builder.

Your graph should be compiled with the checkpointer:
    workflow.compile(checkpointer=checkpointer)
"""
from langchain_core.messages import HumanMessage

from persistence.mysql_checkpointer import mysql_checkpointer
from persistence.mysql_history import (
    ensure_history_table,
    save_message,
)


def run_question(build_graph, question: str, thread_id: str):
    ensure_history_table()
    save_message(thread_id, "user", question)

    config = {"configurable": {"thread_id": thread_id}}

    # The saver must remain open while the graph is invoked.
    with mysql_checkpointer() as checkpointer:
        graph = build_graph(checkpointer=checkpointer)
        result = graph.invoke(
            {"messages": [HumanMessage(content=question)]},
            config=config,
        )

    final_message = result["messages"][-1]
    answer = final_message.content
    save_message(thread_id, "assistant", answer)
    return answer
