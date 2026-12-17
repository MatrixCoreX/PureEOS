# 测试网 eosio.key 创建审核

在当前 TEST 链原子创建并初始化 `eosio.key`。WASM 和 ABI 沿用上一代实际运行版本。完整审查期为 1800 链秒，保留链上的 BP 否决机制。

`gptgenesisbp` 从现有测试余额支付 3.4438 AIC，全额用于本次原生 RAM 购买。合约的 owner 权限封印，active 仅为代码权限，账号为非特权账号。初始资产为 `eosio.token` 的 `4,AIC`，初始化参数见 `INIT.json`。
