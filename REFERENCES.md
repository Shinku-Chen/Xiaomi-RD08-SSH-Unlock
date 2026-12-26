# 参考资料与致谢

本方法来自公开研究与现成工具的交叉验证；本项目只是把在 **BE6500 Pro（RD08 1.1.123）** 上验证过的临时流程整理成可复现记录。

- [m1racle1217/miwifi-ssh-unlock](https://github.com/m1racle1217/miwifi-ssh-unlock) — 两条小米官方固件 SSH 解锁链、`set_global_enable` 参数注入原理及 RD08 1.1.123 验证记录。本项目使用其中的链 B 手工流程，未使用它的一键工具与持久化能力。
- [leafnsand/xiaomi-rp01-root](https://github.com/leafnsand/xiaomi-rp01-root) — 链 B 的发现与实现（上游致谢）。
- [h2ls/xiaomi-rd08-ssh](https://github.com/h2ls/xiaomi-rd08-ssh) — RD08 相关 SSH 解锁资料。
- [openwrt-xiaomi/xmir-patcher](https://github.com/openwrt-xiaomi/xmir-patcher) — 小米路由器通用固件补丁工具。
- [Soraray/BE6500-SSH-Tutorial](https://github.com/Soraray/BE6500-SSH-Tutorial) — BE6500 系列原厂固件 SSH 解锁记录（注意其测试固件是 RN02 / 1.0.64，不是 RD08 / 1.1.123）。
- [cyyjs/be6500-ssh](https://github.com/cyyjs/be6500-ssh) — BE6500 `local_access/set_global_enable` 注入示例。

相关固件行为：

- `/etc/init.d/dropbear` 启动前检查 `nvram get ssh_en` 和 `uci get ...version.CHANNEL`，必须临时绕过 `channel=release`。
- 本仓库的临时解锁只依赖内存盘 `/etc` 与 nvram 状态，没有添加 fw3 持久化规则；清理后重启不会保留 SSH。
