import os
import argparse
from contextlib import ExitStack
from bridge_client import GesturePublisher
import json
import time
from gesture_fsm import GestureFSM
from geometry_classifier import classify_geometry
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

LABELS = {"Open_Palm", "Closed_Fist", "Thumb_Up", "Victory", "Thumb_Down"}
ASSETS = Path(os.environ.get("RESCUEBOT_ASSETS_DIR", r"C:\rescuebot_assets"))
MODEL = ASSETS / "models" / "gesture_recognizer.task"


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true",
                      help="Publish gesture events to local rosbridge")
    mode.add_argument("--dry-run", action="store_true",
                        help="Print local gesture events without connecting")
    parser.add_argument("--record", action="store_true",
                        help="Record recognition samples under experiments/m3_gesture")
    args = parser.parse_args()
    fsm = GestureFSM()
    resources = ExitStack()
    publisher = None
    recording = None
    if not MODEL.is_file():
        raise FileNotFoundError(f"Model not found: {MODEL}")

    options = vision.GestureRecognizerOptions(
        base_options=python.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE,
        num_hands=1,
    )
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    try:
        if not cap.isOpened():
            raise RuntimeError("Could not open camera 0")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        if args.record:
            import uuid
            folder = Path(__file__).resolve().parents[2] / "experiments" / "m3_gesture"
            folder.mkdir(parents=True, exist_ok=True)
            record_path = folder / f"recognition-{uuid.uuid4().hex}.jsonl"
            recording = resources.enter_context(record_path.open("x", encoding="utf-8"))
            print(f"RECORDING: {record_path}", flush=True)
        start_ms = time.monotonic() * 1000
        if args.publish:
            publisher = resources.enter_context(GesturePublisher())
            print("PUBLISH MODE: connected to local rosbridge", flush=True)
        with vision.GestureRecognizer.create_from_options(options) as recognizer:
            while True:
                frame_start = time.perf_counter()
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError("Could not read camera frame")
                if frame.shape[:2] != (480, 640):
                    raise RuntimeError(f"Expected 640x480, got {frame.shape}")

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                result = recognizer.recognize(image)
                capture_to_model_ms = (time.perf_counter() - frame_start) * 1000
                landmarks = result.hand_landmarks[0] if result.hand_landmarks else []
                geometry_label = classify_geometry(landmarks, 640, 480)

                label, score = "None", None
                if result.gestures and result.gestures[0]:
                    category = result.gestures[0][0]
                    label = category.category_name
                    score = category.score
                    if label not in LABELS and label != "None":
                        label = f"Other: {label}"

                elapsed_ms = time.monotonic() * 1000 - start_ms
                ts_ms = int(time.time() * 1000)
                confidence = score if score is not None else 0.0
                event = fsm.update(label, confidence, elapsed_ms, ts_ms)
                if recording is not None:
                    sample = {
                        "gesture": label, "confidence": confidence,
                        "elapsed_ms": elapsed_ms, "ts_ms": ts_ms,
                        "source": "camera_recognition",
                        "geometry_label": geometry_label,
                        "capture_to_model_ms": capture_to_model_ms,
                    }
                    recording.write(json.dumps(sample, separators=(",", ":"),
                                               allow_nan=False) + "\n")
                if event is not None and publisher is not None:
                    publisher.publish(event)
                if event is not None and args.dry_run:
                    print(json.dumps(event, ensure_ascii=False,
                                     separators=(",", ":")), flush=True)
                cv2.putText(frame, f"FSM: {fsm.state}", (15, 70),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
                cv2.putText(frame, f"Geometry: {geometry_label}", (15, 105),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 0), 2)
                text = label if score is None else f"{label}  {score:.3f}"
                cv2.putText(frame, text, (15, 35),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
                mode_text = "PUBLISH" if args.publish else ("DRY RUN" if args.dry_run else "PREVIEW")
                cv2.putText(frame, f"{mode_text} | Q / Esc to quit", (15, 465),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                cv2.imshow("M3 Gesture Preview", frame)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break
                if cv2.getWindowProperty("M3 Gesture Preview", cv2.WND_PROP_VISIBLE) < 1:
                    break
    finally:
        cap.release()
        try:
            cv2.destroyAllWindows()
        finally:
            resources.close()


if __name__ == "__main__":
    main()
