set -e
cd /fx
# a fw3-like FORWARD chain (GL 4.11.0): ends in `reject`, with the block rules in front of it
iptables -N reject; iptables -A reject -p tcp -j REJECT --reject-with tcp-reset; iptables -A reject -j REJECT --reject-with icmp-port-unreachable
iptables -N parental_control; iptables -N forwarding_rule; iptables -N zone_lan_forward
iptables -A FORWARD -j parental_control
iptables -A FORWARD -s 192.0.2.99 -j DROP
iptables -A FORWARD -j forwarding_rule
iptables -A FORWARD -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
iptables -A FORWARD -i br-lan -j zone_lan_forward
iptables -A FORWARD -j reject
iptables -t raw -N pre_dns_deal_conn_zone; iptables -t raw -A PREROUTING -p udp --dport 53 -j pre_dns_deal_conn_zone
iptables -t raw -A pre_dns_deal_conn_zone ! -i lo -p udp -m addrtype --dst-type LOCAL -j CT --zone 8192
iptables-save > before.txt
iptables-restore -w 5 --noflush < _ipt.restore
sh -c "$(cat _hooks.sh)"
iptables-save | grep -v '^#' > full_hooked.txt
sh -c "$(cat _hooks.sh)"
iptables-save | grep -v '^#' > /tmp/again.txt
cmp full_hooked.txt /tmp/again.txt && echo HOOKS-IDEMPOTENT
sh -c "$(cat _remove.sh)"; echo remove-rc=$?
iptables-save > after.txt
diff <(grep -v '^#' before.txt | sed 's/\[[0-9]*:[0-9]*\]//') <(grep -v '^#' after.txt | sed 's/\[[0-9]*:[0-9]*\]//') && echo REMOVE-CLEAN
