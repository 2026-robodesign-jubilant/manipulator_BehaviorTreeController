cmake_minimum_required(VERSION 3.8)
project(crane_x7_bt_template_external)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(std_msgs REQUIRED)

# 外部の変数を流すノード（キーボード入力）。スキルは template のものを使う
add_executable(keyboard_input src/keyboard_input.cpp)
target_compile_features(keyboard_input PUBLIC cxx_std_17)
target_link_libraries(keyboard_input rclcpp::rclcpp ${std_msgs_TARGETS})
install(TARGETS keyboard_input DESTINATION lib/${PROJECT_NAME})

install(DIRECTORY trees launch DESTINATION share/${PROJECT_NAME})

ament_package()
