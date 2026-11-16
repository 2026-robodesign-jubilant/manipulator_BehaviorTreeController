cmake_minimum_required(VERSION 3.8)
project(manipulator_skill_msgs)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "action/AlignToTarget.action"
  "action/ReadText.action"
  "action/Speak.action"
  "action/PlayMotion.action"
  "action/MoveToNamedPose.action"
)

ament_package()
