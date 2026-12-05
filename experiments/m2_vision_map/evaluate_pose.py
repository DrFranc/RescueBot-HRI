"""CPU pose cues under controlled image jitter and occlusion of licensed photos."""

import argparse
import csv
import itertools
import json
from pathlib import Path
import sys
import time

import cv2
import mediapipe as mp
import numpy as np


REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'ros2_ws/src/m2_vision_map'))
from m2_vision_map.pose import pose_cue


def scenarios(image, expected):
    height, width = image.shape[:2]
    side = max(height, width)
    border = (int(round(side * 1.12)) - side) // 2
    center = (width / 2, height / 2)
    for level, jitter in itertools.product(('clear', 'end', 'middle'), (-8, 0, 8)):
        frame = image.copy()
        if level != 'clear':
            along_height = expected == 'standing'
            size = height if along_height else width
            span = slice(round(size * 0.65), None) if level == 'end' else slice(round(size * 0.37), round(size * 0.67))
            if along_height:
                frame[span, :] = 92
            else:
                frame[:, span] = 92
        shift = (border + (side - width) / 2, border + (side - height) / 2)
        affine = cv2.getRotationMatrix2D(center, jitter, 1)
        affine[:, 2] += shift
        frame = cv2.warpAffine(frame, affine, (side + 2 * border,) * 2, borderValue=(92, 92, 92))
        yield level, jitter, frame


def metrics(rows, label):
    tp = sum(row['expected'] == label == row['predicted'] for row in rows)
    fp = sum(row['expected'] != label == row['predicted'] for row in rows)
    fn = sum(row['expected'] == label != row['predicted'] for row in rows)
    return {'tp': tp, 'fp': fp, 'fn': fn, 'f1': 2 * tp / (2 * tp + fp + fn)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('photo_dir', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    # Pass model bytes so that Windows model loading does not depend on the path encoding.
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=args.model.read_bytes()),
        running_mode=mp.tasks.vision.RunningMode.IMAGE, num_poses=1,
    )
    rows = []
    with mp.tasks.vision.PoseLandmarker.create_from_options(options) as model:
        photos = {'Tadasana.jpg': 'standing', 'LOC_standing.jpg': 'standing',
                  'Shavasana.jpg': 'fallen', 'Man_in_supine_position.jpg': 'fallen'}
        for name, label in photos.items():
            image = cv2.imdecode(np.frombuffer((args.photo_dir / name).read_bytes(), dtype=np.uint8),
                                 cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError(f'invalid image {name}')
            image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            for level, jitter, frame in scenarios(image, label):
                start = time.perf_counter_ns()
                result = model.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=frame))
                found = result.pose_landmarks[0] if result.pose_landmarks else []
                cue = pose_cue(found, frame.shape[1], frame.shape[0])
                rows.append({'source': name, 'occlusion': level, 'jitter_deg': jitter,
                             'expected': label, 'predicted': cue, 'landmarks_found': bool(found),
                             'inference_ms': (time.perf_counter_ns() - start) / 1e6})
    summary = {}
    for level in ('clear', 'end', 'middle'):
        group = [row for row in rows if row['occlusion'] == level]
        standing, fallen = metrics(group, 'standing'), metrics(group, 'fallen')
        summary[level] = {'n': len(group), 'standing': standing, 'fallen': fallen,
                          'unknown': sum(row['predicted'] == 'unknown' for row in group),
                          'macro_f1': (standing['f1'] + fallen['f1']) / 2}
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / 'pose_cases.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    content = json.dumps(summary, indent=2) + '\n'
    (args.output / 'pose_metrics.json').write_text(content, encoding='utf-8', newline='\n')
    print(content, end='')


if __name__ == '__main__':
    main()
