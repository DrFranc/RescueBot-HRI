#!/usr/bin/env bash
set -euo pipefail
experiment="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
bag="${1:-${RESCUEBOT_ASSETS_DIR:-/mnt/c/rescuebot_assets}/bags/m1_ruins_sample}"
topics=(/clock /tf /tf_static /scan /odom /map /robot_pose
        /camera/image_raw /camera/depth/image_raw /camera/camera_info)

if [[ -e "$bag" ]]; then
    printf 'Bag path already exists: %s\n' "$bag" >&2
    exit 2
fi

# DrvFs may not sustain uncompressed RGB-D writes. Keep the acquisition on
# WSL's native filesystem and publish the finished database to the caller's path.
staging="$(mktemp -d /tmp/m1-rosbag2.XXXXXXXX)"
local_bag="$staging/$(basename -- "$bag")"
recorder_log="$staging/recorder.txt"
printf 'Recording on the native filesystem at %s\n' "$local_bag"
env --default-signal=INT ros2 bag record --use-sim-time --storage sqlite3 --qos-profile-overrides-path \
    "$experiment/bag_qos.yaml" --max-cache-size 268435456 \
    -o "$local_bag" "${topics[@]}" > >(tee "$recorder_log") 2>&1 &
recorder=$!
finish_recording() {
    kill -INT "$recorder" 2>/dev/null || true
    wait "$recorder" || true
}
trap finish_recording EXIT

deadline=$((SECONDS + 20))
until grep -Fq 'All requested topics are subscribed' "$recorder_log"; do
    kill -0 "$recorder"
    if (( SECONDS >= deadline )); then
        printf 'Recorder discovery did not finish. See %s\n' "$recorder_log" >&2
        exit 1
    fi
    sleep 0.25
done
python3 "$experiment/capture_drive.py"
finish_recording
trap - EXIT
if grep -Fq 'Cache buffers lost messages' "$recorder_log"; then
    printf 'Recorder reported cache loss. Preserved acquisition at %s\n' "$local_bag" >&2
    exit 1
fi
ros2 bag info "$local_bag"
mkdir -- "$bag"
cp -a -- "$local_bag/." "$bag/"
