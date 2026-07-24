from setuptools import find_packages, setup

package_name = "ammr_client"

setup(
    name=package_name,
    version="0.4.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/launch", ["launch/ammr_client.launch.py"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="AMMR dev team",
    maintainer_email="dev@example.com",
    description="MCS AMMR TCP 서버와 연동하는 브릿지 노드 (0x1A/0x1B/0x1C)",
    license="Proprietary",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            # 실제 ROS2 humble 배포용 (v_mc/v_arm 과 실제 토픽으로 통신)
            "ammr_client_node = ammr_client.ros2_node:main",
            # ROS2 없이 로컬 검증/CI 용 (SimNodeAdapter 대역)
            "ammr_client_sim = ammr_client.client_app:main",
        ],
    },
)
