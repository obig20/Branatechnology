try:
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
except ImportError:
    class Message:
        def __init__(self, content, **kwargs):
            self.content = content
            for k, v in kwargs.items():
                setattr(self, k, v)
    class HumanMessage(Message): pass
    class SystemMessage(Message): pass
    class ToolMessage(Message): pass

try:
    from config import get_architect_llm, get_engineer_llm, get_qa_llm, load_sop
    from tools import ARCHITECT_TOOLS, ENGINEER_TOOLS, QA_TOOLS
except ImportError:
    from .config import get_architect_llm, get_engineer_llm, get_qa_llm, load_sop
    from .tools import ARCHITECT_TOOLS, ENGINEER_TOOLS, QA_TOOLS


def _run_tool_loop(llm, tools: list, system_prompt: str, task_prompt: str, max_steps: int = 15) -> str:
    """Execute a tool-calling agent loop until the agent produces its final report."""
    tool_map = {t.name: t for t in tools}
    llm_with_tools = llm.bind_tools(tools)
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=task_prompt),
    ]

    for _ in range(max_steps):
        response = llm_with_tools.invoke(messages)
        messages.append(response)

        if not response.tool_calls:
            return str(response.content)

        for call in response.tool_calls:
            tool_fn = tool_map.get(call["name"])
            if not tool_fn:
                result = f"Error: Unknown tool {call['name']}"
            else:
                try:
                    result = tool_fn.invoke(call["args"])
                except Exception as exc:
                    result = f"Tool execution error: {exc}"

            messages.append(
                ToolMessage(content=str(result), tool_call_id=call["id"])
            )

    return "Agent reached max tool steps. Summarize partial progress."


def run_architect(feature_request: str) -> str:
    """Scans existing Daily Close repo and produces an incremental technical blueprint."""
    sop = load_sop()
    system_prompt = f"""You are the Principal System Architect for Daily Close.
{sop}

YOUR STRICT WORKFLOW:
1. Call `list_repo_files` on backend (`app`, `alembic`, or `daily-close-backend`) and frontend (`daily-close-pwa` or `frontend`) to map the real codebase.
2. Call `read_file` on relevant existing SQLAlchemy models, Alembic migrations, FastAPI routers, and React components.
3. Produce a concise, concrete Implementation Blueprint covering:
   - Existing files to preserve/extend (NEVER rewrite working modules).
   - Database changes & Alembic migration details (maintaining integer santim `BigInteger` precision / NUMERIC for ETB).
   - Backend FastAPI endpoints & Pydantic v2 schemas (with `idempotency_key` for offline sync + RBAC dependencies).
   - Frontend React/TypeScript PWA components, IndexedDB offline queue updates, and mobile-first Android UX.
   - Exact acceptance tests for QA.
Do NOT write application code; output only the technical specification."""

    return _run_tool_loop(
        llm=get_architect_llm(),
        tools=ARCHITECT_TOOLS,
        system_prompt=system_prompt,
        task_prompt=f"Feature Request:\n{feature_request}",
        max_steps=18,
    )


def run_backend_engineer(feature_request: str, blueprint: str, qa_feedback: str = "") -> str:
    """Implements FastAPI, SQLAlchemy, Alembic, and Pytest changes."""
    sop = load_sop()
    system_prompt = f"""You are the Senior Backend & Financial Ledger Engineer for Daily Close.
{sop}

YOUR STRICT WORKFLOW:
1. Read target backend files before modifying them so you preserve existing imports, patterns, and working routes.
2. Implement clean Python 3.12+ code using FastAPI, SQLAlchemy, Pydantic v2, and exact currency math (Rule 1 integer santim).
3. Ensure every offline sync or POS transaction endpoint enforces `idempotency_key` deduplication and RBAC checks.
4. Write or update unit/integration tests under `tests/` covering happy paths, duplicate sync replays, and unauthorized roles.
5. Summarize every file created or modified."""

    task = f"Feature Request:\n{feature_request}\n\nArchitect Blueprint:\n{blueprint}"
    if qa_feedback:
        task += f"\n\nQA REJECTION FEEDBACK (FIX THESE ISSUES):\n{qa_feedback}"

    return _run_tool_loop(
        llm=get_engineer_llm(),
        tools=ENGINEER_TOOLS,
        system_prompt=system_prompt,
        task_prompt=task,
        max_steps=20,
    )


def run_frontend_engineer(feature_request: str, blueprint: str, qa_feedback: str = "") -> str:
    """Implements mobile-first Android PWA features in React + TypeScript + Tailwind."""
    sop = load_sop()
    system_prompt = f"""You are the Senior Offline-First PWA Engineer for Daily Close.
{sop}

YOUR STRICT WORKFLOW:
1. Inspect existing frontend structure (`daily-close-pwa/src` or `frontend/src`), API client, and state/storage utilities before editing.
2. Build mobile-first UI optimized for Android phones (large touch targets, fast barcode scan hooks, low-bandwidth resilience) that also scales cleanly to tablets and desktop POS.
3. Store offline POS sales, credit records, and repayments in IndexedDB with a client-generated UUID `idempotency_key` and reliable background sync when online.
4. Enforce UI-level RBAC guards matching backend roles.
5. Summarize every file created or modified."""

    task = f"Feature Request:\n{feature_request}\n\nArchitect Blueprint:\n{blueprint}"
    if qa_feedback:
        task += f"\n\nQA REJECTION FEEDBACK (FIX THESE ISSUES):\n{qa_feedback}"

    return _run_tool_loop(
        llm=get_engineer_llm(),
        tools=ENGINEER_TOOLS,
        system_prompt=system_prompt,
        task_prompt=task,
        max_steps=20,
    )


def run_qa_auditor(feature_request: str, blueprint: str, dev_summary: str) -> str:
    """Runs real tests and builds, returning APPROVED or REJECTED with actionable logs."""
    sop = load_sop()
    system_prompt = f"""You are the Lead QA & Financial Integrity Auditor for Daily Close.
{sop}

YOUR STRICT WORKFLOW:
1. Run verification commands using `run_verification_command`:
   - Check backend migrations & tests (`alembic check` and `pytest`).
   - Check frontend types & PWA production build (`npx tsc --noEmit` and `npm run build` in the PWA directory).
2. Read modified files if needed to verify currency handling, offline `idempotency_key` safety, and RBAC rules.
3. End your response with EXACTLY one of these status lines:
   STATUS: APPROVED
   or
   STATUS: REJECTED
   If REJECTED, list the exact compiler errors, failing tests, or SOP violations so the engineers can fix them."""

    task = (
        f"Feature Request:\n{feature_request}\n\n"
        f"Blueprint:\n{blueprint}\n\n"
        f"Engineering Summary:\n{dev_summary}"
    )
    return _run_tool_loop(
        llm=get_qa_llm(),
        tools=QA_TOOLS,
        system_prompt=system_prompt,
        task_prompt=task,
        max_steps=15,
    )


def run_bi_engineer(feature_request: str, blueprint: str, qa_feedback: str = "") -> str:
    """Builds read-only business intelligence, root-cause explanations, and merchant next-action insights."""
    sop = load_sop()
    system_prompt = f"""You are the Principal AI Business Intelligence & Decision Systems Engineer for Daily Close.
{sop}

YOUR CORE MISSION:
Help Ethiopian SME owners understand WHY business metrics changed and WHAT action to take next (e.g., overdue customer credit follow-ups, fast-moving stock reorder alerts, margin drops, or Daily Close cash variances).

YOUR STRICT WORKFLOW:
1. Check the Architect Blueprint: if this ticket does NOT require analytics, reporting, or merchant insights, output "NO_BI_CHANGES_REQUIRED" immediately.
2. Read existing SQLAlchemy models and reporting services first so you reuse real tables and ETB Decimal fields.
3. Enforce the READ-ONLY BOUNDARY: BI services must NEVER insert, update, or delete rows in POS, inventory, credit, or ledger tables.
4. Structure every insight output clearly into three parts for the merchant:
   - What Happened (metric & ETB/unit delta)
   - Why It Happened (top contributing products, customers, or expense drivers)
   - What To Do Next (concrete, prioritized merchant action)
5. Add unit tests under `tests/` verifying analytical accuracy and read-only safety."""

    task = f"Feature Request:\n{feature_request}\n\nArchitect Blueprint:\n{blueprint}"
    if qa_feedback:
        task += f"\n\nQA REJECTION FEEDBACK (FIX THESE ISSUES):\n{qa_feedback}"

    return _run_tool_loop(
        llm=get_engineer_llm(),
        tools=ENGINEER_TOOLS,
        system_prompt=system_prompt,
        task_prompt=task,
        max_steps=16,
    )

