"""Launch M6 arbitrator node and rosbridge_websocket on 127.0.0.1:9090."""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description() -> LaunchDescription:
    use_sim_time = LaunchConfiguration("use_sim_time")
    zones_path = LaunchConfiguration("zones_path")

    return LaunchDescription(
        [
            DeclareLaunchArgument("use_sim_time", default_value="true"),
            DeclareLaunchArgument("zones_path", default_value=""),
            Node(
                package="rosbridge_server",
                executable="rosbridge_websocket",
                name="rosbridge_websocket",
                output="screen",
                parameters=[
                    {
                        "address": "127.0.0.1",
                        "port": 9090,
                        "max_message_size": 16777216,
                        "use_sim_time": use_sim_time,
                    }
                ],
            ),
            Node(
                package="m6_arbitrator",
                executable="arbitrator_node",
                name="m6_arbitrator",
                output="screen",
                parameters=[
                    {
                        "use_sim_time": use_sim_time,
                        "zones_path": zones_path,
                    }
                ],
            ),
        ]
    )
