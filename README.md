# HomenS.AI Auto VPN

[Русский](README.ru.md) · [English](README.md)

**The current published version is 2.1.0-alpha13-145 «Own VPN»: an alpha, not a stable release.** Tag `v2.1.0-alpha13-145`, package `homensai-auto-vpn_2.1.0-alpha13-145_all.ipk`; the newest version is always on the [releases page](https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/releases/latest). The last stable version is 2.0.0-beta5. The first public build of this line was -111: [what it contains, what was verified and what was not](releases/v2.1.0-alpha13.md); the changes of every later build are in its release notes.

Author and copyright holder: **Serhii Khomenko / HomenS.AI** — [homensai.com](https://homensai.com).

## What it is

A program for GL.iNet routers. The main mode of this version is **«Own VPN»**: the HomenS.AI module runs the VPN of the router itself instead of GL's built-in VPN client. It takes the WireGuard and OpenVPN connections of your provider that are already set up in GL (it copies them and leaves the GL settings alone), keeps a pair «working tunnel + spare» and, when a server fails, finds a live one by itself — in a strict order and without any traffic leaking past the VPN. You turn the mode on in the page only after reading and confirming the warning; the button «Give control back to GL» returns everything as it was at any time.

**Auto** (switching between GL's own two VPN clients) is not used in this version: its switch stays off and the program never starts it by itself.

## What works

- **The pair and the golden rule.** A server is changed only when it is dead (three checks in a row without an answer, or 15 seconds without incoming data). The order: every live server of the same protocol once → every live server of the other protocol → the reserve provider (if chosen) → if nobody answers, the network waits without internet and both protocols are tested all the time.
- **The bridge** (on by default): while the servers of a failed protocol are walked, the network goes through a live tunnel of the other protocol — a pause of seconds. Bridge off is the «maximum protection mode»: the network waits for the end of the walk; the page shows the expected time without internet right at the switch. **Outage guard:** with the bridge on, the network does not stay without internet longer than 180 seconds when some server answered recently.
- **Careful OpenVPN.** At least 120 seconds between two logins of one account and at most 6 logins in 10 minutes; a host that failed not on the password rests 180 seconds; after a refused login a pause of 5 minutes (growing to 30). By default **one OpenVPN session per account** for the whole router; the number is configurable (1–20).
- **OpenVPN check without a login.** One signed packet, without a login and without an account session, tells whether a host is alive; dead hosts are skipped and no longer spend logins.
- **Reserve provider** (for example NordVPN → Proton): takes the network only when every live server of both protocols of the main provider was tried; back to the main provider by itself after 120 seconds of stable answers.
- **Lanes.** Chosen sites go through their own tunnels apart from the pair; the guest network and the other networks go through your VPN by default.
- **A new provider from a file** (.ovpn or .conf) right in the page, with a provider profile (login pace, session limit, the mark «measured / official / not measured»).
- **GL admin pages.** A note «VPN runs through HomenS.AI Own VPN» and GL's own VPN buttons caught (can be switched off).
- **USB stick** (optional): journals, a mirror of settings and state, a recovery kit, the «Stick» page, trust only after a check and your consent, a PIN that can be reset only through Telegram.
- **A state journal to the millisecond**, a router flash wear indicator, a science «shadow» that compares failure detection methods, a news line and update check, Telegram.
- **Power cuts.** After a reboot the block comes up before the network, the mode goes on and remembers which servers failed.

In detail, with diagrams, in the built-in Help: [«How Own VPN works»](docs/BUILTIN-HELP.en.md#own-guide).

## Safety

- **Never directly.** The traffic of your network never goes to the internet past the VPN — not during a switch, not after a power cut, not when no server answers: the block (kill switch) holds the network until some server answers.
- **A server cannot open a way around:** the settings an OpenVPN server pushes at login cannot route anything past the VPN.
- **Secrets stay on the router:** keys, passwords and tokens are kept in protected files; they never reach the page, the log, Telegram or the stick in plain text.
- **Telegram, news and the update check go only through the VPN.** Without a live VPN nothing is sent. The update check installs nothing by itself: only an «Update» window and your confirmation.
- **Nothing on your behalf:** the terms are accepted by the person; modes and Auto never switch on by themselves.
- **Check the package:** compare the SHA-256, the `.sig` signature and the release key fingerprints (section 0 of the installation guide). An unsigned or foreign package needs your explicit consent.

**Release key fingerprints:** main key `701cdf098a0f849f` → `af551e8dadc9a871670704f85db928788d173773a5770de225098de33d094add`; reserve key `a1c06016584475fa` → `cb110c9917360178de0b0d98d9763c904c80f4417234674214700ff6b58fd0e7`.

## Requirements

- A **GL.iNet GL-MT3000 with GL.iNet firmware 4.11.0** — the only verified combination.
- A VPN provider with WireGuard and/or OpenVPN whose connections are already set up in the GL panel (for OpenVPN: the service user name and password for manual setup, not the e-mail and password of the account).
- Packages on the router (Python 3.9+, Lua 5.1 with modules, curl, ip-full, the LuCI base) — GL firmware 4.11.0 has almost all of them; the pre-install check shows what is missing. At least 20 MiB of free flash.
- A computer with an SSH client (or the LuCI upload), the router admin password, about 30 minutes.

## Install and upgrade

Download the `.ipk` and its checksum from one release, check the checksum and the signature and follow the [installation guide](docs/INSTALL.en.md): requirements, install over SSH or LuCI, first run, **upgrade**, rollback, removal. The `.ipk` is an application package, not router firmware. At the end of the guide there is a ready prompt for an AI agent with a terminal (Codex, Claude Code): it asks first, shows every command, makes a backup and never accepts the terms or turns a mode on for you. Russian: [INSTALL.ru.md](docs/INSTALL.ru.md).

**No VPN provider yet? I recommend NordVPN.** Sign up through the link — your NordVPN account has everything this program needs: OpenVPN files (.ovpn) and a separate user name and password for manual setup (service credentials). On GL.iNet routers NordVPN can also be set up right in the GL.iNet panel. [Sign up for NordVPN ↗](https://refer-nordvpn.com/liqTkpmetbE)

Referral link: if you subscribe through it, the author of the program may receive a reward from NordVPN. The program works with any WireGuard or OpenVPN provider.

## What problems it solves

What is done, what it removes and what it gives you, not how it is built. Honestly: «GL does not have this» means that we did not find it in GL’s own VPN client on firmware 4.11.0; it may be solved piecemeal elsewhere. Where it was not measured, we say so.

1. **«Connected», but no internet.** GL shows a tunnel as connected when it is only switched on; a dead server is not noticed. The module checks real traffic (handshake, a probe through the tunnel, a check of the internet from the router) and changes the server itself. You do not sit without internet waiting for someone to notice.
2. **No walk through servers.** In GL’s own VPN client we found no automatic walk through the servers of a provider. The module walks all live servers of one protocol one by one (the golden rule), then the other protocol. A single dead server is no longer a reason to go to the router page.
3. **WireGuard and OpenVPN are not switched between each other.** When the whole protocol is blocked or down, the module moves to the other one (WireGuard ↔ OpenVPN) by the same rule. The network works where one protocol alone would not.
4. **Internet disappears during a switch.** The bridge (on by default): while the servers of one protocol are walked, the network goes through a live tunnel of the other protocol; the pause is seconds. The outage guard limits the wait without internet to 180 s when some server answered recently. Bridge off is the strict mode: the page shows the expected wait beforehand.
5. **Traffic leaks past the VPN.** Never directly: during a switch, at boot, after a power cut and when no server answers, the block (kill switch) holds the network. Requests of the module itself (provider lists, DNS, Telegram, news) also go only through a VPN tunnel.
6. **The provider retires servers and changes addresses.** See the topic «Why a VPN provider’s servers disappear». The module notices a retired server (code 681), takes the address and the key from the provider, replaces the server by itself. A provider auto-pool keeps a reserve of live NordVPN servers for the cities and protocols in use (by default up to 10 per city and protocol; settings autopool, autopool_max, autopool_every), refreshes it on schedule and at once when a server dies, only through the tunnel (codes 684 refreshed, 685 failed, 686 off; address change 692, key change 690). In this build; checked on a router in the night acceptance.
7. **A city pool together with another server’s key breaks the tunnel.** Each WireGuard server has its own key, a city pool answers with different servers. The module never writes a pool with a fixed key: it takes the key of the very server the pool returned (codes 678–680, 683).
8. **Providers limit OpenVPN logins.** A measured login pace (not guessed), a liveness check of a host without a login, one session per account by default (1–20 in the settings). Dead hosts do not spend logins. The numbers hold for the measured combination only (see «Known limitations»).
9. **A whole provider is unreachable.** The reserve provider (for example NordVPN → Proton) takes the network when every live server of both protocols of the main provider was tried, and the network returns by itself after stable answers. Proton was not measured, so its limits are not guaranteed.
10. **One tunnel for everything.** Lanes: chosen devices and sites go through their own countries and servers, each lane with its own reserve; the page counts account sessions «needed N / allowed M».
11. **A power cut or reboot.** After the start the block comes up before the network, the mode goes on, the module remembers which servers failed. Power-cut acceptance with every physical scenario is a separate item (not done).
12. **Errors that cannot be understood.** Every message has a code VPN-OWN-NNN, a numeric code and a plain explanation; an error database with search that works without internet; Help with diagrams; indicators of every mode on the main page.
13. **Telegram.** Notices with a code and its decoding. A mode «Only when the internet is lost»: a message about the loss (code 669), about the return (670), a daily summary (671), a fold at the hourly limit (672). In this build; checked on a router in the night acceptance.
14. **What happened last night.** Optional logs on a USB stick (many days, with a recovery kit). A record of every internet loss on the stick with its cause (codes 669–676: loss and return, a daily summary, kernel and system-log lines, the previous boot, a short drop; DNS through the tunnel 687/688; hardware acceleration state 689). Nothing is recorded while GL holds the control (-112). In this build; checked on a router in the night acceptance.
15. **Flash memory of the router wears out.** The state journal is written in measured portions with an hourly budget; a flash wear indicator warns at 70 % and 90 % (codes 536, 537).
16. **GL silently overrides the module.** On the GL admin pages a note «VPN runs through HomenS.AI Own VPN» is shown and GL’s own VPN buttons are caught (can be switched off); the module’s own state is not changed behind your back.
17. **Servers must be entered by hand.** Import of servers from GL and of .ovpn / .conf files of any provider, with a provider limit profile marked «measured / official / not measured».
18. **The guest network.** The guest and the other networks of the router go through the VPN by default; any network can be left «direct» only by your own choice.
19. **Hardware acceleration can skip the VPN.** If flow offloading (HNAT, Shortcut-FE) is on, the gate of the mode does not let it start (code 049), because such traffic can bypass the rules.
20. **Unknown hardware and firmware.** The mode works only on verified models and firmware and checks them at every enable and start (codes 044, 466); if in doubt, control goes back to GL.
21. **Unsafe install and upgrade.** Releases are signed (checksum, signature, key fingerprints in the README); an install guide with rollback; a safe return to GL before a firmware upgrade.
22. **Is our decision better than the alternatives.** A science «shadow» compares the module’s failure detection with alternative methods and records measurements; it changes nothing in the network.

Not verified or not done: IPv6 through the tunnel, the GL-MT6000 in continuous mode, an external LAN client, a 24-hour run of exactly this package, every physical power-cut scenario, Proton and Mullvad limits. Details: [known limitations](#known-limitations).

## Why a provider’s servers disappear

Big providers regularly upgrade and retire servers. NordVPN says it upgrades servers network-wide, every upgraded server gets a new IP address and manually saved configuration files stop working; it moves to fewer, more powerful servers on its own hardware that run from memory only. Proton also retires servers and names replacements. In WireGuard every server has its own key (our live check of 01.12.2026: 282 different keys for 282 servers of one country), and a city address such as a pool returns a different server each time. A tunnel saved with the key of a server that was later retired gets no handshake while GL still shows «Connected», and the kill switch correctly blocks the direct way: «VPN is on, no internet». This is why the module keeps its own up-to-date server data: it knows servers by name, takes the address and the key from the provider, notices a retired server (VPN-OWN-681) and replaces it, always through a VPN tunnel. Sources: [NordVPN: server upgrade](https://nordvpn.com/blog/nordvpn-server-upgrade/) · [TechRadar: network-wide overhaul](https://techradar.com/vpn/vpn-services/nordvpn-starts-a-network-wide-server-overhaul-most-users-wont-notice-a-thing) · [TechRadar: fewer but more powerful servers](https://www.techradar.com/vpn/vpn-services/vpn-server-count-doesnt-matter-nordvpn-throws-a-challenge-to-the-vpn-industry) · [NordVPN: colocated servers](https://nordvpn.com/blog/nordvpn-colocated-servers/) · [NordVPN: RAM-only servers](https://nordvpn.com/ja/blog/ram-based-servers/) · [Proton: removed servers](https://protonvpn.com/support/protonvpn-server-removed).

## Known limitations

- **Verified on one unit** of the GL-MT3000 with GL.iNet firmware 4.11.0, IPv4 only. The package architecture `all` does not qualify other hardware or firmware.
- **GL-MT6000 (Flint 2)** is not accepted for continuous operation of Auto: the program installs and observes there. «Own VPN» admits the GL-MT6000 with firmware 4.11.0 and the pinned `/etc/init.d/vpn-client` (the values read on the owner's MT6000 on 27.11; the board, the firmware and the fingerprint are checked again at every enable and start, every other check stays). Continuous-mode acceptance on the MT6000 is separate and not done.
- **Plain OpenWrt** (no GL.iNet firmware): this configuration was tested only in emulation (OpenWrt 21.02–24.10 virtual machines) and has NOT been tested on a real empty router. Installing it is at your own risk: the installer warns about this before any change, and an AI agent must repeat it to you and wait for your plain yes.
- **IPv6 through the tunnel** comes later. Not verified: an external client in the LAN, a 24-hour run of exactly this package, every physical power-cut scenario.
- **Provider limits.** NordVPN rate-limits OpenVPN logins (officially three sessions in 10 minutes and 10 devices per account). Our measurements of 30.11.2026 on one account (OpenVPN UDP, GL-MT3000, GL 4.11.0): one login every 60, 100 and 180 seconds — no refusal (6 of 6, 6 of 6, 20 of 20); one every 30 seconds — the sixth login was refused. The numbers hold only for that combination. A refusal because of the limit is the provider's limit, not a program fault. One account used on several routers or clients shares these limits.
- **Proton and other providers were not measured.** The reserve provider and the .ovpn import follow the general rules, but the limits of Proton (the Free plan allows one connection, and the kept-up reserve takes it), Mullvad (its OpenVPN is switched off since 15.01.2026) and others must be measured separately; until then their behaviour is not guaranteed.

## What was done in November 2026

The month went from an «add-on over GL» to an own VPN module. The numbers are internal builds 2.1.0-alpha12-NN (never published; everything is in alpha13-111). Marks: **[router]** — verified on the test GL-MT3000; **[PC]** — verified only by tests on a computer (models, shared cases, emulation).

- **Start of the month (alpha11, alpha12 up to -70).** Full-page Help with search; a Lua core with Python as the fallback; one-command signed install; «restore as it was»; night series with power cuts through a smart plug [router]; the server change inside a channel, OpenVPN included, without extra sessions (-65…-70) [router].
- **Own VPN module (-71…-81).** The module raises the WireGuard and OpenVPN tunnels itself, the block (kill switch) before the network starts, the mode is enabled only with your confirmation, the return to GL; the «Servers and lines» pages with file upload [router].
- **New interface and safety rules (-82…-86).** The approved «One screen» page; «Hold the country» for the pair and every lane; transition statistics (how long a switch really took); every network of the router protected, DNS past the tunnel denied, outgoing IPv6 closed; GL's own VPN fully off while the module runs; lanes taken from GL [router].
- **The golden rule without exceptions (-87…-95).** Lanes walk servers by the same rule; waiting for the OpenVPN login pace is a wait, not a failure; a saved «bridge off» really acts (since -94) [router].
- **Return to GL and power cuts (-96…-106).** Security checks (DNS spoofing in a lane, settings pushed by the OpenVPN server); the enable walks every WireGuard server, then OpenVPN; the return to GL right after a power cut; working on a flash that turned read-only; a correct boot on GL firmware 4.11 [router].
- **Stick, guest networks, firmware (-107…-109).** Journals on a USB stick and a recovery kit; the guest and other networks go through the VPN; a safe router firmware upgrade; a stick watchdog [router].
- **Outages and observation (-110).** OpenVPN host pause 180 s instead of 30 minutes and the 180 s outage guard [router]; continuous testing of both protocols when every server is silent (in the computer model WireGuard recovered in 4 s by the median, at most 11 s) [PC]; the millisecond state journal and the flash wear indicator (stand 30.11: the most worn block about 1 %) [router]; the news line and update check; quality thresholds and a Telegram message limit.
- **Providers and the probe (-111).** NordVPN → Proton and back; .ovpn import of a new provider with a profile; the note and the caught buttons in the GL admin; stick trust, a PIN through Telegram and the «Stick» page; the science shadow; the time-without-internet estimate at the bridge; deleting an account and a new lane from the page; the OpenVPN check without a login; one OpenVPN session per account [PC]. The exFAT check fix on GL firmware [router]. The router acceptance of -111 is under way; what passed it is marked in the [release notes](releases/v2.1.0-alpha13.md).
- **Measurements, not guesses.** NordVPN login pace experiments on 30.11–01.12 (numbers under «Known limitations»); a test lane through Proton WireGuard on -109: with Proton blocked, the lane moved to NordVPN OpenVPN in 13.6 s without a single packet past the VPN and came back after 304 s [router].
- **Not done in November:** IPv6 through the tunnel, the MT6000 in continuous mode, plain OpenWrt on a real router, a 24-hour run of the public package, Proton and Mullvad measurements.

## More

[Built-in Help](docs/BUILTIN-HELP.en.md) · [How «Own VPN» works](docs/BUILTIN-HELP.en.md#own-guide) · [Error codes and remedies](docs/ERROR_CODES.md) · [Installation guide](docs/INSTALL.en.md) · [Release notes](releases/v2.1.0-alpha13.md) · [HomenS.AI error database](https://homensai.github.io/ERROR-DATABASE/)

Every message has a code (`VPN-OWN-NNN`, numeric `005-015-NNN`) explained in the built-in Help and in the shared [HomenS.AI error database](https://homensai.github.io/ERROR-DATABASE/); the package carries a pinned copy, so the router needs no network for it.

**License:** [HomenSAI Personal & Commercial Source License v1.0](LICENSE) — source-available, not open source. In short: free for private, non-commercial use of the unmodified software; business/organizational use requires a separate paid written license ([commercial licensing](COMMERCIAL-LICENSING.md), info@homensai.com). Modification or redistribution requires prior written consent. The license text governs. [Licensing guide](LICENSING.md) · [Terms](DISCLAIMER.md).
