---
name: xiaomi-router-ipv6-dns
description: >-
  当需要处理家庭网络中的 IPv6 DNS（含小米路由器 IPv6 DNS 单独配置、绕过网页联动、保留 IPv6 但关闭 IPv6 DNS/RDNSS、排查 link-local 覆盖），
  在光猫上关闭 IPv6 DNS 下发、禁止 DNS 使用 IPv6 解析、让下级设备只使用 IPv4 DNS，或离线解密/重加密小米路由器配置备份核对 IPv6/DHCP 配置、通过备份还原关闭 IPv6 DNS 下发时使用。
  正样本："小米路由器 IPv6 DNS 怎么单独配"、"网页没法单独配 IPv6 DNS"、"用接口改小米路由器的 IPv6 DNS"、
  "小米路由器保留 IPv6 但关闭 IPv6 DNS"、"小米路由器 RA/DHCPv6 不下发 IPv6 DNS"、"小米路由器配置备份怎么解密"、"用配置备份还原关闭 IPv6 DNS 下发"、
  "光猫 IPv6 关闭下发"、"光猫不要下发 IPv6 DNS"、"光猫所有 DNS 都用 IPv4 解析"、"下级设备只能拿到 IPv4 DNS"、
  "set custom IPv6 DNS on Xiaomi router"、"disable IPv6 DNS advertisement on ONT and use IPv4 DNS only"。
  仅调整 OpenClash 规则/DNS 劫持、普通 IPv4 DNS 故障排查，或只改终端 DNS 设置时不触发。
---

# 光猫与小米路由器 IPv6 DNS / IPv4-only 配置

## 先判断目标

- **要光猫不下发 IPv6 DNS，且所有 DNS 只走 IPv4**：走「光猫」部分，不在小米路由器上配置自定义 IPv6 DNS；还要在下级小米路由器关闭 IPv6 / DHCPv6 DNS，否则客户端仍会拿到小米自己的 IPv6 DNS（通常是 link-local）。
- **要在保留 IPv6 时给小米路由器单独配置上游 IPv6 DNS**：走「小米路由器：单独配置 IPv6 DNS」部分。
- **要在小米路由器上保留 IPv6 地址能力、只关闭 IPv6 DNS 下发**：走「小米路由器：保留 IPv6、仅关闭 IPv6 DNS（RD08 / 1.1.123 UCI）」部分；Web/API 没有这个独立开关。普通重启保留 UCI，但 Web 端重新保存 IPv6 配置有覆盖风险。
- **要把小米路由器的 IPv6 完全关掉**：在小米 Web/App 关闭 IPv6，再让终端重连验证。
- **只想排查光猫 vs 小米到底是谁在下发 IPv6 DNS**：先看客户端拿到的 IPv6 DNS 地址。光猫通常是自己 LAN 的地址；下级小米常见的是自己的 `fe80::...` link-local。再对照两端配置。

## 光猫：关闭 IPv6 DNS 下发与 IPv4-only 解析

### 适用范围

OpenWrt / ZWRT 光猫作为出口时，需要满足：

- 不再通过 RA 或 DHCPv6 向 LAN / 下级路由器下发 IPv6 DNS；
- 光猫自身 dnsmasq 只使用 IPv4 上游 DNS 解析；
- 下级设备最终只收到 IPv4 DNS 服务器。

### 约束来源

2026-12-26，用户要求：光猫不应下发任何 IPv6 DNS，所有 DNS 都用 IPv4 解析，下级设备只使用 IPv4 DNS。随后补充记录“光猫 IPv6 关闭下发，以及 DNS 关闭 IPv6 解析”为长期规则。

### 关键结论

- “不下发 IPv6 DNS”默认指关闭 RA RDNSS 和 DHCPv6 DNS：`dhcp.lan.dhcpv6='disabled'`、`dhcp.lan.ra_dns='0'`。RA 仍可继续下发 IPv6 前缀/路由。
- 只有用户明确要求“光猫完全不下发 IPv6 地址/前缀”时，才同时关闭 `dhcp.lan.ra`（设为 `disabled`）；默认不要顺带关闭 IPv6 连通性。
- 光猫自身 DNS 仅走 IPv4：dnsmasq 设 `noresolv='1'`，显式配置 IPv4 `server`。`/tmp/resolv.conf.d/resolv.conf.auto` 中可能仍由 PPPoE 写入 IPv6 nameserver，但只要 `noresolv=1`，dnsmasq 不再读取它。
- 光猫无法阻止下级路由器在自己的 LAN 上广播它自己的 IPv6 DNS（常见为其 link-local）。终端仍拿到 IPv6 DNS 时，必须在下级路由器关闭 IPv6 / DHCPv6 DNS。

### 前置

- 可登录光猫 root shell（地址记为 `<ont-ip>`）。
- 确认当前 DHCPv4 服务、dnsmasq 和 odhcpd 正常工作。
- 记录现有 IPv4 上游 DNS，可用占位符 `<IPv4-DNS1>`、`<IPv4-DNS2>`；不要把实际地址写进 Shinku。
- 如存在自定义 `server=/domain/...` 规则，先检查并保留，不能整段覆盖。

### 步骤

1. 备份 DHCP/UCI 配置：

```sh
cp -a /etc/config/dhcp /root/dhcp.backup-<date>
```

2. 关闭光猫向 LAN 下发 IPv6 DNS，保留 DHCPv4 和 IPv6 地址下发：

```sh
uci set dhcp.lan.dhcpv4='server'
uci set dhcp.lan.dhcpv6='disabled'
uci set dhcp.lan.ra='server'
uci set dhcp.lan.ra_dns='0'
uci commit dhcp
/etc/init.d/odhcpd restart
```

仅在用户明确要求完全关闭 LAN IPv6 时，另设：

```sh
uci set dhcp.lan.ra='disabled'
uci commit dhcp
/etc/init.d/odhcpd restart
```

3. 验证 RA 不再携带 RDNSS：

```sh
tcpdump -i br-lan -n -vv 'icmp6 && ip6[40] == 134'
```

确认 RA 中无 `nd_opt_rdnss`；仍可看到前缀、路由和 MTU。重启 `odhcpd` 不一定会立即发 RA，必要时等待周期 RA 或从 LAN 发 Router Solicitation 后再抓包，不能只凭几秒无包就判定失败。

同时检查 dnsmasq 运行时配置：只能存在 DHCPv4 range，不应出现 IPv6 DNS / DHCPv6 下发。

4. 让光猫 dnsmasq 只用 IPv4 上游解析：

```sh
# 如无自定义 server 规则，先清理旧 server 列表；有自定义规则则保留
uci -q delete dhcp.@dnsmasq[0].server
uci set dhcp.@dnsmasq[0].noresolv='1'
uci add_list dhcp.@dnsmasq[0].server='<IPv4-DNS1>'
uci add_list dhcp.@dnsmasq[0].server='<IPv4-DNS2>'
uci commit dhcp
/etc/init.d/dnsmasq restart
```

不要填入 IPv6 DNS 地址。不要用 `filter_aaaa='1'` 代替本步骤：它过滤 AAAA 记录，不阻止 dnsmasq 使用 IPv6 上游 DNS，也不阻止下发 IPv6 DNS。

5. 验证：

```sh
grep -E '^(no-resolv|server=)' /var/etc/dnsmasq.conf.*
```

- 应存在 `no-resolv`，所有 `server=` 都是 IPv4。
- 从客户端通过 IPv4 查询 `<ont-ip>`，解析正常。
- 在 Windows 客户端检查 `Get-DnsClientServerAddress` 和 `netsh interface ipv6 show dnsservers`；下级设备不应再拿到 IPv6 DNS。
- 若仍看到下级路由器 link-local 的 IPv6 DNS，检查并关闭下级路由器的 IPv6 DNS / DHCPv6，不要误判为光猫仍在下发。

### 失败恢复

- 解析失败：检查 IPv4 DNS 是否可从光猫访问；必要时先设 `dhcp.@dnsmasq[0].noresolv='0'` 并重启 dnsmasq，临时恢复。
- 回滚光猫配置：恢复 `/root/dhcp.backup-<date>`，然后重启 dnsmasq 和 odhcpd。
- 不要为了恢复 DNS 随意重启 WAN / PPPoE；先改 dnsmasq 配置并验证。

## 小米路由器：单独配置 IPv6 DNS

### 适用范围

小米/Redmi 路由器的 MiWiFi 后台（含 BE6500 Pro）。网页把“手动配置DNS”和“上网方式”联动，Passthrough 下不显示 DNS 输入框；需要单独写 IPv6 DNS 时走 xqnetwork 接口。

注意：客户端通常仍显示路由器自己的 `fe80::...` 作为 DNS（原厂固件行为）；如果目标是让客户端完全不用 IPv6 DNS，应直接关闭小米路由器的 IPv6 / DHCPv6 DNS。

### 前置

- 已登录路由器后台，地址形如 http://<router-ip>/cgi-bin/luci/;stok=<stok>/web/...
- 从地址栏取当前 stok。stok 是会话令牌，会随登录变化，不要写进仓库或分享。
- 默认路由器地址 192.168.31.1；其它地址替换 <router-ip>。
- 准备两个 IPv6 DNS 地址；link-local 地址在网页里要展开成 8 组四位十六进制，接口接受标准写法。

### 关键结论

- set_wan6_v2 的 ipv6_mode=pi_relay（网页显示 Passthrough）也接受 dns1/dns2，可绕过网页联动。
- 网页的“手动配置DNS”只在 DHCPv6 / 静态 IPv6 下出现；Passthrough 表单没有 DNS 字段。
- 可用组合：pi_relay + peerdns=0 + 自定义 DNS + 局域网 mode=0（Auto）或 mode=3（SLAAC+RDNSS）。
- 客户端通常仍显示路由器自己的 fe80::... 作为 DNS（原厂固件行为）；自定义 DNS 是路由器上游在使用。要让客户端直接显示自定义 DNS，需要 OpenWrt 的 RA/RDNSS，原厂固件做不到。

### 步骤

1. 读当前配置：

```bash
curl "http://<router-ip>/cgi-bin/luci/;stok=<stok>/api/xqnetwork/get_wan6_v2"
curl "http://<router-ip>/cgi-bin/luci/;stok=<stok>/api/xqnetwork/get_lan6_v2"
```

2. 写 WAN6 的 IPv6 DNS（Passthrough 下同样可用）：

```bash
curl -X POST \
  --data-raw 'ipv6_mode=pi_relay&peerdns=0&dns1=<DNS1>&dns2=<DNS2>' \
  "http://<router-ip>/cgi-bin/luci/;stok=<stok>/api/xqnetwork/set_wan6_v2"
```

3. 写局域网 IPv6 模式：

```bash
# mode=0 Auto；mode=3 SLAAC+RDNSS
curl -X POST --data-raw 'mode=3&ip6assign=64' \
  "http://<router-ip>/cgi-bin/luci/;stok=<stok>/api/xqnetwork/set_lan6_v2"
```

返回 {"code":0} 即成功。

### 验证

```bash
curl "http://<router-ip>/cgi-bin/luci/;stok=<stok>/api/xqnetwork/get_wan6_info_v2"
```

- ipv6_mode 为 pi_relay
- dns 为写入的 <DNS1> / <DNS2>
- up 为 true
- 客户端 ping -6 <公网 IPv6> 能通；nslookup 能解析

### 失败恢复

- IPv6 断：先设 ipv6_mode=pi_relay，再设局域网 mode=0（Auto）；这是验证过能恢复的组合。
- 仍不通：重启光猫和路由器，再查 get_wan6_info_v2。
- 不要用 ipv6_mode=static 硬填动态前缀；上游不放行时 ping6/traceroute6 会超时。
- ipv6_mode=dhcpv6 可能拿不到 WAN IPv6 地址，只生成 ULA；拿不到就回 pi_relay。
- ipv6_mode=passthrough 可能返回“IPv6 WAN模式错误”；用 pi_relay。

### 硬规矩

- stok、宽带账号、密码、公网地址、DNS 地址等运行值不写进 Shinku；用 <stok> / <DNS1> 占位。
- 不把局域网 IPv4 DNS 地址填进 IPv6 DNS；IPv6 DNS 必须是 IPv6 地址。
- 改完确认 get_wan6_info_v2 的 up 和 ping6，再向用户报告成功。
- 网页上能单独配时优先用网页；网页联动导致无法单独配时才走接口。

### 实例：DNS2 用公共 IPv6 DNS

第一个 DNS 是内网 link-local、第二个用公共 IPv6 DNS 时，可在 set_wan6_v2 里直接写压缩地址，不必展开成 8 组：

    ipv6_mode=pi_relay&peerdns=0&dns1=<内网 DNS>&dns2=2402:4e00::

例中的 2402:4e00:: 是腾讯 Public DNS。写入后 get_wan6_info_v2 的 dns 应为 ["<内网 DNS>","2402:4e00::"]，up 仍为 true，ping6 仍通；客户端仍显示路由器 link-local 属于原厂固件行为。

## 小米路由器：保留 IPv6、仅关闭 IPv6 DNS（RD08 / 1.1.123 UCI）

### 适用范围

- 小米 BE6500 Pro（RD08 / 官方固件 1.1.123）实测通过；其它型号或固件先核对脚本，不直接套用。
- 目标：保留 LAN / 下级设备的 IPv6 地址与 IPv6 出口，但不再通过 RA 或 DHCPv6 向客户端下发 IPv6 DNS。
- 小米 Web/API 没有 `ra_dns`、`dhcpv6`、`ra_flags` 的独立开关；仅在用户确认下临时 SSH 进入 root shell 用 UCI 修改，完成后关闭 SSH 并清理。
- 用户要求连 IPv6 地址一起关闭时，改走直接关闭 IPv6 的方案，不用本节。

### 步骤

1. 备份 DHCP UCI：

```sh
cp -a /etc/config/dhcp /tmp/dhcp.bak-<date>
```

2. 保留 RA / SLAAC 下发地址，关闭 DHCPv6 与 RA DNS：

```sh
uci set dhcp.lan.ra='server'
uci set dhcp.lan.ra_dns='0'
uci set dhcp.lan.dns_service='0'
uci set dhcp.lan.dhcpv6='disabled'
uci -q delete dhcp.lan.ra_flags
uci add_list dhcp.lan.ra_flags='none'
uci commit dhcp
/etc/init.d/odhcpd restart
```

3. 核对路由器配置：

```sh
uci show dhcp.lan | grep -E 'ra=|ra_dns|dns_service|dhcpv6|ra_flags'
```

- 保留 `ra='server'`，继续通过 RA 下发 IPv6 前缀与地址。
- `dhcpv6='disabled'` 停止 DHCPv6；`ra_flags='none'` 去掉 `managed-config` / `other-config`，客户端不会继续等待 DHCPv6。
- `ra_dns='0'` 关闭 RA RDNSS；`dns_service='0'` 是 1.1.123 上的配套设置。
- 不要设 `ra='disabled'` 或关闭 IPv6，否则 IPv6 地址和连通性会一起丢失；关闭 DHCPv6 后客户端仍应通过 RA / SLAAC 保留 IPv6 地址。

4. 让客户端刷新旧租约并验证：

- Windows 可能保留旧的 DHCPv6 DNS，直到接收新 RA 或释放租约。
- 执行 `ipconfig /release6 "<网卡>"`；仍显示旧 DNS 时，临时切换该网卡的 IPv6 RouterDiscovery 禁用/启用（或重连网卡）触发新 RA。DHCPv6 关闭后 `ipconfig /renew6` 超时属正常。
- 验证：
  - `Get-DnsClientServerAddress`：IPv6 DNS 为空，IPv4 DNS 正常。
  - `Get-NetIPAddress -InterfaceAlias "<网卡>" -AddressFamily IPv6`：仍有公网 IPv6 / RA / SLAAC 地址。
  - `curl -6` 访问 IPv6 测试地址成功。

### 重启持久化与覆盖风险

- `uci commit dhcp` 写入持久配置，普通重启保留；开机执行的 `/usr/sbin/ipv6.sh reload` 只拉起 WAN6 / 重启 dnsmasq，不改 `dhcp.lan`。
- 固件 `/usr/sbin/ipv6.sh` 中的 `ipv6_old_cfg_to_v2`（`cfg_to_v2` 动作）会重写 `dhcp.lan.dhcpv6='server'`、`ra='server'` 和 `ra_flags='managed-config' 'other-config'`；在小米 Web/App 重新保存 IPv6 配置或固件迁移触发该转换时，IPv6 DNS 下发会恢复。保存后必须复查 `uci show dhcp.lan` 和客户端 DNS。
- `ipv6_cfg_v2_to_new` 在 `ipv6.globals.subver=1` 时提前返回；升级固件或恢复出厂设置会清除自定义 UCI。
- 回滚：

```sh
cp /tmp/dhcp.bak-<date> /etc/config/dhcp
/etc/init.d/odhcpd restart
```

### 配置备份核对（脚本）

- 小米 Web/App 导出的配置备份是 `YYYY-MM-DD--HH_MM_SS.tar.gz`，内含 `cfg_backup.des`（模块列表）和加密的 `cfg_backup.mbu`（JSON）。
- 备份里的 `mi_lan_info` 保存完整 `network.lan` 与 `dhcp.lan`，因此包含 `ra`、`ra_dns`、`dns_service`、`dhcpv6`、`ra_flags` 等配置。
- 使用本 skill 的 `scripts/miwifi_backup.py` 离线核对或重打包（在 `Skills/xiaomi-router-ipv6-dns` 目录执行）：

```bash
# 只看指定字段，不落盘明文
python3 scripts/miwifi_backup.py inspect <backup.tar.gz> \
  --sn <SN> --lan-mac <LAN MAC> \
  --path mi_lan_info.dhcp --keys ra,ra_dns,dns_service,dhcpv6,ra_flags

# 解密为可编辑 JSON（含敏感信息）
python3 scripts/miwifi_backup.py decrypt <backup.tar.gz> <config.json> \
  --sn <SN> --lan-mac <LAN MAC>

# 修改 JSON 后重新加密
python3 scripts/miwifi_backup.py encrypt <config.json> <repacked.tar.gz> \
  --sn <SN> --lan-mac <LAN MAC>
```

- 备份密钥由 SN 前 5 位 + LAN MAC 派生，备份与设备绑定，换设备无法解密。
- 解密 JSON 含 Wi-Fi、管理员和宽带凭据；只用于本地核对，输出文件不要进 Shinku/仓库或公开目录。
- 脚本格式参考 `karuboniru/miwifi-backup`；不要将真实 SN、LAN MAC、密钥或解密结果写入 Shinku。

### 通过备份文件还原关闭 IPv6 DNS 下发

适用于 RD08 / 1.1.123：配置备份的 `mi_lan_info` 保存完整 `network.lan` 与 `dhcp.lan`。在不方便重新开 SSH 的情况下，可以在备份 JSON 中写入目标配置，重新加密后从 Web/App 配置恢复入口还原，从而保留 IPv6 地址但关闭 IPv6 DNS 下发。

- 使用当前设备刚导出的备份作为底稿；旧备份还会覆盖 `mi_wifi_info`、`mi_network_info`、`mi_basic_info`（Wi-Fi、管理密码、WAN 等），不要为了改一个 DHCP 项恢复过期备份。
- 备份与设备绑定，必须使用当前设备的 SN 前 5 位 + LAN MAC 解密和重加密。

步骤：

1. 导出当前设备备份并解密（明文只留本地，不进仓库）：

```bash
python3 scripts/miwifi_backup.py decrypt <backup.tar.gz> <config.json> \
  --sn <SN> --lan-mac <LAN MAC>
```

2. 编辑 `<config.json>` 中的 `config.mi_lan_info.dhcp`，写入目标值（字段缺失时补上）：

```json
{
  "ra": "server",
  "ra_dns": "0",
  "dns_service": "0",
  "dhcpv6": "disabled",
  "ra_flags": ["none"]
}
```

- `ra` 保持 `server`，继续通过 RA 下发 IPv6 地址；`dhcpv6` 设为 `disabled`；`ra_flags` 必须是数组 `["none"]`。
- 不要动 `mi_lan_info` 之外不相关模块；保留当前备份里的其它字段。

3. 用同一设备的 SN / LAN MAC 重加密：

```bash
python3 scripts/miwifi_backup.py encrypt <config.json> <fixed-backup.tar.gz> \
  --sn <SN> --lan-mac <LAN MAC>
```

4. 在小米 Web/App 的配置恢复入口上传 `<fixed-backup.tar.gz>`，按提示恢复并在需要时重启。

5. 恢复后验证：

- 重新导出备份并执行 `scripts/miwifi_backup.py inspect`，核对 `mi_lan_info.dhcp` 中 `ra`、`ra_dns`、`dns_service`、`dhcpv6`、`ra_flags`。
- 客户端检查：`Get-DnsClientServerAddress` 的 IPv6 DNS 为空，`Get-NetIPAddress -AddressFamily IPv6` 仍有 IPv6 地址，`curl -6` 可通。
- 旧 IPv6 DNS 租约未清时，执行 `ipconfig /release6 "<网卡>"` 或重连网卡 / 切换 RouterDiscovery 后再验证。

注意：

- 如果恢复后固件仍重写 `dhcp.lan`（例如再在 Web 保存 IPv6 设置或触发固件迁移），回到上一节用 SSH / UCI 重设，并按“重启持久化与覆盖风险”复查。
- 本流程基于原厂备份与恢复结构；加解密已实测，Web 恢复动作未在本机复测，恢复前保留当前可用备份以便回滚。

### 硬规矩

- 不把具体 IPv6 地址、DNS 地址、stok 或密钥写进 Shinku。
- 临时 SSH 用完即清理，确认 22 端口关闭。
- 在小米 Web 重新保存 IPv6 设置后，必须先复查再报告配置仍生效。

## 总硬规矩与边界

- 具体 DNS 地址、公网地址、宽带账号、LOID、密码、stok 等运行值不写进 Shinku，用占位符。
- 默认保留光猫 DHCPv4 和 LAN IPv6 地址能力；只关闭 IPv6 DNS 下发。
- 说“关闭 IPv6 下发”时要区分“只关 IPv6 DNS”和“连 IPv6 地址/路由一起关闭”，模糊时先问用户。
- 下级设备仍拿到 IPv6 DNS 时，必须定位并处理小米/后级路由器的 RA / DHCPv6，不能向用户报告光猫修改已完成全部目标。
- 不用于 OpenClash 规则分流、DNS 劫持或端口代理；不要在用户未要求时关闭 WAN / IPv6 连通性或过滤 AAAA。
- 不把具体运行值、凭证或设备私密信息写入仓库。
