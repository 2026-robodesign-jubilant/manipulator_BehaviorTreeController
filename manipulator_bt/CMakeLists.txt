cmake_minimum_required(VERSION 3.8)
project(manipulator_bt)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(behaviortree_cpp REQUIRED)
find_package(manipulator_bt_msgs REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rclcpp_action REQUIRED)
find_package(std_msgs REQUIRED)

# スキルを書く側が使うヘッダだけのライブラリ（SkillServer）
add_library(skill_server INTERFACE)
target_include_directories(skill_server INTERFACE
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include/${PROJECT_NAME}>)
target_compile_features(skill_server INTERFACE cxx_std_17)
target_link_libraries(skill_server INTERFACE
  rclcpp::rclcpp
  rclcpp_action::rclcpp_action
  ${manipulator_bt_msgs_TARGETS})

# 木を回すノード
add_executable(bt_executor src/bt_executor.cpp)
target_include_directories(bt_executor PRIVATE include)
target_compile_features(bt_executor PUBLIC cxx_std_17)
target_link_libraries(bt_executor
  behaviortree_cpp::behaviortree_cpp
  rclcpp::rclcpp
  rclcpp_action::rclcpp_action
  ${manipulator_bt_msgs_TARGETS}
  ${std_msgs_TARGETS})

install(TARGETS skill_server EXPORT export_manipulator_bt)
install(TARGETS bt_executor DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY include/ DESTINATION include/${PROJECT_NAME})

ament_export_targets(export_manipulator_bt)
ament_export_dependencies(manipulator_bt_msgs rclcpp rclcpp_action)
ament_package()
