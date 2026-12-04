"""Optional parameterised query helpers. Keep read-only access enforced in sql_tools."""
def get_recent_orders_sql(limit: int = 10) -> str:
    if not 1 <= limit <= 2000:
        raise ValueError("limit must be between 1 and 2000")
    return (
        "SELECT order_id, customer_id, order_date, status "
        "FROM orders ORDER BY order_date DESC LIMIT " + str(limit)
    )
