-- Conversation history table.
-- LangGraph's PyMySQLSaver creates and manages its own checkpoint/write tables
-- when saver.setup() is called. Do not manually create those internal tables.

CREATE TABLE IF NOT EXISTS agent_conversation_history (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    thread_id VARCHAR(191) NOT NULL,
    role VARCHAR(32) NOT NULL,
    content LONGTEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_history_thread_created (thread_id, created_at, id)
) ENGINE=InnoDB;
