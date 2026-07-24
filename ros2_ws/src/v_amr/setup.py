from setuptools import find_packages, setup

package_name = "v_amr"

setup(
    name=package_name,
    version="0.4.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="AMMR dev team",
    maintainer_email="dev@example.com",
    description="가짜 AMR (Hills UDP v1.2 시뮬레이터, fake/real 모드)",
    license="Proprietary",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            # ROS2 없이 로컬 검증/CI 용 (선형보간 fake 이동)
            "v_amr_fake = v_amr.simulator:main",
            # 실제 ROS2 humble + Nav2 시뮬레이션 연동용
            "v_amr_bridge = v_amr.ros2_bridge_node:main",
        ],
    },
)
