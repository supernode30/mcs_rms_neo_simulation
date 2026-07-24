from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("mcs_host", default_value="127.0.0.1"),
        DeclareLaunchArgument("mcs_port", default_value="7000"),
        DeclareLaunchArgument("amr_udp_host", default_value="127.0.0.1"),
        DeclareLaunchArgument("amr_status_port", default_value="17804"),
        DeclareLaunchArgument("amr_var_port", default_value="17800"),
        DeclareLaunchArgument("auth_hex", default_value="00" * 16),
        DeclareLaunchArgument("robot_id", default_value="1"),
        DeclareLaunchArgument("poll_interval", default_value="0.1"),

        Node(
            package="ammr_client",
            executable="ammr_client_node",
            name="ammr_client",
            output="screen",
            parameters=[{
                # ROS2 launch 는 파라미터를 임시 YAML 파일에 써서 노드에 넘기는데,
                # "0000...0" 처럼 숫자로만 된 문자열은 YAML 1.1 규칙상 8진수 정수로
                # 잘못 해석된다("auth_hex" 기본값이 전부 0이라 바로 이 버그에 걸림).
                # ParameterValue(..., value_type=...) 로 타입을 명시하면 YAML 추론을
                # 건너뛰고 정확한 타입으로 전달된다.
                "mcs_host": ParameterValue(LaunchConfiguration("mcs_host"), value_type=str),
                "mcs_port": ParameterValue(LaunchConfiguration("mcs_port"), value_type=int),
                "amr_udp_host": ParameterValue(LaunchConfiguration("amr_udp_host"), value_type=str),
                "amr_status_port": ParameterValue(LaunchConfiguration("amr_status_port"), value_type=int),
                "amr_var_port": ParameterValue(LaunchConfiguration("amr_var_port"), value_type=int),
                "auth_hex": ParameterValue(LaunchConfiguration("auth_hex"), value_type=str),
                "robot_id": ParameterValue(LaunchConfiguration("robot_id"), value_type=int),
                "poll_interval": ParameterValue(LaunchConfiguration("poll_interval"), value_type=float),
            }],
        ),
    ])
