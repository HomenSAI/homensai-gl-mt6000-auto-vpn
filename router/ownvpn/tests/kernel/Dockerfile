# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# Own VPN module, stage 1 real-kernel lab: python 3.9 + lua5.1 + cjson (the base image) + the router's kernel tools.
# Debian 11 gives nftables 0.9.8 / iproute2 5.10 / wireguard-tools 1.0.2021 (OpenWrt 21.02: nft 0.9.6, ip 5.10, wg 1.0.2021).
# Ф2 adds dnsmasq (the module's own DNS instance, K12), conntrack (targeted deletion) and curl (NordVPN address proof, K13).
# Ф3 adds lua-socket (the Lua twin of the lane resolver; GL firmware has nixio, the resolver takes either one).
# The kernel is the WSL2 kernel of Docker Desktop (WireGuard built in). Runs only inside the container: netns + NET_ADMIN.
#   docker build -t homensai-ownvpn-lab:local router/ownvpn/tests/kernel
FROM homensai-vpn-python39:local
RUN set -e; \
    printf 'deb http://deb.debian.org/debian bullseye main\n' >/etc/apt/sources.list; rm -f /etc/apt/sources.list.d/*; \
    apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends iproute2 wireguard-tools nftables iputils-ping procps \
      dnsmasq-base conntrack curl lua-socket; \
    rm -rf /var/lib/apt/lists/*
# Stage G part 3: openvpn 2.5.1 for the pair WG + OpenVPN switch (pair_wg_ovpn.py; the Lua executor uses lua-socket).
# A separate layer: the image of Ф1-Ф3 stays the cached base.
RUN set -e; apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends openvpn openssl; \
    rm -rf /var/lib/apt/lists/*
# a72c: iptables-legacy (1.8.7, like the stock GL firmware) for the profile «GL 21.02» of the suite: the nat part (masquerade,
# DNS redirect) of the module runs through it when nft has no nat. The alternatives point to the legacy tools.
RUN set -e; apt-get update;     DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends iptables;     update-alternatives --set iptables /usr/sbin/iptables-legacy; update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy;     rm -rf /var/lib/apt/lists/*
