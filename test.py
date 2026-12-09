from agent.intent import classify

tests = [
    "Hello",
    "Show all database tables",
    "Show top 10 customers",
    "Analyze monthly revenue",
    "Create a bar chart of sales",
    "Analyze these results",
    "Show top 5 products by revenue",
]

for question in tests:
    result = classify(
        question,
        has_previous_data=True
    )

    print(f"\nQuestion: {question}")
    print(result)