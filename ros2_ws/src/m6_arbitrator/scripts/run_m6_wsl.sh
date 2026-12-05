#!/usr/bin/env bash
# One-click WSL2 Ubuntu 22.04 + ROS 2 Humble launcher for M6 arbitrator + rosbridge_websocket.
set -euo pipefail

export ROS_DOMAIN_ID=41
export ROS_LOCALHOST_ONLY=1
export RESCUEBOT_ASSETS_DIR="${RESCUEBOT_ASSETS_DIR:-/mnt/c/rescuebot_assets}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../../.." && pwd)"
ROS2_WS="${REPO_ROOT}/ros2_ws"
ZONES_PATH="${REPO_ROOT}/interfaces/zones.json"

# ROS 2 setup scripts reference unset AMENT_* variables; temporarily disable nounset.
set +u
source /opt/ros/humble/setup.bash
set -u

if [ "${M6_SKIP_BUILD:-0}" != "1" ] || [ ! -d "${ROS2_WS}/install/m6_arbitrator" ]; then
    echo "[M6] Building m6_arbitrator package..."
    (cd "${ROS2_WS}" && colcon build --packages-select m6_arbitrator)
fi

set +u
source "${ROS2_WS}/install/setup.bash"
set -u

echo "[M6] Launching rosbridge_websocket (127.0.0.1:9090) + m6_arbitrator (use_sim_time:=true)..."
exec ros2 launch m6_arbitrator m6_arbitrator.launch.py \
    use_sim_time:=true \
    "zones_path:=${ZONES_PATH}"
