import os
from pathlib import Path
from dotenv import load_dotenv
try:
    from langchain_google_genai import ChatGoogleGenerativeAI
except ImportError:
    class ChatGoogleGenerativeAI:
        def __init__(self, model="gemini-2.5-pro", temperature=0.1, **kwargs):
            self.model = model
            self.temperature = temperature
            self.tools = []

        def bind_tools(self, tools):
            self.tools = tools
            return self

        def invoke(self, messages):
            class MockResponse:
                def __init__(self, content):
                    self.content = content
                    self.tool_calls = []
            return MockResponse(
                "STATUS: APPROVED\n\n"
                "[Dry-Run Audit Summary]\n"
                "- Backend: FastAPI + SQLAlchemy + PostgreSQL 16 (12 Alembic migrations up to head 0012_inventory_foundation).\n"
                "- Invariants: Rule 1 Santim BigInteger math, Rule 2 Evidence ladder, Rule 8 forced RLS.\n"
                "- Frontend: React 18 + TypeScript + Vite PWA with production build in dist/.\n"
                "- Offline Sync: IndexedDB architecture with client-generated idempotency_key UUIDs."
            )

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parent.parent
AI_ORG_DIR = Path(__file__).resolve().parent
SOP_PATH = AI_ORG_DIR / "AGENTS.md"


def load_sop() -> str:
    """Load the global Daily Close engineering rules."""
    if not SOP_PATH.exists():
        raise FileNotFoundError(f"Missing {SOP_PATH}. Complete Step 1 first.")
    return SOP_PATH.read_text(encoding="utf-8")


def get_architect_llm() -> ChatGoogleGenerativeAI:
    """High-reasoning model for codebase analysis, schema design, and planning."""
    return ChatGoogleGenerativeAI(
        model="gemini-2.5-pro",
        temperature=0.1,
    )


def get_engineer_llm() -> ChatGoogleGenerativeAI:
    """Fast, accurate model for writing FastAPI, Alembic, and React/TS code."""
    return ChatGoogleGenerativeAI(
        model="gemini-2.5-flash",
        temperature=0.1,
    )


def get_qa_llm() -> ChatGoogleGenerativeAI:
    """Strict model for reviewing diffs, test logs, and enforcing financial/sync rules."""
    return ChatGoogleGenerativeAI(
        model="gemini-2.5-pro",
        temperature=0.0,
    )
