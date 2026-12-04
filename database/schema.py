from database.connection import get_connection

'''
All tables
All columns
Data types
Nullable information
Primary keys
Foreign key relationships
'''


def get_database_schema():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    schema = {}

    try:
        cursor.execute("SHOW FULL TABLES WHERE Table_type = 'BASE TABLE'")
        table_rows = cursor.fetchall()
        table_names = [row[list(row.keys())[0]] for row in table_rows]

        for table in table_names:
            cursor.execute(f"SHOW COLUMNS FROM `{table}`")
            columns = cursor.fetchall()

            cursor.execute(
                """
                SELECT COLUMN_NAME
                FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = %s
                  AND CONSTRAINT_NAME = 'PRIMARY'
                ORDER BY ORDINAL_POSITION
                """,
                (table,),
            )
            primary_keys = [row["COLUMN_NAME"] for row in cursor.fetchall()]

            cursor.execute(
                """
                SELECT COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME
                FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = %s
                  AND REFERENCED_TABLE_NAME IS NOT NULL
                ORDER BY ORDINAL_POSITION
                """,
                (table,),
            )
            foreign_keys = cursor.fetchall()

            schema[table] = {
                "columns": [
                    {
                        "name": col["Field"],
                        "type": col["Type"],
                        "nullable": col["Null"] == "YES",
                        "key": col["Key"],
                    }
                    for col in columns
                ],
                "primary_keys": primary_keys,
                "foreign_keys": [
                    {
                        "column": fk["COLUMN_NAME"],
                        "references_table": fk["REFERENCED_TABLE_NAME"],
                        "references_column": fk["REFERENCED_COLUMN_NAME"],
                    }
                    for fk in foreign_keys
                ],
            }

        return schema
    finally:
        cursor.close()
        conn.close()
