# 测试网25个BP与存储恢复（2026-11-27）

已在原4核/8GiB服务器恢复25个可用BP，按21在岗、4候补轮换。最终核验为52注册、26永久封禁、1维护停机；原生21/15与近期至少21强投票保持。

## 补位结果

| 原封禁身份 | 新身份 | 创建IR | 资金IR | 注册IR |
| --- | --- | --- | --- | --- |
| genevacernai | genevacern11 | 3126108 | 3126121 | 3126175 |
| openaimodels | openaimode11 | 3123907 | 3124275 | 3125273 |
| anthropiclab | anthropicl11 | 3125392 | 3125405 | 3125458 |
| stabilityhub | stabilityh11 | 3126710 | 3126723 | 3127357 |

共12笔原始交易，各只广播一次，均经两个原生来源确认不可逆。civicbankers支出56004.0000 AIC，余额137978.0158→81974.0158；每节点14000AIC加1AIC RAM，10000AIC保证金保留。新账户Owner/Active只使用各自新账户密钥，账户/生产/P2P/BLS四角色独立且私钥留在服务器。供应量仍为100150000.0000 AIC，无增发、金库、旧选票或权限变更。

轮岗观察到在岗名单版本[3174, 3175, 3176, 3177]。openaimode11和anthropicl11已有双源不可逆出块证据；genevacern11和stabilityh11在本次最终观察时仍处于正常候补，缺席窗口与封禁均为0。当前25个节点都运行并跟上主链。

独立最终观察最大head延迟0.561秒、最大LIB延迟9.561秒，最少近期强投票21。这是一段有限观察，不作为长期可用性或TPS承诺。

## 原因与磁盘处理

自动脚本一直启用，且11月20日已完成Sydney补位。此次主要阻塞是根盘约15.7GiB低于补位25GiB/内存回收20GiB保留线，同时CPU排队压力高于普通新任务80门槛。原节点的永久封禁有链上缺席证据，现有资料不能证明CPU是每次封禁的唯一原因。

已核对并删除6663个已封禁节点独占的旧运行/状态/日志文件，释放约1.09GiB；清理时所有活动PID保持。独立密钥、防双签记录和唯一证据保留。

随后在线申请并挂载同机房80GB HDD外挂盘，API确认费用2美元/月。24组闲置SDK、旧链和归档经内容、属性与内部硬链接校验后迁移，原路径使用bind mount保留；fstab、UUID和磁盘flush均验证。活动链数据库仍在原盘。最终根盘可用32.67GiB，外挂盘可用62.53GiB。未重启服务器，未升级CPU套餐。

## 持续优化与自动任务

最高TPS统计的全历史查询在同一固定链数据上CPU用时1.225→0.292秒，完整结果一致，刷新间隔5→30秒。历史搜索索引和模板刷新1→5秒，11个索引文档数量保持增长，分片/副本/原始数据不变；历史搜索新记录可能多等几秒可见。新的15分钟轻量任务保留该设置，凭证仅在服务器使用。

补位等待改为轻量CPU PSI读取并等待30秒，推进步骤每15秒一次；完整校验与原交易不可逆核对保留。普通自动补位的每小时/每日/生命周期预算、80/90CPU门槛、内存/swap/磁盘与法定人数限制保持。本次用户明确要求补齐4个，按独立56004AIC上限顺序完成。

自动补位、受控内存回收、15分钟日志保留清理及历史刷新维护4个定时器均启用。最近一次普通补位状态为TARGET_FILLED。CPU仍紧张，后续自动任务继续遵守原资源与预算门槛。

## 保留的失败和核验边界

- R1cold migration stopped during read-only sparse source hash; firstcompleted tree retained, R2positively reconciled allremaining trees.
- Peak index created correctly; unchanged results confirmed, initial query-plan assertion failed. PIDselectors bycomm/exe refused before source/service changes; actual native processes use the bundled loader. R3qualified map-bound nativePIDs.
- Overly frequent5second full CPU-wait checks consumed measurable Python/systemd CPU. R3lightweight waiting corrected this without changing any transaction or native guard.
- Final registration already irreversible while CPUgate delayed receipt. Read-only two-source original-ID reconciliation closed the exact same job; zero new signatures/broadcasts.
- Initial8minute observer passed96native health samples and3schedule versions but failed its self-imposed allfour-new-producers assertion. Two new nodes remained normal FIFO standbys; failure preserved in FINAL_AUDIT_FAILURE.json. Final user-scope audit separately proves25eligible pool, real rotation, two produced/two standby, fresh runtimes and zero new absence windows.

一次性云盘创建/格式化/删除/迁移/资金/注册/只读收尾控制器均已完成，禁止重放。history_refresh.py为明确持续运行的幂等维护助手。所有私钥、口令、签名包、完整私密配置与防双签二进制仍只保留在服务器。

[结构化报告](REPORT.json) · [最终演示核验](DEMO_FINAL_AUDIT_RESULT.json) · [12笔交易审计](RECEIPT_AUDIT_RESULT.json) · [源代码](../../tools/testing/testnet-storage-recovery-20261127)
