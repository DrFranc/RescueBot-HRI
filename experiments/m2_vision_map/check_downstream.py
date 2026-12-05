"""Replay captured M2 messages through the actual M5 and M6 consumer code."""

import argparse
import json
import math
from pathlib import Path
from queue import Queue
import sys
import time
import tkinter as tk

from rosbags.highlevel import AnyReader
from rosbags.typesys import Stores, get_typestore


REPO = Path(__file__).resolve().parents[2]
USE_TOPIC = '/hazard/detections'
EXPECTED = {'V01', 'V02', 'H01', 'H02'}
sys.path.insert(0, str(REPO / 'interfaces'))
from validate_contract import validate


def read_events(path):
    events = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    for event in events:
        validate(USE_TOPIC, event)
    return events


def bag_map(path):
    store = get_typestore(Stores.ROS2_HUMBLE)
    with AnyReader([path], default_typestore=store) as reader:
        channels = [connection for connection in reader.connections if connection.topic == '/map']
        latest = None
        for connection, _, data in reader.messages(connections=channels):
            latest = reader.deserialize(data, connection.msgtype)
    if latest is None:
        raise ValueError('bag has no /map messages')
    info = latest.info
    position = info.origin.position
    return {'info': {'width': info.width, 'height': info.height, 'resolution': info.resolution,
                     'origin': {'position': {'x': position.x, 'y': position.y}}},
            'data': latest.data.tolist()}


class OfflineClient:
    """Supply an empty GUI queue so the test keeps network I/O local to the bag replay."""

    def __init__(self):
        self.incoming = Queue()

    def start(self):
        pass


class OfflineCloud:
    def choose(self, text, zones):
        return None


def check_map(gui_type, grid, events, reviews):
    root = tk.Tk()
    root.attributes('-alpha', 0.0)
    try:
        gui = gui_type(root, OfflineClient())
        root.update()
        gui._handle_message('/map', grid)
        assert gui._map_photo is not None
        for event in reviews:
            gui._handle_message(USE_TOPIC, event)
        assert set(gui.ledger.entries) == EXPECTED
        assert all(entry.map_xy is None for entry in gui.ledger.entries.values())
        assert not gui._marker_canvas_ids
        for event in events:
            gui._handle_message(USE_TOPIC, event)

        markers = {}
        width, height = gui.map_canvas.winfo_width(), gui.map_canvas.winfo_height()
        assert min(width, height) > 1, 'GUI canvas has not been laid out'
        for canvas_id, target in gui._marker_canvas_ids.items():
            item = gui.ledger.entries[target]
            center = gui._world_to_canvas(*item.map_xy)
            left, top, right, bottom = gui.map_canvas.coords(canvas_id)
            assert math.dist(center, ((left + right) / 2, (top + bottom) / 2)) < 1e-6
            assert 0 < center[0] < width and 0 < center[1] < height
            markers[target] = {'map_xy': item.map_xy, 'canvas_xy_px': list(center)}
        assert set(markers) == EXPECTED
        return {'grid_size_cells': [grid['info']['width'], grid['info']['height']],
                'review_entries': len(reviews), 'review_map_markers': 0, 'confirmed_markers': markers}
    finally:
        root.destroy()


def check_interaction(brain_type, core_type, config_type, zones, ledger_type, events, reviews):
    brain = brain_type(cloud=OfflineCloud())
    for event in reviews:
        brain.handle_detection(event)
    assert not brain.targets
    for event in events:
        brain.handle_detection(event)
    assert set(brain.targets) == EXPECTED
    victim = next(event for event in events if event['target_id'] == 'V01' and event['status'] == 'confirmed')

    result = {}
    for expected, response in (('responded', '我在入口旁'), ('no_response', '')):
        clock = 0.0
        core = core_type(config=config_type(zones_path=zones), monotonic_fn=lambda: clock,
                         time_ms_fn=lambda: time.time_ns() // 1_000_000)
        ledger = ledger_type()
        ledger.apply_detection(victim)
        core.on_odom(0.0, 0.0)
        clock = 0.60
        core.on_odom(0.0, 0.0)
        assert core.robot_stopped
        for event in [*reviews, *(event for event in events if event['target_id'].startswith('H'))]:
            assert not core.on_detection(event).messages
        assert core.active_target_id is None

        core.on_odom(0.2, 0.0)
        assert not core.on_detection(victim).messages
        core.on_odom(0.0, 0.0)
        clock = 1.09
        assert not core.on_odom(0.0, 0.0).messages
        clock = 1.11
        step = core.on_odom(0.0, 0.0)
        inquiries = [msg.payload for msg in step.messages if msg.topic == '/hri/victim_audio_req']
        assert len(inquiries) == 1 and core.state == 'INTERACTING'
        inquiry = inquiries[0]
        validate('/hri/victim_audio_req', inquiry)
        assert inquiry['target_id'] == 'V01'
        assert not core.on_detection(victim).messages
        brain.register_inquiry(inquiry['session_id'], 'V01')
        asr = {'schema_version': '1.0', 'session_id': 'stale-inquiry', 'source_role': 'victim_sim',
               'target_id': 'V01', 'text': response, 'confidence': 0.9 if response else 0.0,
               'is_final': True, 'is_barge_in': False,
               'audio_status': 'ok' if response else 'timeout_no_response', 'ts_ms': inquiry['ts_ms']}
        assert brain.handle_asr(asr) is None
        asr['session_id'] = inquiry['session_id']
        update = brain.handle_asr(asr)
        validate('/hri/task_cmd', update)
        assert update['trace_id'] == inquiry['session_id'] and update['params']['interaction_state'] == expected
        finished = core.on_task_cmd(update)
        assert finished.rejected_reason is None and core.state == 'IDLE'
        assert ledger.apply_task_cmd(update).interaction_state == expected
        assert not core.on_detection(victim).messages
        result[expected] = {'inquiry': inquiry, 'update': update, 'final_state': core.state}
    return {'confirmed_targets_in_m5': sorted(brain.targets), 'review_only_targets_in_m5': 0,
            'inquiries_before_stop': 0, 'inquiries_for_review_or_hazard': 0, 'completion': result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('m5_checkout', type=Path)
    parser.add_argument('m6_checkout', type=Path)
    parser.add_argument('bag', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    sys.path[:0] = [str(args.m5_checkout / 'host_app/m5_brain'), str(args.m6_checkout / 'host_app/m6_gui'),
                    str(args.m6_checkout / 'ros2_ws/src/m6_arbitrator')]
    from brain import Brain
    from bridge_client import DisasterLedger
    from gui_app import RescueBotCommanderGUI
    from m6_arbitrator.arbitrator_core import ArbitratorConfig, ArbitratorCore

    source = Path(__file__).resolve().parent / 'native_replay'
    events = read_events(source / 'normal_events.jsonl')
    reviews = read_events(source / 'no_tf_events.jsonl')
    report = {'input': 'captured native ROS M2 events and last recorded /map',
              'controlled_inputs': 'monotonic clock, odometry and final victim ASR',
              'scenario_a_map': check_map(RescueBotCommanderGUI, bag_map(args.bag), events, reviews),
              'scenario_d_handoff': check_interaction(Brain, ArbitratorCore, ArbitratorConfig,
                                                      args.m6_checkout / 'interfaces/zones.json',
                                                      DisasterLedger, events, reviews)}
    data = json.dumps(report, indent=2, ensure_ascii=False) + '\n'
    args.output.write_text(data, encoding='utf-8', newline='\n')
    print(data, end='')


if __name__ == '__main__':
    main()
