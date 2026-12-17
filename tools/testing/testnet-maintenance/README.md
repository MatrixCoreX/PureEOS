# 测试网一键清理和重启

从仓库根目录运行。使用服务器现有的 SSH 密钥和已核对的主机指纹文件。

```sh
python3 tools/testing/testnet-maintenance/testnet_maintenance.py --apply \
  --ssh-key /path/to/testnet-ssh-key \
  --known-hosts /path/to/testnet-known-hosts
```

- 默认只检查主机、外挂盘、剩余空间、启动 ID 和原生 RPC。
- `--cleanup-only` 执行已部署的测试网日志保留策略，并清理 APT 下载包缓存。
- `--apply` 清理后检查根盘是否满足原生节点的资源监控门槛，再通过 systemd 正常重启。使用重启前后的启动 ID 确认重启是否发生。若 SSH 中途断开，工具继续核对启动 ID。
- `--verify` 单独等待测试网恢复。默认等待 600 秒，也可以通过 `--wait-seconds` 设置。验证要求原生读写节点都在当前测试链上推进区块和不可逆高度，并确认公网首页和读写 RPC 的响应。

工具固定使用 TEST 主机名、外挂盘 UUID、当前链 ID 和 SSH 主机指纹。数据库、区块日志、密钥和最终性安全文件均保留。若返回 `RECOVERY_NOT_VERIFIED`，根据结果中的节点状态继续排查，并可用 `--verify` 复查。

2026-12-17 新测试网采用独立创世和新的链 ID `6c2c8e4a013bfa4846f43622b7c3bf83139050667401e1b39121b7908a2f54a7`。当前运行一个出块节点和一个读节点。历史健康接口状态会单独出现在结果中。
