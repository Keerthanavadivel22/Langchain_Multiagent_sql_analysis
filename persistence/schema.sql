-- Application tables (created automatically on first start, safe to re-run).
-- All names start with "sqa_" so the SQL agent can never see or query them.
-- LangGraph's own checkpoint tables are created by PyMySQLSaver.setup().

CREATE TABLE IF NOT EXISTS sqa_users (
    id            BIGINT AUTO_INCREMENT PRIMARY KEY,
    username      VARCHAR(64)  NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at    DATETIME     NOT NULL,
    last_login_at DATETIME     NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS sqa_threads (
    thread_id  CHAR(36)     NOT NULL PRIMARY KEY,
    user_id    BIGINT       NOT NULL,
    title      VARCHAR(200) NOT NULL,
    created_at DATETIME     NOT NULL,
    updated_at DATETIME     NOT NULL,
    INDEX idx_threads_user_updated (user_id, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS sqa_messages (
    id         BIGINT AUTO_INCREMENT PRIMARY KEY,
    thread_id  CHAR(36)    NOT NULL,
    role       VARCHAR(16) NOT NULL,
    content    LONGTEXT    NOT NULL,
    artifacts  LONGTEXT    NULL,
    created_at DATETIME    NOT NULL,
    INDEX idx_messages_thread (thread_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS sqa_memories (
    id         BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id    BIGINT       NOT NULL,
    namespace  VARCHAR(64)  NOT NULL,
    mem_key    VARCHAR(64)  NOT NULL,
    content    TEXT         NOT NULL,
    created_at DATETIME     NOT NULL,
    updated_at DATETIME     NOT NULL,
    UNIQUE KEY uq_user_ns_key (user_id, namespace, mem_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
