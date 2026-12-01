cmake_minimum_required(VERSION 3.8)
project(m1_sim_nav)

find_package(ament_cmake REQUIRED)

install(DIRECTORY config launch models urdf worlds DESTINATION share/${PROJECT_NAME})
install(PROGRAMS scripts/robot_pose_publisher DESTINATION lib/${PROJECT_NAME})

ament_package()
