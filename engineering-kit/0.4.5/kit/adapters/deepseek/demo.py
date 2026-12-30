"""Offline, synthetic Chat Completions fixture. No SDK, network or credentials."""
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
PROFILE = json.loads((HERE / "profile.json").read_text(encoding="utf-8"))
PROMPT = (HERE / "PROMPT.md").read_text(encoding="utf-8")
DATA = {"a": 7, "b": 11}
TOOL = {"type": "function", "function": {
    "name": "read_fixture", "description": "Read one synthetic value.",
    "parameters": {"type": "object", "required": ["key"],
                   "properties": {"key": {"type": "string", "enum": list(DATA)}},
                   "additionalProperties": False}}}


def request(history=()):
    """Raw JSON body, never sent. Preserve complete assistant messages in memory."""
    if PROFILE["transport"] != "offline" or PROFILE["live_verified"] is not False:
        raise ValueError("offline profile required")
    if any(m["role"] == "assistant" and "reasoning_content" not in m for m in history):
        raise ValueError("incomplete assistant history")
    messages = [{"role": "system", "content": PROMPT},
                {"role": "user", "content": "Read synthetic a and b."}, *history]
    return dict(model=PROFILE["model"], thinking=PROFILE["thinking"],
                reasoning_effort=PROFILE["reasoning_effort"], tools=[TOOL],
                stream=False, messages=messages)


def fixture():
    return {"role": "assistant", "content": None, "reasoning_content": "mock-marker",
            "tool_calls": [{"id": "call_" + k, "type": "function",
                            "function": {"name": "read_fixture",
                                         "arguments": json.dumps({"key": k})}}
                           for k in DATA]}


def plan(message, requested=False, host_verified=False):
    jobs = {}
    for call in message["tool_calls"]:
        cid, fn = call["id"], call["function"]
        if not isinstance(cid, str) or not cid.strip() or cid in jobs:
            raise ValueError("ambiguous ID")
        if call["type"] != "function" or fn["name"] != TOOL["function"]["name"]:
            raise ValueError("unavailable tool")
        args = json.loads(fn["arguments"])
        if not isinstance(args, dict) or set(args) != {"key"} or args["key"] not in DATA:
            raise ValueError("outside fixture")
        jobs[cid] = args["key"]
    if not jobs:
        raise ValueError("no tool calls")
    # Only synthetic independent reads can be grouped. This is a schedule, not threads.
    confirmed = requested is True and host_verified is True
    batches = [list(jobs)] if confirmed else [[cid] for cid in jobs]
    return jobs, batches


def match(jobs, receipts):
    found = {}
    for cid, key, value in receipts:
        if cid in found or cid not in jobs or key != jobs[cid] or value != DATA[key]:
            raise ValueError("ambiguous or inconsistent receipt")
        found[cid] = {"role": "tool", "tool_call_id": cid,
                      "content": json.dumps({"synthetic": True, "key": key, "value": value})}
    if jobs.keys() != found.keys():
        raise ValueError("incomplete receipt set")
    return [found[cid] for cid in jobs]


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.msg = fixture()
        self.jobs, self.batches = plan(self.msg, PROFILE["tools_parallel_default"])
        self.rows = [(cid, self.jobs[cid], DATA[self.jobs[cid]])
                     for batch in self.batches for cid in batch]

    def test_body_and_reverse_completion(self):
        tools = match(self.jobs, self.rows[::-1])
        body = json.loads(json.dumps(request([self.msg, *tools])))
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertEqual(body["thinking"], {"type": "enabled"})
        self.assertEqual(body["reasoning_effort"], "high")
        self.assertEqual(body["messages"][2], self.msg)
        self.assertEqual([m["tool_call_id"] for m in tools], list(self.jobs))
        self.assertNotIn("parallel_tool_calls", body)

    def test_serial_fallback(self):
        self.assertEqual(self.batches, [["call_a"], ["call_b"]])
        self.assertEqual(plan(self.msg, True, False)[1], self.batches)
        self.assertEqual(plan(self.msg, True, True)[1], [["call_a", "call_b"]])

    def test_require_two_boolean_confirmations(self):
        for marker in ("false", "true", "0", 1, 0, None, [], ["confirmed"], {"ok": True}):
            for request_flag, host_flag in ((marker, True), (True, marker)):
                with self.subTest(requested=request_flag, host_verified=host_flag):
                    self.assertEqual(plan(self.msg, request_flag, host_flag)[1],
                                     [["call_a"], ["call_b"]])

    def test_bad_receipts(self):
        a, b = self.rows
        for rows in ([a], [a, a, b], [a, ("other", "b", 11)],
                     [a, ("call_b", "a", 7)], [a, ("call_b", "b", 12)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                match(self.jobs, rows)

    def test_bad_call(self):
        for patch in ({"id": "call_a"}, {"function": {"name": "write"}},
                      {"function": {"name": "read_fixture", "arguments": "{}"}}):
            msg = fixture()
            msg["tool_calls"][1].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                plan(msg)

    def test_no_calls_history(self):
        final = {"role": "assistant", "content": "mock", "reasoning_content": "marker"}
        self.assertEqual(request([final])["messages"][-1], final)
        del final["reasoning_content"]
        with self.assertRaises(ValueError):
            request([final])


if __name__ == "__main__":
    unittest.main(verbosity=2)
