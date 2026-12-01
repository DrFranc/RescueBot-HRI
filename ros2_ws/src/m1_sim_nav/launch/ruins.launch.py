import os
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, SetEnvironmentVariable, Shutdown
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    share = Path(get_package_share_directory('m1_sim_nav'))
    waffle_models = Path(get_package_share_directory('turtlebot3_gazebo')) / 'models'
    nav2_share = Path(get_package_share_directory('nav2_bringup'))
    clock = {'use_sim_time': True}
    nav = str(share / 'config' / 'nav2.yaml')
    nav_odom_env = {
        'RMW_IMPLEMENTATION': 'rmw_fastrtps_cpp',
        'FASTRTPS_DEFAULT_PROFILES_FILE': str(share / 'config' / 'nav2_odom_qos.xml'),
        'RMW_FASTRTPS_USE_QOS_FROM_XML': '0',
    }
    nav_enabled = IfCondition(LaunchConfiguration('enable_nav'))
    gui = IfCondition(LaunchConfiguration('gui'))
    robot_description = (share / 'urdf' / 'ruins_waffle.urdf').read_text(encoding='utf-8')

    nodes = [
        DeclareLaunchArgument('gui', default_value='false', description='Show Gazebo GUI'),
        DeclareLaunchArgument('rviz', default_value='false', description='Show Nav2 RViz'),
        DeclareLaunchArgument('enable_nav', default_value='true', description='Start Nav2'),
        DeclareLaunchArgument(
            'enable_local_relay', default_value='false',
            description='M1-only simulation with M6 disconnected. Bypasses M6 arbitration.'),
        SetEnvironmentVariable('GALLIUM_DRIVER', 'd3d12'),
        SetEnvironmentVariable('MESA_D3D12_DEFAULT_ADAPTER_NAME', 'NVIDIA'),
        SetEnvironmentVariable('GAZEBO_MODEL_DATABASE_URI', ''),
        SetEnvironmentVariable('GAZEBO_MODEL_PATH', os.pathsep.join(filter(None, (
            str(share / 'models'), str(waffle_models), '/usr/share/gazebo-11/models',
            os.environ.get('GAZEBO_MODEL_PATH'),
        )))),
        ExecuteProcess(
            cmd=['gzserver', '--verbose', str(share / 'worlds' / 'ruins_world.world'),
                 '-s', 'libgazebo_ros_init.so', '-s', 'libgazebo_ros_factory.so',
                 '--ros-args', '--params-file', str(share / 'config' / 'gazebo.yaml')],
            output='screen', name='ruins_gzserver',
            on_exit=Shutdown(reason='Gazebo server exited')),
        ExecuteProcess(cmd=['gzclient'], condition=gui, output='screen'),
        Node(
            package='robot_state_publisher', executable='robot_state_publisher',
            parameters=[clock, {'robot_description': robot_description}], output='screen'),
        Node(
            package='gazebo_ros', executable='spawn_entity.py', output='screen',
            arguments=['-entity', 'ruins_waffle', '-file',
                       str(share / 'models' / 'ruins_waffle' / 'model.sdf'),
                       '-x', '0.0', '-y', '0.0', '-z', '0.01', '-timeout', '90'],
            parameters=[clock]),
        Node(
            package='slam_toolbox', executable='async_slam_toolbox_node', name='slam_toolbox',
            parameters=[str(share / 'config' / 'slam.yaml'), clock], output='screen'),
        Node(
            package='m1_sim_nav', executable='robot_pose_publisher',
            parameters=[clock], output='screen'),
        Node(
            package='rviz2', executable='rviz2', parameters=[clock], output='screen',
            arguments=['-d', str(nav2_share / 'rviz' / 'nav2_default_view.rviz')],
            condition=IfCondition(LaunchConfiguration('rviz'))),
        Node(
            package='topic_tools', executable='relay', name='m1_local_relay', output='screen',
            arguments=['/cmd_vel_nav', '/cmd_vel_safe'], parameters=[clock],
            condition=IfCondition(LaunchConfiguration('enable_local_relay'))),
    ]

    # Humble's generic Nav2 launch includes a velocity smoother which publishes on cmd_vel.
    # Start the servers directly so cancellation zeroes reach M6 without smoothing.
    servers = (
        ('nav2_controller', 'controller_server', 'controller_server'),
        ('nav2_smoother', 'smoother_server', 'smoother_server'),
        ('nav2_planner', 'planner_server', 'planner_server'),
        ('nav2_behaviors', 'behavior_server', 'behavior_server'),
        ('nav2_bt_navigator', 'bt_navigator', 'bt_navigator'),
        ('nav2_waypoint_follower', 'waypoint_follower', 'waypoint_follower'),
    )
    for package, executable, name in servers:
        nodes.append(Node(
            package=package, executable=executable, name=name,
            output='screen', condition=nav_enabled, parameters=[nav, clock],
            remappings=[('cmd_vel', '/cmd_vel_nav')],
            additional_env=(nav_odom_env if name in ('controller_server', 'bt_navigator') else None),
        ))
    nodes.append(Node(
        package='nav2_lifecycle_manager', executable='lifecycle_manager',
        name='lifecycle_manager_navigation', condition=nav_enabled, output='screen',
        parameters=[clock, {'autostart': True, 'node_names': [name for _, _, name in servers]}],
    ))
    return LaunchDescription(nodes)
