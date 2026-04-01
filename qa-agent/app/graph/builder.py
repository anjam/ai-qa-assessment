from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import NodeDeps, make_nodes
from app.graph.state import GraphState


def _route_after_critic(state: GraphState) -> str:
    needs_refine = bool(state.get("needs_refine"))
    iteration = int(state.get("iteration", 0))
    max_iterations = int(state.get("max_iterations", 2))
    if needs_refine and iteration < max_iterations:
        return "refine"
    return "finalize"


def build_graph(deps: NodeDeps):
    graph = StateGraph(GraphState)
    nodes = make_nodes(deps)

    graph.add_node("input", nodes["input"])
    graph.add_node("build_context", nodes["build_context"])
    graph.add_node("compose", nodes["compose"])
    graph.add_node("critic", nodes["critic"])
    graph.add_node("refine", nodes["refine"])
    graph.add_node("finalize", nodes["finalize"])

    graph.add_edge(START, "input")
    graph.add_edge("input", "build_context")
    graph.add_edge("build_context", "compose")
    graph.add_edge("compose", "critic")

    graph.add_conditional_edges(
        "critic",
        _route_after_critic,
        {
            "refine": "refine",
            "finalize": "finalize",
        },
    )

    graph.add_edge("refine", "critic")
    graph.add_edge("finalize", END)

    return graph.compile()
