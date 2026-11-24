import sys
from typing import TypedDict

try:
    from langgraph.graph import END, START, StateGraph
except ImportError:
    END = "__END__"
    START = "__START__"
    class StateGraph:
        def __init__(self, state_schema):
            self.nodes = {}
            self.edges = []
        def add_node(self, name, func):
            self.nodes[name] = func
        def add_edge(self, start, end):
            self.edges.append((start, end))
        def add_conditional_edges(self, source, router, path_map):
            self.edges.append((source, router, path_map))
        def compile(self):
            class CompiledWorkflow:
                def __init__(self, nodes):
                    self.nodes = nodes
                def invoke(self, state):
                    print("\n[Notice] Running sequential fallback (install langgraph for full state machine):")
                    state.update(self.nodes["architect"](state))
                    state.update(self.nodes["backend"](state))
                    state.update(self.nodes["bi"](state))
                    state.update(self.nodes["frontend"](state))
                    state.update(self.nodes["qa"](state))
                    return state
            return CompiledWorkflow(self.nodes)

try:
    from agents import (
        run_architect,
        run_backend_engineer,
        run_bi_engineer,
        run_frontend_engineer,
        run_qa_auditor,
    )
except ImportError:
    from .agents import (
        run_architect,
        run_backend_engineer,
        run_bi_engineer,
        run_frontend_engineer,
        run_qa_auditor,
    )


class OrgState(TypedDict):
    feature_request: str
    blueprint: str
    backend_summary: str
    bi_summary: str
    frontend_summary: str
    qa_report: str
    qa_passed: bool
    retry_count: int


MAX_QA_RETRIES = 3


def architect_node(state: OrgState) -> dict:
    print("\n🏛️  [1/5] Architect scanning Daily Close codebase & designing blueprint...")
    blueprint = run_architect(state["feature_request"])
    return {"blueprint": blueprint}


def backend_node(state: OrgState) -> dict:
    attempt = state.get("retry_count", 0) + 1
    print(f"\n⚙️  [2/5] Backend Engineer implementing FastAPI/SQLAlchemy/Alembic (Attempt {attempt})...")
    feedback = "" if state.get("qa_passed", True) else state.get("qa_report", "")
    summary = run_backend_engineer(
        feature_request=state["feature_request"],
        blueprint=state["blueprint"],
        qa_feedback=feedback,
    )
    return {"backend_summary": summary}


def bi_node(state: OrgState) -> dict:
    attempt = state.get("retry_count", 0) + 1
    print(f"\n📊 [3/5] BI Engineer building read-only insights & next-action logic (Attempt {attempt})...")
    feedback = "" if state.get("qa_passed", True) else state.get("qa_report", "")
    summary = run_bi_engineer(
        feature_request=state["feature_request"],
        blueprint=state["blueprint"],
        qa_feedback=feedback,
    )
    return {"bi_summary": summary}


def frontend_node(state: OrgState) -> dict:
    attempt = state.get("retry_count", 0) + 1
    print(f"\n📱 [4/5] PWA Engineer implementing mobile-first React/TS offline flow (Attempt {attempt})...")
    feedback = "" if state.get("qa_passed", True) else state.get("qa_report", "")
    enriched_blueprint = f"{state['blueprint']}\n\nBI & INSIGHTS ENDPOINTS:\n{state['bi_summary']}"
    summary = run_frontend_engineer(
        feature_request=state["feature_request"],
        blueprint=enriched_blueprint,
        qa_feedback=feedback,
    )
    return {"frontend_summary": summary}


def qa_node(state: OrgState) -> dict:
    print("\n🔍 [5/5] QA Auditor running pytest, alembic check, tsc, and PWA build...")
    dev_summary = (
        f"BACKEND CHANGES:\n{state['backend_summary']}\n\n"
        f"BI & INSIGHTS CHANGES:\n{state['bi_summary']}\n\n"
        f"FRONTEND CHANGES:\n{state['frontend_summary']}"
    )
    report = run_qa_auditor(
        feature_request=state["feature_request"],
        blueprint=state["blueprint"],
        dev_summary=dev_summary,
    )
    passed = "STATUS: APPROVED" in report
    retries = state.get("retry_count", 0) + (0 if passed else 1)
    return {
        "qa_report": report,
        "qa_passed": passed,
        "retry_count": retries,
    }


def route_after_qa(state: OrgState) -> str:
    if state["qa_passed"]:
        return END
    if state["retry_count"] >= MAX_QA_RETRIES:
        print(f"\n⚠️  Reached max QA retries ({MAX_QA_RETRIES}). Stopping for human review.")
        return END
    print("\n🔄 QA rejected build. Routing error logs back to Engineering...")
    return "backend"


def build_org_graph():
    workflow = StateGraph(OrgState)

    workflow.add_node("architect", architect_node)
    workflow.add_node("backend", backend_node)
    workflow.add_node("bi", bi_node)
    workflow.add_node("frontend", frontend_node)
    workflow.add_node("qa", qa_node)

    workflow.add_edge(START, "architect")
    workflow.add_edge("architect", "backend")
    workflow.add_edge("backend", "bi")
    workflow.add_edge("bi", "frontend")
    workflow.add_edge("frontend", "qa")
    workflow.add_conditional_edges("qa", route_after_qa, {"backend": "backend", END: END})

    return workflow.compile()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('Usage: python ai-org/graph.py "Your feature request here"')
        sys.exit(1)

    ticket = " ".join(sys.argv[1:])
    app = build_org_graph()

    final_state = app.invoke(
        {
            "feature_request": ticket,
            "blueprint": "",
            "backend_summary": "",
            "bi_summary": "",
            "frontend_summary": "",
            "qa_report": "",
            "qa_passed": True,
            "retry_count": 0,
        }
    )

    print("\n" + "=" * 60)
    print("FINAL QA REPORT:")
    print("=" * 60)
    print(final_state["qa_report"])
    print("\nRun `git status` and `git diff` to inspect all generated code before committing.")
