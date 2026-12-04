import os
from contextlib import contextmanager
from urllib.parse import quote_plus

from dotenv import load_dotenv
from langgraph.checkpoint.mysql.pymysql import PyMySQLSaver

load_dotenv(override=True)


def _mysql_uri():

    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "3306")

    user = os.getenv("DB_USER")
    password = os.getenv("DB_PASSWORD")
    database = os.getenv("DB_NAME")

    if not all([user, password, database]):
        raise RuntimeError("Missing MySQL environment variables.")

    user = quote_plus(user) # type: ignore
    password = quote_plus(password) # type: ignore
    database = quote_plus(database) # type: ignore

    return f"mysql://{user}:{password}@{host}:{port}/{database}"


@contextmanager
def mysql_checkpointer():

    with PyMySQLSaver.from_conn_string(_mysql_uri()) as saver:
        saver.setup()
        yield saver