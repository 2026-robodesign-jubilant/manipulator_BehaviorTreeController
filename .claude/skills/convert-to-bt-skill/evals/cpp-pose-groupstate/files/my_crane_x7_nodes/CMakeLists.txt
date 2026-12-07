cmake_minimum_required(VERSION 3.8)
project(my_crane_x7_nodes)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(moveit_ros_planning_interface REQUIRED)
find_package(rclcpp REQUIRED)

add_executable(pose_groupstate src/pose_groupstate.cpp)
ament_target_dependencies(pose_groupstate moveit_ros_planning_interface rclcpp)
install(TARGETS pose_groupstate DESTINATION lib/${PROJECT_NAME})

ament_package()
