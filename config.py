import os
from pathlib import Path

from dotenv import load_dotenv

# 從專案根目錄的 .env 載入（不覆蓋已存在的 shell env vars）
load_dotenv(Path(__file__).resolve().parent / ".env")

# Ollama as OpenAI-compatible backend
os.environ.setdefault("OPENAI_API_BASE", "http://127.0.0.1:11434/v1")
os.environ.setdefault("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")
os.environ.setdefault("OPENAI_API_KEY", "ollama")
os.environ.setdefault("OPENAI_MODEL", "qwen3-coder:30b")
os.environ.setdefault("EMBEDDING_MODEL", "nomic-embed-text:latest")
os.environ.setdefault("EMBEDDING_API_BASE", "http://127.0.0.1:11434/v1")
