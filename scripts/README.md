# 启动和联调脚本

各模块负责人维护自己的启动和环境检查命令，M1 与 M6 对齐 ROS 2 和跨端桥接配置。

启动脚本按 [接口契约 §2–3](../interfaces/CONTRACT.md) 配置 WSL2 仿真、Windows 资产路径和本机 rosbridge。脚本通过契约工具检查消息，业务话题由对应模块发布。

独立检查先在各端验证环境变量和依赖，再用 `python -X utf8 interfaces/mock_publisher.py --dry-run --all` 检查 Mock 消息。
