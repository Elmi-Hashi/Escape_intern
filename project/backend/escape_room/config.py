import os
from openai import OpenAI

# Env (optional):
#   export LLM_BASE_URL="http://localhost:1234/v1"
#   export LLM_API_KEY="local"
#   export LLM_MODEL="deepseek-r1-distill-qwen-14b"

BASE_URL = os.getenv("LLM_BASE_URL")  # e.g. http://localhost:1234/v1
API_KEY = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", "local"))
MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

client = OpenAI(api_key=API_KEY, base_url=BASE_URL) if BASE_URL else OpenAI(api_key=API_KEY)

LOG_FILE = "game_log.json"

# MCP image generation server (runs on remote machine, set via MCP_SERVER_URL env var)
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "")
MCP_IMAGE_ENABLED = bool(MCP_SERVER_URL) and os.getenv("MCP_IMAGE_ENABLED", "true").lower() == "true"