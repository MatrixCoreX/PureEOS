# 服务器端重建 25 个测试网节点

服务器入口为 `/usr/local/sbin/pureeos-rebuild25`，实现位于 `/opt/pureeos-rebuild25`。查看当前链 ID、已登记节点、委员会大小、阈值和已确认出块的节点数。

```sh
sudo /usr/local/sbin/pureeos-rebuild25 --status
```

预览下一次测试网重建时，只提供当前链 ID。要从独立创世重建，在服务器上运行以下命令，将 `CURRENT_CHAIN_ID` 替换为状态输出中的完整值。

```sh
sudo systemd-run --unit="pureeos-rebuild25-$(date +%Y%m%d%H%M%S)" \
  /usr/local/sbin/pureeos-rebuild25 --apply --expect-chain CURRENT_CHAIN_ID
```

重建生成新链 ID 和独立的 BP 密钥。脚本部署已核对的测试网 system、token、BP 薪酬和资源合同，初始化测试 AIC，并按旧名单注册和同步 25 个 BP。每个 BP 支付自身抵押并投票。旧网在新网接管公网入口后停机，脚本随后删除旧一代专用运行目录。对低配服务器，若旧一代已有 25 个 BP，会在启动新一代 BP 前平滑停下旧进程，保留其数据直到确认切换。

原合约每轮只接纳一席。新网投入使用时，已同步的候选节点按原规则逐步进入委员会。最终验收需要 21 个在岗、15 票不可逆门槛、4 个候补，以及 25 个不同 BP 的不可逆出块证据。用 `--status` 查看进度。若观察进程中断，可用 `--watch --expect-chain CURRENT_CHAIN_ID` 继续核对已发布的一代。脚本将链上交易、切换和清理的回执留在服务器这一代的工作目录中。
