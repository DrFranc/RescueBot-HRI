import json
import unittest
from unittest.mock import Mock, patch

from bridge_client import GesturePublisher, TOPIC
from gesture_fsm import GestureFSM


class BridgeTests(unittest.TestCase):
    def test_packaging_and_cleanup(self):
        fsm = GestureFSM()
        fsm.update("Open_Palm", 0.9, 0, 1800000000000)
        event = fsm.update("Open_Palm", 0.9, 120, 1800000000120)
        socket = Mock()

        with patch("bridge_client.connect", return_value=socket) as connect_mock:
            with GesturePublisher() as publisher:
                publisher.publish(event)

        connect_mock.assert_called_once_with(
            "ws://127.0.0.1:9090",
            proxy=None, compression=None,
            open_timeout=5, close_timeout=2,
        )
        packets = [json.loads(call.args[0])
                   for call in socket.send.call_args_list]
        self.assertEqual(packets[0], {
            "op": "advertise",
            "topic": TOPIC,
            "type": "std_msgs/msg/String",
        })
        self.assertEqual(packets[1], {
            "op": "publish",
            "topic": TOPIC,
            "msg": {"data": json.dumps(
                event, ensure_ascii=False, separators=(",", ":"))},
        })
        self.assertEqual(len(packets), 2)
        socket.close.assert_called_once()
        with self.assertRaises(RuntimeError):
            publisher.publish(event)

    def test_advertise_failure_closes_connection(self):
        socket = Mock()
        socket.send.side_effect = OSError("simulated send failure")
        with patch("bridge_client.connect", return_value=socket):
            with self.assertRaises(OSError):
                with GesturePublisher():
                    self.fail("Should not enter after advertise failure")
        socket.close.assert_called_once()

    def test_connection_failure_is_reported(self):
        with patch("bridge_client.connect",
                   side_effect=ConnectionRefusedError("simulated refusal")):
            with self.assertRaises(ConnectionRefusedError):
                with GesturePublisher():
                    self.fail("Should not enter after connection failure")


if __name__ == "__main__":
    unittest.main()
