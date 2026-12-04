
from langchain_ollama import ChatOllama


# Supervisor model
supervisor_llm = ChatOllama(
    model="qwen2.5:3b",
    temperature=0
)


# SQL specialist model
sql_llm = ChatOllama(
    model="qwen2.5-coder:3b",
    temperature=0
)


# Data analyst model
analyst_llm = ChatOllama(
    model="qwen2.5:3b",
    temperature=0
)


# Visualization planning model
visualization_llm = ChatOllama(
    model="qwen2.5:3b",
    temperature=0
)
