#!/usr/bin/env bash
set -euo pipefail
experiment="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
bag="${1:-${RESCUEBOT_ASSETS_DIR:-/mnt/c/rescuebot_assets}/bags/m1_ruins_sample}"
topics=(/tf /tf_static /scan /odom /map /robot_pose
        /camera/image_raw /camera/depth/image_raw /camera/camera_info)

if ros2 node list --no-daemon | grep -Eq '^(/gazebo|/ruins_rgbd|/robot_pose_publisher|/rosbag2_player)$'; then
    printf 'Stop live simulation and any existing player in this ROS domain first.\n' >&2
    exit 2
fi
ros2 bag info "$bag"
python3 - "$bag" /clock "${topics[@]}" <<'PY'
from pathlib import Path
import sys

import yaml

metadata = yaml.safe_load((Path(sys.argv[1]) / 'metadata.yaml').read_text(encoding='utf-8'))
info = metadata['rosbag2_bagfile_information']
counts = {entry['topic_metadata']['name']: entry['message_count']
          for entry in info['topics_with_message_count']}
missing = [topic for topic in sys.argv[2:] if counts.get(topic, 0) == 0]
duration = info['duration']['nanoseconds'] / 1e9
if missing or not 30 <= duration <= 60:
    raise SystemExit(f'Invalid recording: empty/missing={missing}, duration={duration:.3f}s')
print(f'All {len(sys.argv[2:])} required topics are nonempty ({duration:.3f} simulated seconds).')
PY

replay_bag="$bag"
if [[ "$(realpath -- "$bag")" == /mnt/[a-z]/* ]]; then
    # A sequential copy avoids SQLite read-ahead starvation through DrvFs.
    replay_dir="$(mktemp -d /tmp/m1-rosbag2-replay.XXXXXXXX)"
    replay_bag="$replay_dir/$(basename -- "$bag")"
    cp -a -- "$bag" "$replay_bag"
fi
python3 "$experiment/stream_check.py" --seconds 67 --require-markers &
checker=$!
trap 'kill "$checker" 2>/dev/null || true' EXIT
ros2 bag play "$replay_bag" --clock --delay 2 --qos-profile-overrides-path "$experiment/bag_qos.yaml" \
    --topics "${topics[@]}"
wait "$checker"
trap - EXIT
