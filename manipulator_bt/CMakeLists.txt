cmake_minimum_required(VERSION 3.8)
project(manipulator_bt)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(ament_index_cpp REQUIRED)
find_package(behaviortree_cpp REQUIRED)
find_package(manipulator_skill_msgs REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rclcpp_action REQUIRED)
find_package(std_msgs REQUIRED)
find_package(tf2 REQUIRED)
find_package(tf2_ros REQUIRED)

# --- BT ノードのプラグイン（bt_executor が plugin_libs から読み込む） ---
add_library(manipulator_bt_skill_nodes SHARED src/plugins/skill_action_nodes.cpp)
target_link_libraries(manipulator_bt_skill_nodes PUBLIC
  behaviortree_cpp::behaviortree_cpp
  rclcpp::rclcpp
  rclcpp_action::rclcpp_action
  ${manipulator_skill_msgs_TARGETS})

add_library(manipulator_bt_condition_nodes SHARED src/plugins/condition_nodes.cpp)
target_link_libraries(manipulator_bt_condition_nodes PUBLIC
  behaviortree_cpp::behaviortree_cpp
  rclcpp::rclcpp
  ${std_msgs_TARGETS}
  tf2::tf2
  tf2_ros::tf2_ros)

foreach(lib manipulator_bt_skill_nodes manipulator_bt_condition_nodes)
  target_include_directories(${lib} PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include/${PROJECT_NAME}>)
  target_compile_features(${lib} PUBLIC cxx_std_17)
  # BT_REGISTER_NODES をプラグイン用の関数として出力させる
  target_compile_definitions(${lib} PRIVATE BT_PLUGIN_EXPORT)
endforeach()

# --- 木を tick するノード ---
add_executable(bt_executor src/bt_executor.cpp)
target_compile_features(bt_executor PUBLIC cxx_std_17)
target_link_libraries(bt_executor
  ament_index_cpp::ament_index_cpp
  behaviortree_cpp::behaviortree_cpp
  rclcpp::rclcpp
  tf2_ros::tf2_ros)

install(TARGETS manipulator_bt_skill_nodes manipulator_bt_condition_nodes
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION bin)
install(TARGETS bt_executor DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY include/ DESTINATION include/${PROJECT_NAME})
install(DIRECTORY trees config launch DESTINATION share/${PROJECT_NAME})

ament_export_include_directories(include/${PROJECT_NAME})
ament_export_dependencies(behaviortree_cpp rclcpp rclcpp_action)
ament_package()
