"""Synthetic JSONL only. No external services, microphones or real recordings."""
import csv
import json
from pathlib import Path
import tempfile
import unittest

from summarize_live import latest_log, summarize


def fixture(path, rows):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf8")
    return path


def request(ts=1000):
    return dict(event="request", session_id="vic-01", target_id="V01", ts_ms=ts, request_ns=700)


def final(role="victim_sim", sid="vic-01", target="V01", text="fixture-private"):
    return dict(event="final_published", elapsed_ms=123.456, published_ms=1720,
                payload=dict(session_id=sid, target_id=target, ts_ms=1717, text=text,
                             source_role=role, is_final=True, audio_status="ok"))


class LiveSummary(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"20261217_110000"/"m4-check.jsonl"

    def report(self, events, m6=None, gui=None):
        path=fixture(self.path,[dict(run_id="mock",params=dict(dry_run=True),**e) for e in events])
        dest=summarize(path, self.root, m6, gui)
        self.assertEqual(dest.parent,self.root)
        with (dest/"summary.csv").open(encoding="utf-8-sig") as f:
            rows=list(csv.DictReader(f))
        self.md=(dest/"summary.md").read_text(encoding="utf8")
        self.assertIn("dry-run",self.md)
        for file in dest.glob("summary.*"):
            self.assertNotIn("fixture-private",file.read_text(encoding="utf-8-sig"))
        return rows

    def test_scoped_audio_and_reconnect(self):
        rows=self.report([dict(event="bridge_ready"),dict(event="cache_miss",label="warmup"), request(),
            dict(event="cache_hit",label="vic-01"),dict(event="stream_open",label="vic-01",open_ms=32),
            dict(event="stream_open",label="vic-01/response",open_ms=14),
            dict(event="segment_gap",label="vic-01",gap_ms=2.5),
            dict(event="budget_timeout",session_id="vic-01"),final(),
            dict(event="budget_overrun",session_id="vic-01"),
            dict(event="ptt_blocked",session_id="vic-01"),dict(event="bridge_reconnect")])
        row,=rows
        self.assertEqual(row["stream_open_ms"],"32;14")
        self.assertEqual(row["segment_gap_ms"],"2.5")
        self.assertEqual(row["elapsed_ms"],"123.456")
        for key in ("budget_timeout","budget_overrun","ptt_blocked","cache_hit","final_count"):
            self.assertEqual(row[key],"1")
        self.assertEqual(row["cache_miss"],"0")
        self.assertIn("bridge_reconnect=1",self.md)

    def test_same_session_new_request_and_duplicate_final(self):
        old,new=self.report([request(),dict(event="superseded",old_session_id="vic-01",
            old_target_id="V01",old_ts_ms=1000),request(1200),final(),final()])
        self.assertEqual(old["outcome"],"superseded")
        self.assertEqual(old["final_count"],"0")
        self.assertEqual(new["final_count"],"2")
        self.assertNotEqual(new["outcome"],"complete")

    def test_alignment_and_ledger_distinction(self):
        m6=fixture(self.root/"m6.jsonl",[
            dict(topic="/hri/victim_audio_req",payload=request()),
            dict(topic="/system/state",msg={"data":json.dumps(dict(state="INTERACTING",active_target_id="V01"))}),
            dict(state="IDLE",prev_state="INTERACTING")])
        task=dict(action="update_victim_record",validated=True,trace_id="vic-01",source_role="victim_sim",
                  params=dict(target_id="V01",interaction_state="responded",clues=["fixture-private"]))
        gui=fixture(self.root/"gui.jsonl",[dict(task,validated=False),dict(topic="/hri/task_cmd",payload=task)])
        row,=self.report([request(),final()],m6,gui)
        self.assertEqual(row["m6_states"],"INTERACTING> IDLE")
        self.assertEqual(row["ledger_cmd"],"responded")
        self.assertFalse(row["gui_ledger"])

    def test_duplicate_without_anchor_stays_unmatched(self):
        gui=fixture(self.root/"gui.jsonl",[dict(event="ledger",trace_id="vic-01",target_id="V01",
                                                  interaction_state="responded")])
        rows=self.report([request(),final(),request(2100),final()],gui=gui)
        self.assertFalse(any(r["gui_ledger"] for r in rows))

    def test_match_first_lock_never_wrong_reason(self):
        m6=fixture(self.root/"m6.jsonl",[dict(state="ESTOP",estop_locked=True,estop_reason="heartbeat_timeout",
            ts_ms=1721),dict(state="IDLE",estop_locked=False),
            dict(topic="/hri/asr_text",payload=dict(session_id="cmd-1",source_role="commander",is_final=True)),
            dict(state="ESTOP",estop_locked=True,estop_reason="voice_estop",ts_ms=1737,observed_ms=1737),
            dict(state="ESTOP",estop_locked=True,estop_reason="voice_estop",ts_ms=1900)])
        a,b=self.report([final("commander","cmd-1",None,"紧急停止"),final("commander","cmd-2",None,"急停")],m6)
        self.assertEqual(a["lock_delta_ms"],"17")
        self.assertFalse(b["lock_delta_ms"])
        self.assertIn("WSL",self.md)

    def test_five_second_clock_offset_does_not_move_primary(self):
        for offset in (-5000,0,5000):
            path=fixture(self.root/"m6.jsonl",[
                dict(topic="/hri/asr_text",payload=dict(session_id="cmd-1",source_role="commander",
                                                       is_final=True,voice_estop=True)),
                dict(topic="/system/state",observed_ms=1770,payload=dict(
                    state="ESTOP",estop_locked=True,estop_reason="voice_estop",ts_ms=1760+offset)),
                dict(topic="/system/state",observed_ms=1920,payload=dict(
                    state="ESTOP",estop_locked=True,estop_reason="voice_estop",ts_ms=1900+offset))])
            row,=self.report([final("commander","cmd-1",None,"急停")],path)
            self.assertEqual(row["lock_delta_ms"],"50")
            self.assertEqual(row["cross_clock_delta_ms"],str(40+offset))
            self.assertEqual(row["observed_lock_ms"],"1770")
            self.assertIn("同一 Windows 时钟",self.md)

    def test_missing_observer_never_substitutes_remote_clock(self):
        path=fixture(self.root/"m6.jsonl",[dict(state="ESTOP",session_id="cmd-1",
                      estop_locked=True,estop_reason="voice_estop",ts_ms=6733)])
        row,=self.report([final("commander","cmd-1",None,"急停")],path)
        self.assertFalse(row["lock_delta_ms"])
        self.assertEqual(row["cross_clock_delta_ms"],"5013")

    def test_latest_and_incomplete(self):
        self.report([request()])
        self.assertEqual(latest_log(self.root), self.path)
        row,=self.report([request(),dict(event="bridge_reconnect")])
        self.assertEqual(row["bridge_reconnect"],"1")
        self.assertFalse(row["elapsed_ms"])
        self.assertEqual(row["final_count"],"0")

    def test_bad_log_not_summarized_as_success(self):
        with self.assertRaises(ValueError):
            self.report([dict(event="source",value="fixture-private")])

    def test_passive_observer_command_not_gui_write(self):
        fixture(self.path.parent/"observer.jsonl",[
            dict(topic="/hri/victim_audio_req",payload=request()),
            dict(topic="/system/state",payload=dict(state="INTERACTING",active_target_id="V01")),
            dict(topic="/hri/task_cmd",payload=dict(action="update_victim_record",source_role="victim_sim",
                trace_id="vic-01",validated=True,params=dict(target_id="V01",interaction_state="responded")))])
        row,=self.report([request(),final()])
        self.assertEqual((row["m6_states"],row["ledger_cmd"],row["gui_ledger"]),("INTERACTING","responded",""))

    def test_no_timestamp_substitution_for_publish(self):
        cmd=final("commander","cmd-2",None,"急停")
        del cmd["published_ms"]
        m6=fixture(self.root/"m6.jsonl",[dict(state="ESTOP",session_id="cmd-2",
                                          estop_locked=True,estop_reason="voice_estop",ts_ms=1800)])
        row,=self.report([cmd],m6=m6)
        self.assertEqual(row["m6_locked_ms"],"1800")
        self.assertFalse(row["lock_delta_ms"])

    def test_mixed_captures_ledger_snapshot(self):
        capture=fixture(self.root/"joint.jsonl",[dict(trace_id="vic-01",target_id="V01",
                  interaction_state="responded",event="ledger")])
        row,=self.report([request(),final()],m6=capture,gui=capture)
        self.assertEqual(row["gui_ledger"],"responded")

    def test_sessionless_lock_requires_asr_and_reason(self):
        m6=fixture(self.root/"m6.jsonl",[dict(state="ESTOP",estop_locked=True,estop_reason="voice_estop",
            ts_ms=1721),dict(state="IDLE",estop_locked=False),
            dict(topic="/hri/asr_text",payload=dict(session_id="cmd-1",source_role="commander",is_final=True)),
            dict(state="ESTOP",estop_locked=True,estop_reason="gesture_estop",ts_ms=1737)])
        row,=self.report([final("commander","cmd-1",None,"紧急停止")],m6=m6)
        self.assertFalse(row["lock_delta_ms"])

    def test_repeated_id_timestamp_resolves_observer_states(self):
        m6=fixture(self.root/"m6.jsonl",[dict(topic="/hri/victim_audio_req",payload=request(2000)),
            dict(topic="/system/state",payload=dict(state="INTERACTING",active_target_id="V01"))])
        old,new=self.report([request(),final(),request(2000),final()],m6=m6)
        self.assertEqual(old["m6_states"],"")
        self.assertEqual(new["m6_states"],"INTERACTING")

    def test_source_fingerprint_and_scope(self):
        from hashlib import sha256
        self.report([request(),final()])
        self.assertIn(sha256(self.path.read_bytes()).hexdigest(),self.md)
        self.assertNotIn(str(self.root),self.md)
