from agent.sql_agent import sql_agent_node

questions = ["Analyze monthly revenue from payments"]
for question in questions:

    print("\n\nQUESTION:", question)

    result = sql_agent_node({
        "user_request": question
    })

    print("\nFINAL ANSWER:")
    print(result.get("analysis_result"))

    print("\nSQL ROWS:")
    print(len(result.get("sql_rows", [])))

    print("\nERRORS:")
    print(result.get("errors", []))