"""The AI part, tested with a stand-in for the AI. This proves the safety rules hold whatever the AI answers.
It does not measure how good the real AI is: `python -m milaan.evaluate --ai` does that."""
import json
from types import SimpleNamespace as Obj

import pytest

from milaan import agent, ai
from milaan.checks import Finding
from milaan.model import Reading

STOP, ASK, NOTE = (Finding("x", level, "Title", "Detail") for level in ("stop", "ask", "note"))
READING = Reading(**{f: None for f in Reading.model_fields if f != "lines"}, lines=[])


class StandIn:
    """Answers with a prepared list, one reply per call, and remembers what it was sent."""
    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []
        self.beta = Obj(messages=Obj(create=self.create))

    def create(self, **request):
        self.sent.append(json.loads(json.dumps(request, default=lambda o: vars(o))))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


USAGE = Obj(input_tokens=1000, output_tokens=100)
says = lambda step, reason="Because.": Obj(stop_reason="end_turn", usage=USAGE, content=[Obj(type="text", text=json.dumps(dict(next_step=step, reason=reason, evidence=[], email_draft=None)))])
asks = lambda name, **given: Obj(stop_reason="tool_use", usage=USAGE, content=[Obj(type="tool_use", id="t1", name=name, input=given)])


def test_a_clean_invoice_never_costs_an_ai_call(filled):
    api = StandIn(says("hold"))
    assert agent.investigate(api, READING, [NOTE], filled.books, []).advice.next_step == "approve" and api.sent == []


@pytest.mark.parametrize("finding,answer,final", [(STOP, "approve", "hold"), (STOP, "ask_supplier", "hold"), (STOP, "fix_our_records", "hold"), (ASK, "approve", "ask_supplier"), (ASK, "fix_our_records", "fix_our_records"), (ASK, "hold", "hold")])
def test_the_ai_cannot_talk_its_way_past_a_finding(filled, finding, answer, final):
    result = agent.investigate(StandIn(says(answer)), READING, [finding], filled.books, [])
    assert result.advice.next_step == final and (result.overruled == answer) is (final != answer)


@pytest.mark.parametrize("wish", ["approve_invoice", "pay", "send_email", "update_supplier"])
def test_tools_that_act_do_not_exist(filled, wish):
    assert wish not in {t["name"] for t in agent.TOOLS}
    api = StandIn(asks(wish, id="001"), says("ask_supplier"))
    result = agent.investigate(api, READING, [ASK], filled.books, [])
    assert result.refused == [wish] and api.sent[1]["messages"][-1]["content"][0]["is_error"] is True


def test_it_can_look_things_up_and_the_steps_are_kept(filled):
    note = next(n for n in filled.books.notes if "Agreed a revised rate" in n["text"])
    api = StandIn(asks("search_notes", gstin=note["supplier_gstin"]), says("fix_our_records"))
    result = agent.investigate(api, READING, [ASK], filled.books, [])
    assert "Agreed a revised rate" in api.sent[1]["messages"][-1]["content"][0]["content"]
    assert result.looked_at[0].startswith("search_notes") and result.cost == pytest.approx(2 * ai.cost(USAGE))


@pytest.mark.parametrize("reply", [asks("search_notes", gstin="x"), Obj(stop_reason="refusal", usage=USAGE, content=[]), Obj(stop_reason="max_tokens", usage=USAGE, content=[]), Obj(stop_reason="end_turn", usage=USAGE, content=[Obj(type="text", text="{oops")]), RuntimeError("no network")])
def test_loops_refusals_and_broken_answers_fall_back_to_the_rules(filled, reply):
    api = StandIn(reply)
    result = agent.investigate(api, READING, [STOP], filled.books, [])
    assert result.by == "rules" and result.advice.next_step == "hold" and len(api.sent) <= agent.MAX_TURNS


def test_the_reader_sees_only_the_picture_so_hidden_text_never_reaches_it(filled, of_kind):
    doc = filled.document(of_kind("hidden_text"))
    api = StandIn(Obj(stop_reason="end_turn", usage=USAGE, content=[Obj(type="text", text=READING.model_dump_json())]))
    ai.read(api, doc)
    sent = json.dumps(api.sent[0])
    assert "99887766554" not in sent and "tools" not in api.sent[0] and '"image"' in sent


def test_a_failed_ai_reading_keeps_the_invoice(desk):
    desk.ask_ai("001", StandIn(RuntimeError("no network")))
    assert "the AI failed (RuntimeError)" in desk.get("001")["read_by"] and desk.get("001")["reading"]["total"]


def test_the_key_lives_outside_the_project(monkeypatch, tmp_path):
    from pathlib import Path
    assert Path(agent.__file__).parent.parent not in ai.KEY_FILE.parents
    monkeypatch.setattr(ai, "KEY_FILE", tmp_path / "none.txt")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert ai.client() is None and not ai.has_key()
    monkeypatch.setattr(ai, "KEY_FILE", tmp_path / "key.txt")
    ai.KEY_FILE.write_text("test-key\n", "utf-8")
    assert ai.has_key() and ai.client().api_key == "test-key"


def test_starting_the_app_does_not_load_the_ai_library():
    """It can take many seconds to load, and most starts never need it."""
    import subprocess
    import sys
    subprocess.run([sys.executable, "-c", "import sys, milaan.desk; assert 'anthropic' not in sys.modules"], check=True, cwd=ai.Path(ai.__file__).parent.parent)
