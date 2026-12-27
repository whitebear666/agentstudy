"""LangGraph 工具路由；与手写循环共享决策及权限协议，不持久化私有上下文。"""

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agent.loop import AgentLoopResult, AgentToolLoop


class LoopState(TypedDict, total=False):
    steps: Any
    route: str
    result: AgentLoopResult


def _advance(state: LoopState):
    try:
        return {"route": next(state["steps"])}
    except StopIteration as done:
        return {"route": "end", "result": done.value}


def _finish(state: LoopState):
    return _advance(state)


def _execute(state: LoopState):
    route = next(state["steps"])
    if route != "tool_complete":
        raise RuntimeError("工具循环执行协议无效")
    return {"route": route}


def build_tool_graph():
    graph = StateGraph(LoopState)
    graph.add_node("model_decision", _advance)
    graph.add_node("execute_tool", _execute)
    graph.add_node("finish", _finish)
    graph.add_edge(START, "model_decision")
    graph.add_conditional_edges("model_decision", lambda state: state["route"],
                                {"tool": "execute_tool", "final": "finish"})
    graph.add_edge("execute_tool", "model_decision")
    graph.add_edge("finish", END)
    return graph.compile()


_tool_graph = build_tool_graph()


class GraphAgentToolLoop(AgentToolLoop):
    def _run(self, task, history):
        steps = self._steps(task, history)
        try:
            result = _tool_graph.invoke({"steps": steps}, config={"recursion_limit": 40})
            return result["result"]
        finally:
            steps.close()

