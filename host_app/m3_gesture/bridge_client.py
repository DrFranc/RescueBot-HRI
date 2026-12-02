import json
from websockets.sync.client import connect

TOPIC = "/hri/gesture_event"


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class GesturePublisher:
    def __init__(self, url="ws://127.0.0.1:9090"):
        self.url = url
        self.ws = None

    def __enter__(self):
        self.ws = connect(
            self.url,
            proxy=None,
            compression=None,
            open_timeout=5,
            close_timeout=2,
        )
        try:
            self.ws.send(compact({
                "op": "advertise",
                "topic": TOPIC,
                "type": "std_msgs/msg/String",
            }))
        except BaseException:
            self.ws.close()
            self.ws = None
            raise
        return self

    def publish(self, event):
        if self.ws is None:
            raise RuntimeError("Publisher is not connected")
        self.ws.send(compact({
            "op": "publish",
            "topic": TOPIC,
            "msg": {"data": compact(event)},
        }))

    def __exit__(self, exc_type, exc_value, traceback):
        if self.ws is not None:
            try:
                self.ws.close()
            finally:
                self.ws = None
