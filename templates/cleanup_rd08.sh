#!/bin/sh
# Run as root on the RD08 router after finishing SSH work.
# Restores the stock dropbear startup check and removes temporary access.
set -u

# Restore original channel assignment; preserve leading whitespace.
sed -i 's#^\([[:space:]]*\)channel=.*#\1channel=`/sbin/uci get /usr/share/xiaoqiang/xiaoqiang_version.version.CHANNEL`#' /etc/init.d/dropbear

rm -f /etc/dropbear/authorized_keys /root/.ssh/authorized_keys

nvram set ssh_en=0
nvram set telnet_en=0
nvram commit

/etc/init.d/dropbear disable >/dev/null 2>&1 || true
/etc/init.d/dropbear stop >/dev/null 2>&1 || true

rm -f /tmp/rd08_ssh_stage.log /tmp/rd08_ssh_stage.done
rm -f /tmp/rd08_ssh_stage.done?

sync
echo "dropbear stopped; ssh_en=$(nvram get ssh_en) telnet_en=$(nvram get telnet_en)"
