from glob import glob
from setuptools import find_packages, setup

package_name = "m6_arbitrator"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/launch", glob("launch/*.launch.py")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Gu Qingyuan (M6)",
    maintainer_email="m6@rescuebot.local",
    description="M6 multimodal 7-state arbitrator and 4-level safety interlock for RescueBot-HRI.",
    license="MIT",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "arbitrator_node = m6_arbitrator.arbitrator_node:main",
        ],
    },
)
