from setuptools import find_packages, setup

package_name = "ammr_protocol_common"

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
    description="AMMR 프로토콜(0x1A/0x1B/0x1C) 헤더/코덱/식별자 공용 라이브러리",
    license="Proprietary",
    tests_require=["pytest"],
    entry_points={},
)
