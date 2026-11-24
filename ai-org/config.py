import os
from pathlib import Path
from dotenv import load_dotenv
try:
    from langchain_google_genai import ChatGoogleGenerativeAI
except ImportError:
    ChatGoogleGenerativeAI = Any = object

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
