from uuid import uuid4

from langchain_core.messages import HumanMessage

from agent.graph import build_graph


def main():

    print("Autonomous Multi-Agent SQL Data Analyst")
    print("Type 'exit' to stop.")

    # Compile graph without a checkpointer
    graph = build_graph()

    thread_id = str(uuid4())

    while True:

        user_input = input("\nYou: ").strip()

        if user_input.lower() == "exit":
            print("Goodbye!")
            break

        if not user_input:
            continue

        try:
            result = graph.invoke({
                "messages": [HumanMessage(content=user_input)],
                "user_request": user_input
            })

            print("\nAssistant:")
            print(result.get("final_answer", "No response generated."))

        except Exception as e:
            print(f"\nError: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()