cmake_minimum_required(VERSION 3.8)
project(manipulator_bt_crane_x7)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(angles REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(manipulator_bt_msgs REQUIRED)
find_package(moveit_ros_planning_interface REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rclcpp_action REQUIRED)
find_package(tf2_geometry_msgs REQUIRED)

# スキルのサーバ。1つのスキルが1つのノード
foreach(skill pick_and_place_server home_server)
  add_executable(${skill} src/${skill}.cpp)
  target_include_directories(${skill} PRIVATE include)
  target_compile_features(${skill} PUBLIC cxx_std_17)
  target_link_libraries(${skill}
    angles::angles
    moveit_ros_planning_interface::moveit_move_group_interface
    rclcpp::rclcpp
    rclcpp_action::rclcpp_action
    tf2_geometry_msgs::tf2_geometry_msgs
    ${geometry_msgs_TARGETS}
    ${manipulator_bt_msgs_TARGETS})
  install(TARGETS ${skill} DESTINATION lib/${PROJECT_NAME})
endforeach()

install(DIRECTORY include/ DESTINATION include/${PROJECT_NAME})
install(DIRECTORY trees launch DESTINATION share/${PROJECT_NAME})

ament_package()
