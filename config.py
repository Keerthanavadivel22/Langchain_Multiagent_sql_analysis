"""Central configuration.

Everything is read from environment variables (or a local ``.env`` file) so no
module hard-codes model names, credentials or limits.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()

# Tables the SQL agent must never see or query (application / LangGraph storage).
HIDDEN_TABLE_PREFIXES = ("sqa_",)
HIDDEN_TABLES = frozenset({
    "checkpoints", "checkpoint_blobs", "checkpoint_writes",
    "checkpoint_migrations", "agent_conversation_history", "agent_conversations",
})


def _str(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


def _int(name: str, default: int) -> int:
    try:
        return int(_str(name, str(default)))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    value = _str(name, "")
    if not value:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def _choice(name: str, default: str, allowed: set[str]) -> str:
    value = _str(name, default).lower()
    return value if value in allowed else default


@dataclass(frozen=True)
class DBConfig:
    host: str
    port: int
    user: str
    password: str
    database: str

    def missing(self) -> list[str]:
        return [
            label for label, value in (
                ("user", self.user), ("password", self.password),
                ("database", self.database),
            ) if not value
        ]


@dataclass(frozen=True)
class Settings:
    # MySQL: business data (use a READ-ONLY account) and app storage
    data_db: DBConfig
    app_db: DBConfig
    db_pool_size: int
    sql_max_rows: int
    sql_timeout_s: int
    # Ollama
    ollama_base_url: str
    llm_model: str
    sql_model: str
    llm_num_ctx: int
    llm_keep_alive: str
    llm_timeout_s: int
    # Workflow behaviour
    supervisor_mode: str      # rules | llm
    viz_planner: str          # rules | llm
    finalizer_mode: str       # auto | llm
    sql_max_iterations: int
    sql_early_stop: bool
    history_turns: int
    max_stored_messages: int
    schema_ttl_s: int
    allowed_databases: frozenset
    schema_prompt_max_chars: int
    preview_rows: int
    # Integrations / app
    datawrapper_token: str
    auth_enabled: bool
    allow_signup: bool
    checkpointer: str         # mysql | memory


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    data_db = DBConfig(
        host=_str("DB_HOST", "localhost"),
        port=_int("DB_PORT", 3306),
        user=_str("DB_USER"),
        password=os.getenv("DB_PASSWORD", ""),
        database=_str("DB_NAME"),
    )
    # App storage defaults to the same server/credentials; set APP_DB_* to
    # keep chats, users and checkpoints in a separate (writable) database.
    app_db = DBConfig(
        host=_str("APP_DB_HOST", data_db.host),
        port=_int("APP_DB_PORT", data_db.port),
        user=_str("APP_DB_USER", data_db.user),
        password=os.getenv("APP_DB_PASSWORD", data_db.password),
        database=_str("APP_DB_NAME", data_db.database),
    )
    return Settings(
        data_db=data_db,
        app_db=app_db,
        db_pool_size=max(2, min(_int("DB_POOL_SIZE", 8), 32)),
        sql_max_rows=max(1, _int("SQL_MAX_ROWS", 2000)),
        sql_timeout_s=max(1, _int("SQL_TIMEOUT_SECONDS", 30)),
        ollama_base_url=_str("OLLAMA_BASE_URL", "http://localhost:11434"),
        llm_model=_str("LLM_MODEL", "qwen2.5:3b"),
        sql_model=_str("SQL_MODEL", "qwen2.5-coder:3b"),
        llm_num_ctx=_int("LLM_NUM_CTX", 4096),
        llm_keep_alive=_str("LLM_KEEP_ALIVE", "30m"),
        llm_timeout_s=_int("LLM_TIMEOUT_SECONDS", 180),
        supervisor_mode=_choice("SUPERVISOR_MODE", "rules", {"rules", "llm"}),
        viz_planner=_choice("VIZ_PLANNER", "rules", {"rules", "llm"}),
        finalizer_mode=_choice("FINALIZER_MODE", "auto", {"auto", "llm"}),
        sql_max_iterations=max(2, _int("SQL_MAX_ITERATIONS", 6)),
        sql_early_stop=_bool("SQL_EARLY_STOP", True),
        history_turns=max(0, _int("HISTORY_TURNS", 6)),
        max_stored_messages=max(4, _int("MAX_STORED_MESSAGES", 30)),
        schema_ttl_s=max(0, _int("SCHEMA_TTL_SECONDS", 600)),
        allowed_databases=frozenset(
            n.strip().lower() for n in os.getenv("DATA_DB_ALLOWED", "").split(",") if n.strip()),
        schema_prompt_max_chars=max(1000, _int("SCHEMA_PROMPT_MAX_CHARS", 6000)),
        preview_rows=max(3, _int("LLM_PREVIEW_ROWS", 20)),
        datawrapper_token=_str("DATAWRAPPER_API_TOKEN"),
        auth_enabled=_bool("AUTH_ENABLED", True),
        allow_signup=_bool("ALLOW_SIGNUP", True),
        checkpointer=_choice("CHECKPOINTER", "mysql", {"mysql", "memory"}),
    )


_logging_ready = False


def setup_logging() -> None:
    """Show the agents' step-by-step log in the terminal (and in LOG_FILE if set).

    LOG_LEVEL=INFO (default) | DEBUG | WARNING.  Safe to call repeatedly.
    """
    global _logging_ready
    if _logging_ready:
        return
    import logging

    level = getattr(logging, _str("LOG_LEVEL", "INFO").upper(), logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    handlers: list = [logging.StreamHandler()]
    log_file = _str("LOG_FILE")
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    for name in ("agent", "services", "models", "tools", "persistence", "database", "ui"):
        logger = logging.getLogger(name)
        logger.setLevel(level)
        logger.propagate = False
        for handler in handlers:
            handler.setFormatter(formatter)
            logger.addHandler(handler)
    _logging_ready = True
