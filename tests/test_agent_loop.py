"""The agent loop against a scripted fake model: tool calls run, results go back, text ends the run."""

from types import SimpleNamespace as NS

from factory.llm import AgentSession


class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def _stream(self, stage, **kwargs):
        self.requests.append(kwargs["messages"][-1])
        return self.replies.pop(0), 0.0


def text(t):
    return NS(type="text", text=t)


def tool(i, name, inp):
    return NS(type="tool_use", id=i, name=name, input=inp)


def test_tool_round_trip_then_finish(tmp_path):
    calls = []
    llm = FakeLLM([
        NS(stop_reason="tool_use", content=[text("looking"), tool("t1", "echo", {"x": 1}), tool("t2", "echo", {"x": 2})]),
        NS(stop_reason="end_turn", content=[text("all done")]),
    ])
    s = AgentSession(llm, "implement", [], [], {"echo": lambda inp: (calls.append(inp) or f"got {inp['x']}", False)},
                     "high", tmp_path / "t.jsonl")
    assert s.run("go", max_turns=5) == "all done"
    assert calls == [{"x": 1}, {"x": 2}]
    results = llm.requests[1]["content"]          # both results in ONE user message
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"]
    assert s.turns == 2


def test_tool_exception_becomes_error_result(tmp_path):
    def boom(inp):
        raise KeyError("nope")
    llm = FakeLLM([
        NS(stop_reason="tool_use", content=[tool("t1", "boom", {})]),
        NS(stop_reason="end_turn", content=[text("ok")]),
    ])
    s = AgentSession(llm, "implement", [], [], {"boom": boom}, "high", tmp_path / "t.jsonl")
    s.run("go", max_turns=5)
    r = llm.requests[1]["content"][0]
    assert r["is_error"] and "KeyError" in r["content"]


def test_max_tokens_cut_off_tool_call_is_not_run(tmp_path):
    ran = []
    llm = FakeLLM([
        NS(stop_reason="max_tokens", content=[tool("t1", "echo", {"x": 1})]),
        NS(stop_reason="end_turn", content=[text("fine")]),
    ])
    s = AgentSession(llm, "implement", [], [], {"echo": lambda i: (ran.append(i) or "x", False)}, "high", tmp_path / "t.jsonl")
    assert s.run("go", max_turns=5) == "fine"
    assert ran == []
    assert llm.requests[1]["content"][0]["is_error"]


def test_session_continues_with_feedback(tmp_path):
    llm = FakeLLM([NS(stop_reason="end_turn", content=[text("v1")]), NS(stop_reason="end_turn", content=[text("v2")])])
    s = AgentSession(llm, "implement", [], [], {}, "high", tmp_path / "t.jsonl")
    s.run("first", 3)
    assert s.run("verification failed: fix it", 3) == "v2"
    assert [m["role"] for m in s.messages] == ["user", "assistant", "user", "assistant"]
