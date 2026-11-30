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

add_executable(bt_executor src/bt_executor.cpp)
target_include_directories(bt_executor PRIVATE include)
target_compile_features(bt_executor PUBLIC cxx_std_17)
target_link_libraries(bt_executor
  behaviortree_cpp::behaviortree_cpp
  rclcpp::rclcpp
  rclcpp_action::rclcpp_action
  ${manipulator_bt_msgs_TARGETS}
  ${std_msgs_TARGETS})

install(TARGETS bt_executor DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY include/ DESTINATION include/${PROJECT_NAME})

ament_package()
