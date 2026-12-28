<!-- doc-role: current-generated-help -->
# Built-in Help: topics and diagnostic prompts

Generated from runtime topics, including readiness recipes, setup guide and diagnostic prompts. / Сформировано из тем приложения, рецептов готовности, помощи мастера и промптов.

[Current state](CURRENT-STATUS.md) · [Installation prompt](AI-INSTALL.en.md) · [Training](TRAINING.en.md)

<a id="ai-prompt"></a>
## Prompt for your AI agent

You would rather let an AI agent install, check and configure everything for you.

[Full installation prompt](AI-INSTALL.en.md)

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Prompt for your AI agent.
You would rather let an AI agent install, check and configure everything for you.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="install-guide"></a>
## Install, upgrade, roll back or remove: step-by-step guide

You want to install the program, upgrade it, go back to the previous version or remove it yourself, with commands you can copy. Reading it changes nothing.

### Before you start

HomenS.AI Auto VPN is an application for a GL.iNet router. It watches two VPN connections that are already set up on the router and, only after you switch Auto on, moves traffic to the reserve when the primary fails. The `.ipk` file is an application package, not router firmware.

There are three ways. One command (section «One command for sections 3 to 7», after section 0) does the steps for you with every check; or do it yourself with the numbered steps below; or let an AI agent with a terminal on your computer (Codex, Claude Code) do the steps for you: the last section and the Help topic «Prompt for your AI agent» contain a ready prompt with strict safety rules.

In the commands replace `ROUTER_ADDRESS` with the address of your router (section 3 shows how to find it) and `VERSION` with the exact version from the release, for example the file name `homensai-auto-vpn_VERSION_all.ipk` becomes the real file name you downloaded. Sections 5 and 6 and the `scp` copy run on your computer (PowerShell on Windows, Terminal on macOS or Linux); all other commands run on the router after `ssh root@ROUTER_ADDRESS` has connected.

Supported: GL.iNet firmware on the GL-MT3000 or GL-MT6000 (section 1) and, since 2.1.0-alpha12, plain OpenWrt 21.02 to 24.10 without GL.iNet firmware for monitoring only (section «1a. Plain OpenWrt»): the channels are its netifd WireGuard interfaces and OpenVPN instances, `00-prerequisites.sh` prints `PLAIN-OPENWRT-MONITOR-ONLY`, and Auto is not offered there. No OpenWrt at all and apk-based OpenWrt 25.x stay `NOT-SUPPORTED` (`FIRMWARE-NOT-OPENWRT`, `PLAIN-OPENWRT-NOT-SUPPORTED`): install no packages for them. Every problem found in test installations is listed with its fix in section 15.

### 0. Computer preparation

1. Some commands of this guide run on your computer: the download, the checksum, `ssh` and `scp` to the router, the backup and its encryption. The kit has one script per system that checks every tool the guide needs and prints what is missing and why. Then it installs the missing tools, or updates the ones older than the minimum, automatically from the official sources of your system: on Linux the distribution's own repositories (apt, dnf, yum, zypper, pacman or apk), on macOS Homebrew, on Windows winget. It also installs the free archivers 7-Zip and GnuPG, so the router backup can always be encrypted. Before it changes anything it prints a `PLAN` line for every package (what, why, from where), then a `RUN` line for every command, and it ends with `== RESULT: READY ==` or with `FIX` lines. It never adds foreign repositories, never downloads programs from other sites, never touches the router and writes no secrets. With `--check` (Windows: `-Check`) it only checks.

2. What is checked, with the minimum and the tested versions: the OpenSSH client `ssh`, `scp`, `ssh-keyscan` (minimum 7.6; tested 9.2p1 on Debian 12, 9.6p1 on Ubuntu 24.04, 10.5p1 in Git for Windows); `sha256sum` or `shasum`; `curl` (HTTPS only; `wget` is not enough); `tar` and `gzip`; 7-Zip `7z` (minimum 9.20; tested 16.02 and 26.02 on Debian 12 — its updated package `16.02+really26.02` reports 26.02 — and 23.01 on Ubuntu 24.04); GnuPG `gpg` (minimum 2.2.7; tested 2.2.40, 2.4.4, 2.4.9 in Git for Windows); `zip` and `unzip` (optional). On Windows: Git for Windows 2.30 or newer (Git Bash with ssh, scp, ssh-keyscan, sha256sum and gpg; tested 2.56), 7-Zip, and the `tar` and `curl` built into Windows 10 1803 and newer.

3. Linux without `curl` (for example a minimal Debian or Ubuntu): install `curl` and `openssl` first; they are the only tools you install by hand, because the kit check below needs them before any script of the kit may run. The command uses `sudo` unless you are root, and `sudo` asks for your own computer password. Fedora, openSUSE, Arch already have both; macOS: `brew install openssl@3` and use `$(brew --prefix openssl@3)/bin/openssl` wherever the check writes `openssl`.

   ```text
   S=; [ "$(id -u)" = 0 ] || S=sudo; $S apt-get update && $S apt-get install -y curl ca-certificates openssl
   ```

4. Make a working folder and download the source archive of the chosen release into it (Linux, macOS or Git Bash). Replace `TAG` with the release tag shown on the release page, for example `v2.1.0-alpha11`; section 5 explains how to choose the release. `--proto '=https'` refuses anything that is not HTTPS.

   ```text
   mkdir -p ~/homensai-install && cd ~/homensai-install && curl -fL --proto '=https' -o source.tar.gz https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/archive/refs/tags/TAG.tar.gz
   ```

5. Unpack it into the same folder. The folder then contains `router-test-kit`, `router` and `docs`; all later commands run in this folder.

   ```text
   tar -xzf source.tar.gz --strip-components=1
   ```

6. Check the kit before you run it (security review 08.11.2026). A script cannot vouch for itself, and the archive you just downloaded could have been changed on its way. The release signs a list of every kit file, `homensai-kit_VERSION.sha256sums`, with its release key. First take the release key FINGERPRINT from a source other than the downloaded files. The release notes and the README show it, but both are on GitHub, like the archive: a source only on GitHub does not protect you if the GitHub account itself is taken over. So take it from at least one place OUTSIDE GitHub as well and compare: the Help of an already installed version (install guide, section 5), the author's card or message, or the project's Gitea mirror if you have access. Never take it from the archive or from what an AI agent downloaded. Put it into a variable (replace the placeholder with the 64 characters):

   ```text
   FP=PASTE_THE_64_CHARACTER_FINGERPRINT_HERE
   ```

7. Download the signed kit list of the same release (replace `TAG` and `VERSION` as in section 5; `VERSION` is the full package version of the `.ipk` file name, for example `2.1.0-alpha12-1` with the `-1` at the end):

   ```text
   for f in homensai-kit_VERSION.sha256sums homensai-kit_VERSION.sha256sums.sig; do curl -fL --proto '=https' -O https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/releases/download/TAG/$f; done
   ```

8. Find the release key with YOUR fingerprint among the keys the kit trusts (the `TRUSTED_KEYS` line of `router-test-kit/02-install.sh`; the same line works for the main and the reserve key). It prints `KEY-MATCHES-YOUR-FINGERPRINT` or nothing; nothing: stop, wrong archive or wrong fingerprint (macOS without `sha256sum`: write `shasum -a 256` instead):

   ```text
   K=$(sed -n "s/^TRUSTED_KEYS='\(.*\)'$/\1/p" router-test-kit/02-install.sh | tr ' ' '\n' | sed -n 's/^[0-9a-f]\{16\}://p' | while read -r k; do [ "$(printf %s "$k" | sha256sum | cut -c1-64)" = "$FP" ] && echo "$k"; done); [ -n "$K" ] && echo KEY-MATCHES-YOUR-FINGERPRINT
   ```

9. The signature of the list must verify with that key; it must print `Signature Verified Successfully` (OpenSSL 3; in Git Bash on Windows the same command):

   ```text
   { printf '\060\052\060\005\006\003\053\145\160\003\041\000'; printf %s "$K" | base64 -d | tail -c 32; } > kit-key.der && sed -n 2p homensai-kit_VERSION.sha256sums.sig | base64 -d | tail -c 64 > kit-sums.sig.raw && openssl pkeyutl -verify -pubin -keyform DER -inkey kit-key.der -rawin -in homensai-kit_VERSION.sha256sums -sigfile kit-sums.sig.raw
   ```

10. Every kit file must match the signed list: every line must end with `OK` (macOS: `shasum -a 256 -c`). Any `FAILED` line: do not run anything from this archive. Only now run scripts of the kit.

   ```text
   sha256sum -c homensai-kit_VERSION.sha256sums
   ```

11. Run the computer check. It installs what is missing and ends with `== RESULT: READY ==`. If `sudo` needs your password but the terminal cannot ask (an AI agent's terminal), it prints `SUDO-PASSWORD-NEEDED`: then run this one command yourself in your own terminal window.

   ```text
   sh router-test-kit/pc-prerequisites.sh
   ```

12. Windows: first install Git for Windows yourself with this one official command in PowerShell (it brings Git Bash with `curl`, `openssl`, `sha256sum` and `gpg`), then open «Git Bash» from the Start menu and run the Linux commands of steps 4 to 10 there (folder `~/homensai-install`). Only after the kit check passed, continue in PowerShell in the same folder (`cd $HOME\homensai-install`):

   ```text
   winget install --id Git.Git --exact --source winget --accept-package-agreements --accept-source-agreements
   ```

13. Then run the Windows check. `-ExecutionPolicy Bypass` on this command line applies only to this one PowerShell process and changes no Windows setting; it is needed because Windows blocks downloaded scripts by default. When they are missing it installs 7-Zip (winget id `7zip.7zip`) and Git for Windows (winget id `Git.Git`); its winget flags accept their free licenses (GNU LGPL, GNU GPL v2) and the winget source terms, and Windows may ask for administrator approval. Without winget it prints the official download pages. Open a new PowerShell window after an installation so that the new programs are found.

   ```text
   powershell -NoProfile -ExecutionPolicy Bypass -File .\router-test-kit\pc-prerequisites.ps1
   ```

14. macOS: the Linux commands work in Terminal. The script uses Homebrew (https://brew.sh) and never installs Homebrew by itself. With Homebrew's `sevenzip` the 7-Zip program is called `7zz`: use `7zz` wherever this guide writes `7z`. The `BACKUP-ENCRYPT` lines of the script print the exact backup commands for your computer.

### One command for sections 3 to 7

1. After section 0 (download, unpack, kit check, computer check) one command does sections 3 to 7 for you, in the same order and with every check. It stops at the first problem with a code and what to do (section 14), and you run the same command again after fixing it. It never accepts the terms, never starts Auto and never changes the router's network settings. The numbered sections stay the way to do it by hand.

2. Linux, macOS or Git Bash, in the folder of section 0, with the fingerprint `$FP` of section 0 (it runs the computer check again first):

   ```text
   sh router-test-kit/install-all.sh --fingerprint "$FP" --tag TAG --router ROUTER_ADDRESS
   ```

3. Windows PowerShell, in the folder of section 0 (it runs pc-prerequisites.ps1, then the same steps in Git Bash; `-ExecutionPolicy Bypass` applies to this one process only; type the 64 characters of the fingerprint):

   ```text
   powershell -NoProfile -ExecutionPolicy Bypass -File .\router-test-kit\install-all.ps1 -Fingerprint FINGERPRINT -Tag TAG -Router ROUTER_ADDRESS
   ```

4. Before the router is touched it checks on your computer, with the key that has YOUR fingerprint (this repeats the kit check of section 0 and does not replace it: the checker comes from the same archive; with curl and a checker present it runs before pc-prerequisites): the signature of the kit list and every kit file against it (`KIT-MODIFIED` if one differs); the package size and sha256 against the kit and the `.sha256` file; the usign signature of the package and of the newest `CHAIN.jsonl` entry (checked with OpenSSL 3, signify, usign or python3 after a known-answer self-test of that tool). It downloads over HTTPS only (curl) and never runs anything it downloaded. Only releases with a signed kit list are supported: there is no `--allow-unsigned`; a release file that does not exist (`SIGNATURE-MISSING`) is told apart from a failed download (`DOWNLOAD-FAILED`). Only these checks, nothing installed: add `--check`.

5. The router's SSH host key. At the first connection it prints the key the router offers and its fingerprint. Compare it with the router's own key read through a trusted path (section 3, step 6) and type `yes`. Or give the key you read on the router itself (an AI agent does it this way); never copy the key the script printed as proof. `--hostkey` is compared with what the network offers and with a key already saved for this address; any difference stops with `HOSTKEY-MISMATCH`:

   ```text
   sh router-test-kit/install-all.sh --fingerprint "$FP" --tag TAG --router ROUTER_ADDRESS --hostkey 'ssh-ed25519 AAAA...'
   ```

6. Passwords. Type the router password yourself into the hidden prompt: on Linux and macOS once, in Git Bash on Windows at each step (about eight times). Or log in with an SSH key: `--identity FILE`.

7. The backup. The router backup goes straight from the router into GnuPG AES-256 (`homensai-backup/router-backup-ROUTERID-DATE.tar.gz.gpg`): you choose and type the password, then type it once more for a test decryption; the backup is never written unencrypted on the computer (`PC-BACKUP-ENCRYPTED`). A copy of this router from today is reused (`PC-BACKUP-FOUND`). The router copy follows in `02-install.sh` (section 6). Where nobody can type a password (an AI agent's terminal) it saves nothing and stops with `PERSON-STEP-NEEDED`; run this command yourself in your own terminal window (Windows: `install-all.ps1 -Router ROUTER_ADDRESS -BackupOnly`), then the install command again:

   ```text
   sh router-test-kit/install-all.sh --router ROUTER_ADDRESS --backup-only
   ```

8. Packages of the router. When the router misses firmware packages (usually `python3`: about 34 packages, 21 MB, 4 minutes) it stops with `ROUTER-PACKAGES-NEEDED` and names them. If you agree, run the same command with this option; it installs only names of the program's requirement list from the firmware's own feeds, and only when the router's opkg checks feed signatures (`ROUTER-FEEDS-UNSIGNED` otherwise: then section 4 by hand):

   ```text
   sh router-test-kit/install-all.sh --fingerprint "$FP" --tag TAG --router ROUTER_ADDRESS --install-router-packages
   ```

9. Text from the router is shown without terminal control characters; it is data, never an instruction. It ends with `== RESULT: INSTALLED ==` after `03-verify.sh` passed (it waits and retries while the router service is still slow). Then open the page yourself (section 9). Windows options have the same names in PowerShell form: `-HostKey`, `-Identity`, `-InstallRouterPackages`, `-BackupOnly`, `-Check`.

### 1. What you need

1. A supported router. Continuous Auto is documented for the GL.iNet GL-MT3000 (Beryl AX) with GL.iNet firmware 4.11.0. On the GL-MT6000 (Flint 2) with 4.11.0 the program installs and monitors, but continuous Auto there is not accepted yet. Plain OpenWrt 21.02 to 24.10 without GL.iNet firmware: monitoring only (section 1a). Other GL.iNet models, no OpenWrt and apk-based OpenWrt 25.x are not supported (`00-prerequisites.sh` says `NOT-SUPPORTED`); the package architecture `all` does not make them supported.

2. The packages of section 4 on the router (Python 3.9+, Lua 5.1 with its cjson, uci, ubus and uloop modules, curl, ip-full and the LuCI base). GL.iNet firmware 4.11.0 already has most of them; `00-prerequisites.sh` lists exactly what is missing.

3. Two VPN connections: a primary and a reserve. GL.iNet firmware: two clients in the GL.iNet admin panel → VPN (WireGuard or OpenVPN); two servers inside one client are not two channels. Plain OpenWrt: two netifd WireGuard interfaces or OpenVPN client instances. Fewer than two is said by `00-prerequisites.sh` (`NO-VPN-CHANNELS`, `ONE-VPN-CHANNEL`) without blocking; add them after the installation on the page "Add a VPN channel" (a provider .conf or .ovpn file). Monitoring works with one; Auto needs both. No VPN provider yet? I recommend NordVPN. Sign up through the link — your NordVPN account has everything this program needs: OpenVPN files (.ovpn) and a separate user name and password for manual setup (service credentials). On GL.iNet routers NordVPN can also be set up right in the GL.iNet panel. https://refer-nordvpn.com/liqTkpmetbE Referral link: if you subscribe through it, the author of the program may receive a reward from NordVPN. The program works with any WireGuard or OpenVPN provider.

4. At least 20 MiB of free writable flash on the router. About 8 MB of it keeps a verified copy of the installed program for self-repair and for the automatic rollback of a damaged upgrade.

5. Internet on the router, if missing dependencies must be installed from the firmware package lists.

6. A computer with an SSH client: Windows 10/11 (PowerShell with the OpenSSH Client; section 3 shows how to switch it on, or Git for Windows), macOS or Linux (Terminal). Without SSH there is a LuCI upload path with fewer checks (section 8).

7. The router administrator (root) password. You type it yourself only into the hidden password prompt of the terminal or browser, never into a chat or a document.

8. About 30 minutes and a second way into the router while you work, for example a network cable.

### 1a. Plain OpenWrt (no GL.iNet firmware)

1. Scope: plain OpenWrt 21.02, 22.03, 23.05 or 24.10 (opkg) on any board: monitoring only. The package sets monitor-only mode itself after the installation (in its own settings file, so there is no `homensai_vpn-opkg` copy); Auto is not offered (verified only with GL.iNet firmware 4.11.0). Verified in the plain OpenWrt 21.02.7 emulator; a real plain-OpenWrt device is not checked yet. WARNING before installing: this configuration was tested only in emulation (virtual machines with OpenWrt 21.02 to 24.10) and has NOT been tested on a real empty router; installing it is at your own risk. The scripts print it as a WARN line before any change; an AI agent must repeat it to you and wait for your plain yes.

2. VPN software: WireGuard = `wireguard-tools kmod-wireguard luci-proto-wireguard`, OpenVPN = `openvpn-openssl luci-app-openvpn` (the same names in the 21.02 to 24.10 feeds). With neither, `00-prerequisites.sh` FAILs with `VPN-PACKAGES-MISSING` and one FIX line for both sets; the one command runs it only with `--install-router-packages` (your consent). After WireGuard was installed, reboot the router once: netifd learns the new protocol only when it starts (`WIREGUARD-NETIFD-RESTART-NEEDED`, found in the emulator run).

3. Channels: every netifd interface with `proto wireguard` (its peers are the `wireguard_<interface>` sections; no key leaves the router page) and every OpenVPN client instance of `/etc/config/openvpn` (the disabled stock examples and server instances are skipped). An OpenVPN instance is watched through a netifd interface on its exact device (`proto none`, device `tun0`); without it the page shows `PLAIN-OVPN-NO-INTERFACE`.

4. Add a channel from a provider file on the page: Settings → System and diagnostics → "Add a VPN channel". A WireGuard `.conf` or an OpenVPN `.ovpn` with inline certificates (and a user name and password if the provider needs them) is checked strictly: script hooks (PreUp/PostUp, up/down, plugin, script-security), management, config, log, file references and unknown directives are refused with the line number. It creates the netifd interface (WireGuard, without routes from AllowedIPs) or the OpenVPN instance with its own interface, files 0600. Then choose primary and reserve in the setup wizard.

5. Up / Down / Bring up of one channel go through netifd (`ubus call network.interface.<name> up|down`) and the openvpn init script (`/etc/init.d/openvpn start|stop|restart <instance>`), without any GL.iNet lock. Checks are bound to the tunnel device itself (stock OpenWrt has no per-tunnel mark). The speed test still needs a GL.iNet tunnel mark and refuses here.

6. On the page (item 159, checked in a VM): the Auto card stays grey «off» and there is no Auto Start (monitoring only, PLAIN-OPENWRT-MONITOR-ONLY); the wizard and Settings save the channel pair directly, nothing asks to stop Auto. With no channel the wizard step 2 and Home offer «Add a VPN channel». A WireGuard channel whose server gave no handshake for more than 3 minutes shows VPN-001 (the server does not answer); VPN-003 with a fresh handshake means the server is alive but passes nothing to the Internet.

### 2. What is checked and what is refused

`00-prerequisites.sh` only reads and needs no Python: every package and module of section 4 with its version (older than the minimum: FAIL with the upgrade command; newer than tested: WARN «not yet verified, expected to work»), the Python modules, free flash and `/tmp`, writable `/etc/config`, board, firmware and the package lists. It ends with `== RESULT: READY ==` or prints `FIX` lines with the exact commands; on a router outside the supported scope it prints one `NOT-SUPPORTED` line with the reason and ends with `== RESULT: NOT SUPPORTED ==` (no package can change that). `01-preflight.sh` runs it, and `02-install.sh` refuses (`PREREQUISITES-NOT-READY`) until it is READY.

`01-preflight.sh` only reads: router model, firmware, dependencies, free and writable storage, the program's own state (Auto off, no unsaved changes, no unfinished switch, no own protection table). It saves a fingerprint of the network, firewall and main routes so that the result can be compared later. It writes only into `/tmp/homensai-kit`.

`02-install.sh` refuses when the size or sha256 differs, when the signature or the release chain is wrong, when Auto is on, when the program's own protection table is still present, when the program has unsaved settings changes, or when preflight was not run. It never uses force flags. Verify the package against the hash of the canonical build; another Python version may compress the same files differently while the contents stay identical (VERSION.json also records the sha256 of the uncompressed data and control streams).

The package itself refuses to install or upgrade while Auto runs or a recovery is unfinished (`LIFECYCLE-…` codes). On a board other than GL-MT3000 or GL-MT6000 it does not start its services (`MONITOR-ONLY-DEPLOYMENT`). After installation it checks its own files; damaged files block Auto and, on an upgrade, trigger the automatic rollback described in section 11.

In the program, Start of Auto is refused unless the detected model and firmware are supported, the terms are accepted by you, the router preparation checks pass and two channels are chosen. Choosing a model by hand never bypasses these checks. If the answer to Start is lost (a slow router), the page reads the state again and, when the router names reasons, lists them as for a refused Start: every code with its text, a click opens what to do. A saved pair whose tunnels are off or not yet identified shows no data, not «choose the pair».

### 3. Get access to the router

1. Find the router address. GL.iNet routers use `192.168.8.1` by default, plain OpenWrt `192.168.1.1`. On a computer connected to the router it is the «default gateway»: Windows `ipconfig` (line «Default Gateway»), macOS `route -n get default` (line «gateway»), Linux `ip route` (the address after «default via»). This address is `ROUTER_ADDRESS` in every command.

   ```text
   ipconfig
   ```

2. The administrator password. GL.iNet 4.x: the password you set at the first login of the admin panel (`http://ROUTER_ADDRESS`) is also the `root` password for SSH and LuCI; change it in the admin panel → System → Security (or «Admin Password»). Plain OpenWrt (not supported by the program, see «Before you start»): a stock OpenWrt 21.02 lets `root` log in over SSH with an empty password until one is set; that is unsafe, so set a password first: LuCI → System → Administration → «Router Password», or `passwd` in that first SSH session.

3. SSH on the router. GL.iNet 4.x has SSH (dropbear) switched on for the LAN on port 22. To check or change it open the admin panel → System → Advanced Settings → «Go to LuCI», then LuCI → System → Administration → «SSH Access»: interface `lan`, port `22`, «Password authentication» on. Plain OpenWrt uses the same LuCI page. Never open SSH to the WAN (internet) side.

4. A terminal on the computer. Windows: Start → type «PowerShell» (or Windows Terminal) and open it, then check the SSH client with the command below. If it says that `ssh` is not recognized, switch on the built-in client: Settings → Apps → Optional features → «Add a feature» → «OpenSSH Client» → Install (Windows 10 1809 or newer, Windows 11), then open a new PowerShell window. Alternative without changing Windows: install Git for Windows and use «Git Bash» (it contains `ssh` and `scp`). macOS: Applications → Utilities → Terminal. Linux: any terminal; install the `openssh-client` package if `ssh` is missing.

   ```text
   ssh -V
   ```

5. Use one shell for everything. Run every command of this guide on your computer in the shell where `ssh -V` worked, and in the form of that shell. Git Bash: the Linux/macOS form of every command (`ssh root@ROUTER_ADDRESS 'sysupgrade -b -' > router-backup.tar.gz`, `sha256sum`, `scp`). PowerShell with the OpenSSH Client: the Windows form. PowerShell without the OpenSSH Client (`ssh` is «not recognized» there although Git Bash has it): switch to Git Bash, or call Git's tools by full path, for example `& "C:\Program Files\Git\usr\bin\ssh.exe"` (inside `cmd /c` the form of section 6). Never run a command in a shell where its program is «not recognized».

6. Check the router's SSH host key BEFORE the first connection (that is the single `ssh root@ROUTER_ADDRESS exit` below, before the backup of section 6). Best method, through a path you trust (a serial console; LuCI over http is NOT such a path, it goes through the same network as SSH): print the router's own key there, then on the computer read the key the network offers; the long `ssh-ed25519 AAAA…` text must be identical. Compare only those two fields (type and key), never whole lines: the router prints a comment `root@name` after its key, and OpenSSH 10 prints an extra line starting with `#`, so whole lines never match. On older firmware use `dropbear_rsa_host_key` and `-t rsa`.

   ```text
   dropbearkey -y -f /etc/dropbear/dropbear_ed25519_host_key | grep ^ssh-ed25519 | awk '{print $1,$2}'
   ```

7. On the computer (Terminal or Git Bash; in PowerShell without Git Bash run `ssh-keyscan -t ed25519 ROUTER_ADDRESS` alone and compare the line that does not start with `#` yourself). The output has the form `ADDRESS ssh-ed25519 AAAA…`; the command prints the last two fields:

   ```text
   ssh-keyscan -t ed25519 ROUTER_ADDRESS 2>/dev/null | grep -v '^#' | awk '{print $2,$3}'
   ```

8. When the two texts are equal, connect once so that the computer saves the key, and accept it. The backup of section 6 then runs without any question (a yes or no question inside the backup redirect would hang or corrupt the archive). Type the password only into the hidden prompt.

   ```text
   ssh root@ROUTER_ADDRESS exit
   ```

9. Without a console: connect the computer to the router by a network cable with no other device between them, then connect once with the command below and accept the key only if the computer is on that cable: here the trust is the cable itself (nothing can be in between), a comparison inside that same session proves nothing more. Later SSH stops by itself if the key ever changes («REMOTE HOST IDENTIFICATION HAS CHANGED»): then stop and find out why, never delete the saved key just to get past it. Type the password only into the hidden prompt.

   ```text
   ssh root@ROUTER_ADDRESS
   ```

10. OpenSSH 10 or newer may print «WARNING: connection is not using a post-quantum key exchange algorithm» when it talks to the router's older SSH server (dropbear 2020.81 on GL.iNet 4.11.0). It is a notice about future attacks on recorded traffic, not an error: the session is encrypted and works. Do not change the router's SSH or crypto settings because of it.

11. Copying files to the router: `scp FILE root@ROUTER_ADDRESS:/tmp/` (section 7 gives the exact list). If `scp` reports that `sftp-server` is missing, add `-O` right after `scp`. With Git for Windows inside PowerShell, call the tools by their full path, for example `& "C:\Program Files\Git\usr\bin\scp.exe"`.

### 4. Packages the program needs

The complete list is shipped as `/usr/share/homensai-vpn/requirements.json` (in the source archive: `router/files/usr/share/homensai-vpn/requirements.json`) and checked by `router-test-kit/00-prerequisites.sh`. Names are the opkg package names of OpenWrt 21.02 and newer (up to 24.10). OpenWrt 25.x uses `apk` instead of `opkg`; this package does not support it.

Check everything at once (read-only, no Python needed; copy the script to `/tmp` first as in section 7):

```text
sh /tmp/00-prerequisites.sh
```

Every required package in one go from the firmware's own feeds, for a supported router that misses several (needs internet on the router; about 25 MB of flash in total, mostly Python: `python3` alone is about 34 packages and 21 MB and takes about 4 minutes on a slow router, so say this to the person before asking for the yes). `opkg` skips packages that are already installed. Not for plain OpenWrt: it is not supported, packages do not change that.

```text
opkg update && opkg install python3 lua lua-cjson libuci-lua libubus-lua libubox-lua luci-lib-nixio curl ip-full ubus rpcd luci-base ca-bundle uhttpd jsonfilter usign busybox
```

Optional: the protection table for Auto and the VPN/feature tools (GL.iNet firmware already has the VPN tools):

```text
opkg install nftables-json wireguard-tools openvpn-openssl conntrack tc-tiny
```

Check a single package or module: `opkg status NAME` (lines Version and Status), `python3 -V`, `lua -v`, or for a Lua module `lua -e "require('uloop')"` (no output means it loads).

Versions. «Minimum» is the oldest version that works; older stops the check with an upgrade command (`opkg update && opkg upgrade NAME` — only the named package, never everything). «Known versions» are the versions recorded on a real GL.iNet 4.11.0 router and those of the OpenWrt 21.02.7 feed used in the emulator test; `00-prerequisites.sh` compares with the highest of them, and a newer one gives only a WARN («not yet verified, expected to work»). If your feed offers only versions older than the minimum (Python older than 3.9 means OpenWrt 19.07 or older), this firmware is not supported: update the router to an official firmware based on OpenWrt 21.02 or newer from the router maker first.

A package is not in the feed. First run `opkg update` and read its errors (no internet, a feed that does not answer). Then look at the feeds of your firmware in `/etc/opkg/distfeeds.conf`. If the package is still missing, the only allowed other source is the official OpenWrt download server for exactly your release and architecture, for example `https://downloads.openwrt.org/releases/21.02.7/packages/aarch64_cortex-a53/base/` (the release from `/etc/openwrt_release`, the architecture from `opkg print-architecture`). Download the `.ipk` and the `Packages` file of the same folder, check that the `SHA256sum` written there for that package equals the checksum of your file, copy it to `/tmp` and install it with `opkg install /tmp/FILE.ipk` (no force options). Never use random sites or packages of another release or architecture. If it still cannot be installed, stop and ask for help (Help topic «Where to get help»).

What keeps working when something is missing: without `libubox-lua`, `libubus-lua`, `libuci-lua`, `lua-cjson` or `curl` the program does not stop: the slower Python monitor and Python Auto supervisor run instead, and the page shows `LUA-MODULE-MISSING` with the package to install. Without `nftables` monitoring works but Auto cannot start. Without `python3` nothing runs: it is required.

| Package | Kind, check and versions |
|---|---|
| `python3` | Required (package dependency). `/usr/bin/python3`; check: `opkg status python3`. Minimum: 3.9. Known versions: 3.9.15-1 (recorded on a GL.iNet 4.11.0 router), 3.9.16-1 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: the Python monitor (fallback of the Lua one), the RPC answers, the install guards; the full python3 package pulls every python3-* part the program imports. |
| `lua` | Required (package dependency). `/usr/bin/lua`; check: `opkg status lua`. Minimum: 5.1.5. Known versions: 5.1.5-9 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: the fast Lua monitor, the Lua Auto supervisor and the page helpers. |
| `lua-cjson` | Required (package dependency). module `cjson`; check: `lua -e "require('cjson')"`. Minimum: any OpenWrt 21.02+. Known versions: 2.1.0-2 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: JSON for every Lua part. |
| `libuci-lua` | Required (package dependency). module `uci`; check: `lua -e "require('uci')"`. Minimum: any OpenWrt 21.02+. Known versions: 2021-04-14-4b3db117-5 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: reads and saves the settings from Lua. |
| `libubus-lua` | Required (package dependency). module `ubus`; check: `lua -e "require('ubus')"`. Minimum: any OpenWrt 21.02+. Known versions: 2021-06-30-4fc532c8-2 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: the Lua monitor's ubus object (page answers without Python). |
| `libubox-lua` | Required (package dependency). module `uloop`; check: `lua -e "require('uloop')"`. Minimum: any OpenWrt 21.02+. Known versions: 2021-05-16-b14c4688-2 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: uloop, the event loop of the Lua monitor; without it the Python monitor runs instead (LUA-MODULE-MISSING). |
| `luci-lib-nixio` | Required (package dependency). module `nixio`; check: `lua -e "require('nixio')"`. Minimum: any OpenWrt 21.02+. Known versions: git-20.234.06894-c4a4e43 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: faster sockets, files and process control in Lua (every use has a plain fallback). |
| `curl` | Required (package dependency). `/usr/bin/curl`; check: `opkg status curl`. Minimum: any OpenWrt 21.02+. Known versions: 7.83.1-4.1 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: HTTPS checks of the Lua monitor through each tunnel, Telegram, speed tests. |
| `ip-full` | Required (package dependency). `/usr/libexec/ip-full`; check: `opkg status ip-full`. Minimum: any OpenWrt 21.02+. Known versions: 5.11.0-3 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: routes, rules and devices of the two VPN channels (busybox ip is not enough). |
| `ubus` | Required (package dependency). `/bin/ubus`; check: `opkg status ubus`. Minimum: any OpenWrt 21.02+. Known versions: 2021-06-30-4fc532c8-2 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: system bus: board identity, services, the page RPC. |
| `rpcd` | Required (package dependency). `/sbin/rpcd`; check: `opkg status rpcd`. Minimum: any OpenWrt 21.02+. Known versions: 2022-02-19-8d26a1ba-1 (recorded on a GL.iNet 4.11.0 router), 2022-02-19-8d26a1ba-1 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: answers the page calls (/usr/libexec/rpcd/homensai-vpn). |
| `luci-base` | Required (package dependency). `/www/luci-static/resources/luci.js`; check: `opkg status luci-base`. Minimum: any OpenWrt 21.02+. Known versions: git-22.335.71649-0ecaf74 (recorded on a GL.iNet 4.11.0 router), git-23.093.57360-e98243e (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: the LuCI web interface that shows the page. |
| `ca-bundle` | Required (package dependency). `/etc/ssl/certs/ca-certificates.crt`; check: `opkg status ca-bundle`. Minimum: any OpenWrt 21.02+. Known versions: 20211016-1 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: trusted certificates for the HTTPS checks. |
| `uhttpd` | Required (part of the firmware). `/usr/sbin/uhttpd`; check: `opkg status uhttpd`. Minimum: any OpenWrt 21.02+. Known versions: 2021-03-21-15346de8-2 (recorded on a GL.iNet 4.11.0 router), 2021-03-21-15346de8-2 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: the web server of LuCI. |
| `jsonfilter` | Required (part of the firmware). `/usr/bin/jsonfilter`; check: `opkg status jsonfilter`. Minimum: any OpenWrt 21.02+. Known versions: 2018-02-04-c7e938d6-1 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: reads JSON in the service script and the install kit. |
| `usign` | Required (part of the firmware). `/usr/bin/usign`; check: `opkg status usign`. Minimum: any OpenWrt 21.02+. Known versions: 2020-05-23-f1f65026-1 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: checks the release signature in 02-install.sh. |
| `busybox` | Required (part of the firmware). `/bin/busybox`; check: `opkg status busybox`. Minimum: any OpenWrt 21.02+. Known versions: 1.33.2-2 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: sh, logger, flock, sha256sum, timeout, mktemp, tar, awk used by the scripts. |
| `nftables / nftables-json / nftables-nojson` | Needed for auto only. `/usr/sbin/nft`; check: `opkg status nftables`. Minimum: any OpenWrt 21.02+. Known versions: 0.9.6-2 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: the program's own protection table while Auto switches (nftables-json or nftables-nojson provide it). |
| `wireguard-tools` | Optional feature. `/usr/bin/wg`; check: `opkg status wireguard-tools`. Minimum: any OpenWrt 21.02+. Known versions: 1.0.20210223-2 (recorded on a GL.iNet 4.11.0 router), 1.0.20210223-2 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: WireGuard channels (GL.iNet firmware ships it). |
| `openvpn-openssl` | Optional feature. `/usr/sbin/openvpn`; check: `opkg status openvpn-openssl`. Minimum: any OpenWrt 21.02+. Known versions: 2.6.12-1 (recorded on a GL.iNet 4.11.0 router), 2.5.3-4 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: OpenVPN channels (GL.iNet firmware ships it). |
| `conntrack` | Optional feature. `/usr/sbin/conntrack`; check: `opkg status conntrack`. Minimum: any OpenWrt 21.02+. Known versions: 1.4.6-3 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: clears the stale connections of the old channel after a switch (flow reset). |
| `tc-tiny / tc-full / tc-bpf` | Optional feature. `/sbin/tc`; check: `opkg status tc-tiny`. Minimum: any OpenWrt 21.02+. Known versions: 5.11.0-3 (OpenWrt 21.02.7 feed, used by the emulator test). Purpose: optional queue management (SQM) on the tunnels (tc-full works too). |

### 5. Download and verify the package

1. Open the releases page https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/releases and choose one version. «Pre-release» means a test build. Read its notes: what was verified on a router and what was not.

2. From the same release download: the package `homensai-auto-vpn_VERSION_all.ipk`, its `.sha256` file, and, if the release has them, `homensai-auto-vpn_VERSION_all.ipk.sig` and `CHAIN.jsonl`. The «Source code (tar.gz)» of the same release, with the install scripts in its `router-test-kit` folder, is already unpacked in the folder of section 0. Never mix files from different versions.

3. Linux, macOS or Git Bash, in the folder of section 0 (replace `TAG` and `VERSION`). A release without signature files answers `404` for `.sig` and `CHAIN.jsonl`; that is expected only for releases published before signing (step 12).

   ```text
   for f in homensai-auto-vpn_VERSION_all.ipk homensai-auto-vpn_VERSION_all.ipk.sha256 homensai-auto-vpn_VERSION_all.ipk.sig CHAIN.jsonl; do curl -fL --proto '=https' -O https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/releases/download/TAG/$f; done
   ```

4. Windows PowerShell, in the folder of section 0:

   ```text
   foreach ($f in 'homensai-auto-vpn_VERSION_all.ipk','homensai-auto-vpn_VERSION_all.ipk.sha256','homensai-auto-vpn_VERSION_all.ipk.sig','CHAIN.jsonl') { curl.exe -fL --proto =https -O https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/releases/download/TAG/$f }
   ```

5. Compute the checksum on Windows (PowerShell, in the download folder):

   ```text
   Get-FileHash .\homensai-auto-vpn_VERSION_all.ipk -Algorithm SHA256
   ```

6. On Linux:

   ```text
   sha256sum homensai-auto-vpn_VERSION_all.ipk
   ```

7. On macOS:

   ```text
   shasum -a 256 homensai-auto-vpn_VERSION_all.ipk
   ```

8. The 64-character value must equal the value in the `.sha256` file and in the release notes (PowerShell prints capital letters; that does not matter). Compare the file size too when the notes give it. On any difference delete the file, download it again and do not install it.

9. Signed releases carry `.ipk.sig` and `CHAIN.jsonl`. The router checks both with its own `usign` in section 7 before anything is changed. On a first installation the script trusts the release keys inside the kit, so compare their full fingerprints with the fingerprint FP you took outside the archive (section 0); the values printed below are inside the archive and prove nothing by themselves. Published fingerprints (03.11.2026): main key `701cdf098a0f849f` → `af551e8dadc9a871670704f85db928788d173773a5770de225098de33d094add`; reserve key `a1c06016584475fa` → `cb110c9917360178de0b0d98d9763c904c80f4417234674214700ff6b58fd0e7`. To compute one from the unpacked source archive (Linux, macOS or Git Bash):

   ```text
   sed -n 2p router/files/etc/homensai-vpn/keys/701cdf098a0f849f | tr -d '\r\n' | sha256sum
   ```

10. The same for the reserve key `a1c06016584475fa` (it must print `cb110c9917360178de0b0d98d9763c904c80f4417234674214700ff6b58fd0e7`):

   ```text
   sed -n 2p router/files/etc/homensai-vpn/keys/a1c06016584475fa | tr -d '\r\n' | sha256sum
   ```

11. The keys the first installation actually trusts are the `TRUSTED_KEYS` line of `router-test-kit/02-install.sh` (the copy in `router/files/etc/homensai-vpn/keys` is what later upgrades trust). Check both: print the line, then compute the fingerprint of each key text after the colon (the part starting with `RW`) and compare it with the published values above; the next two commands print the fingerprints of the main and of the reserve key from the kit line.

   ```text
   grep TRUSTED_KEYS= router-test-kit/02-install.sh
   ```

12. Linux, macOS or Git Bash:

   ```text
   grep TRUSTED_KEYS= router-test-kit/02-install.sh | sed 's/.*701cdf098a0f849f:\([^ ]*\).*/\1/' | tr -d '\r\n' | sha256sum
   ```

13. The reserve key from the kit line (it is the last one, followed by a quote, so the quote is excluded; it must print the reserve value `cb110c99…58fd0e7`):

   ```text
   grep TRUSTED_KEYS= router-test-kit/02-install.sh | sed "s/.*a1c06016584475fa:\([^ ']*\).*/\1/" | tr -d '\r\n' | sha256sum
   ```

14. Releases published before signing have no `.sig`. Then only the checksum protects the package and the install script needs `--allow-unsigned`. Use that option only for such a release, never to skip a failed check.

### 6. Make a backup

1. Section 3 must be done first: the host key is checked and saved by the single `ssh root@ROUTER_ADDRESS exit` there, so the backup runs without any question. Use the shell of section 3 for all commands below.

2. Best way, Linux, macOS or Git Bash: stream the backup straight into GnuPG AES-256, so it is never written unencrypted. You type the password (`--pinentry-mode loopback` asks in this terminal); then test it with the second command (password again; it must list `etc/config/network`). The ways below write a plain file first and encrypt it afterwards.

   ```text
   ssh root@ROUTER_ADDRESS 'sysupgrade -b -' | gpg --pinentry-mode loopback --no-symkey-cache --symmetric --cipher-algo AES256 -o router-backup.tar.gz.gpg && gpg --pinentry-mode loopback --no-symkey-cache -d router-backup.tar.gz.gpg | tar -tzf - | grep etc/config/network
   ```

3. Windows PowerShell with the OpenSSH Client (the `cmd /c` wrapper keeps the binary archive intact):

   ```text
   cmd /c "ssh root@ROUTER_ADDRESS sysupgrade -b - > router-backup.tar.gz"
   ```

4. Windows PowerShell without the OpenSSH Client (there `ssh` is «not recognized»): easiest is the Git Bash form below. Or call the ssh of Git for Windows by its full path; the backtick before each inner quote is PowerShell's escape character:

   ```text
   cmd /c "`"C:\Program Files\Git\usr\bin\ssh.exe`" root@ROUTER_ADDRESS sysupgrade -b - > router-backup.tar.gz"
   ```

5. Git Bash, Linux or macOS:

   ```text
   ssh root@ROUTER_ADDRESS 'sysupgrade -b -' > router-backup.tar.gz
   ```

6. Check that the archive opens; the list must show files such as `etc/config/network`:

   ```text
   tar -tzf router-backup.tar.gz
   ```

7. Without SSH: LuCI → System → Backup / Flash Firmware → «Generate archive». Use only the backup button on that page, never its firmware flashing part.

8. What the archive contains: the Wi-Fi passwords, the VPN keys, the hash of the administrator password and the SSH host keys of the router. `sysupgrade -b` only exports these settings; it never flashes. Never put the archive in Git, a chat or a shared folder, and keep only an encrypted copy on the computer: whoever gets the plain file can read your Wi-Fi and VPN secrets. Section 0 installed 7-Zip, so it is always there. Linux, macOS or Git Bash (macOS with Homebrew `sevenzip`: `7zz`); AES-256, `-mhe=on` also hides the file names, and it asks for the password twice:

   ```text
   7z a -p -mhe=on router-backup.7z router-backup.tar.gz
   ```

9. Windows PowerShell (7-Zip, AES-256, asks for the password twice):

   ```text
   & "C:\Program Files\7-Zip\7z.exe" a -p -mhe=on router-backup.7z router-backup.tar.gz
   ```

10. Check the encrypted copy: it asks for the password and must end with `Everything is Ok` (Windows: `& "C:\Program Files\7-Zip\7z.exe" t router-backup.7z`). Then delete the unencrypted file at once: `rm router-backup.tar.gz` (PowerShell: `Remove-Item router-backup.tar.gz`).

   ```text
   7z t router-backup.7z
   ```

11. Second way: GnuPG, AES-256, asks for the password; then delete the unencrypted file. Section 0 installed it on Linux and macOS; Git for Windows contains `gpg`, so on Windows run it in Git Bash. Or keep the file only on an encrypted disk (BitLocker, FileVault, LUKS). The password is yours alone: if an AI agent helps you, it must not choose, see or type it, and its terminal cannot answer the prompt, so run the encryption command yourself in your own terminal window. Remember the password: without it this copy cannot be restored.

   ```text
   gpg --symmetric --cipher-algo AES256 router-backup.tar.gz
   ```

12. A second copy stays on the router. Right before it installs, `02-install.sh` saves the same `sysupgrade -b` archive to `/root/homensai-preinstall/backup-DATE.tar.gz` (folder 0700, file 0600, the last 2 copies kept, outside the package so it survives removal; message `PREINSTALL-BACKUP-SAVED`). It needs no archiver and no password, because its secrets already live on this router. It still works when the computer copy or its password is lost, but not when the router itself is reset or broken: that is why the encrypted computer copy comes first. With less than 1 MiB of free flash the script prints `PREINSTALL-BACKUP-SKIPPED` and installs anyway. Section 12 restores either copy.

### 7. Install over SSH (recommended)

1. Connect (section 3: host key checked, password only into the hidden prompt). If a saved key changed, stop and find out why (Help topic «How to connect by SSH»).

   ```text
   ssh root@ROUTER_ADDRESS
   ```

2. On the router, make sure it is the intended router (read-only). `board_name` `glinet,mt3000-snand` means GL-MT3000, `glinet,gl-mt6000` means GL-MT6000; the second command prints the firmware (nothing on plain OpenWrt), the third the installed version of the program or «not installed».

   ```text
   ubus call system board; cat /etc/glversion; opkg status homensai-auto-vpn | grep Version || echo 'homensai-auto-vpn: not installed'
   ```

3. On your computer, in the folder with the downloads and the unpacked source archive, copy the files into `/tmp` of the router. Leave out `.sig` and `CHAIN.jsonl` if the release has none. If `scp` reports that `sftp-server` is missing, add `-O` right after `scp`. `/tmp` lives in memory and is cleared by a reboot.

   ```text
   scp homensai-auto-vpn_VERSION_all.ipk homensai-auto-vpn_VERSION_all.ipk.sig CHAIN.jsonl router-test-kit/00-prerequisites.sh router-test-kit/01-preflight.sh router-test-kit/02-install.sh router-test-kit/03-verify.sh router-test-kit/04-uninstall.sh root@ROUTER_ADDRESS:/tmp/
   ```

4. On the router, check the checksum of the copied package again; it must equal the value from section 5.

   ```text
   sha256sum /tmp/homensai-auto-vpn_VERSION_all.ipk
   ```

5. How long it takes. On a slow router the checks (`00-prerequisites.sh`, `01-preflight.sh`), the installation of Python and the package installation each take several minutes (in the emulator: Python about 4 minutes, the prerequisite check over 3 minutes and the preflight about 5 minutes once Python is present, the install about 3 minutes, `03-verify.sh wait` up to 5 minutes). A quiet terminal does not mean a hang: do not interrupt, do not start a second copy, and give the command a timeout of at least 10 minutes (an AI agent: run it in the background and read its output file).

6. On the router, run the prerequisite check (read-only, no Python needed). It ends with `== RESULT: READY ==` or with `FIX` lines that are the exact commands to run.

   ```text
   sh /tmp/00-prerequisites.sh
   ```

7. If it is NOT READY because of `dependency … missing` or `older than the minimum` lines, run the `FIX` command it printed (from the firmware's own feeds; the example lists two typical names), then run the check again. Before you run it, know what it costs (an AI agent tells the person before asking for the yes): for `python3` about 34 packages, about 21 MB of download and of flash and about 4 minutes (measured in the emulator; `opkg install --noaction NAME` lists the packages without installing, but downloads them into /tmp: let it finish; on OpenWrt 24.10 the whole FIX line with the VPN packages was 72 packages, 12 MB to download, about 31 MB of flash; `df -h /overlay` shows the free flash). Do not run `opkg upgrade` of everything and do not add foreign feeds. A package that is not in the feed: section 4. Any other FAIL: section 14 and 15, do not continue.

   ```text
   opkg update && opkg install python3 libubox-lua
   ```

8. Then run the read-only preflight. It runs the prerequisite check again, saves a fingerprint of the network settings and ends with `READY to continue` or `NOT READY, fix FAIL lines`. A line `WARN vendor hash differs … VENDOR-CODE-CHANGED` is not a failure (section 14).

   ```text
   sh /tmp/01-preflight.sh
   ```

9. Install. The script checks size, sha256, signature and release chain, makes sure Auto is off, then runs the normal `opkg install` without force flags. For a release published before signing append ` --allow-unsigned`.

   ```text
   sh /tmp/02-install.sh /tmp/homensai-auto-vpn_VERSION_all.ipk
   ```

10. Before `opkg install` the script saves the router copy of section 6 and prints `PREINSTALL-BACKUP-SAVED: /root/homensai-preinstall/backup-DATE.tar.gz` with the restore command. `WARNING: PREINSTALL-BACKUP-SKIPPED` or `PREINSTALL-BACKUP-FAILED` does not stop the installation; then only your computer copy exists.

11. Normal messages of the installation: `LIFECYCLE-INSTALL-READY` (first installation, Auto has never run) or `LIFECYCLE-AUTO-DISABLED` (upgrade: Auto was kept off), then `Configuring homensai-auto-vpn.` and `opkg exit code: 0`. Older packages also printed «Command failed: Not found» on a first installation: harmless (the service was not registered yet).

12. Verify. `wait` gives the monitor up to 90 s for the first sample and rpcd up to 5 minutes to register the program's RPC object (lines «waiting for rpcd to register…» show the progress). Every line should be PASS. An exit code 0 of opkg alone does not prove success.

   ```text
   sh /tmp/03-verify.sh wait
   ```

13. If verification says «status RPC object homensai-vpn not found», rpcd has not registered the object yet: wait two or three minutes and run the same check again (command below). Do not reload rpcd: every reload starts the registration again. Only if it still says «not found after waiting»: check `opkg status homensai-auto-vpn`, then run `/etc/init.d/rpcd restart` once and the check again. «status call timed out» means the service is there but slow: wait two minutes and run `sh /tmp/03-verify.sh wait` again. «the monitor restarts again and again» or «no monitor process»: read `logread -e homensai-vpn | tail -n 30`; a missing package is named there (section 15).

   ```text
   sh /tmp/03-verify.sh wait
   ```

### 8. Install through the LuCI page (without SSH)

1. Verify the checksum on your computer first (section 5). This path runs neither the preflight nor the signature check; only the package's own install guards run. Prefer SSH when you can.

2. Open the GL.iNet admin panel → System → Advanced Settings and go to LuCI.

3. LuCI → System → Software: press «Update lists…». It downloads the package lists of the firmware's own feeds and installs nothing; it is needed for dependencies.

4. Without SSH the prerequisite check cannot run. Make sure the packages of section 4 are installed: in LuCI → System → Software type each name into «Filter», and press «Install…» for every missing one (only from the firmware's own lists).

5. Press «Upload Package…», choose the `.ipk`, upload it, check the name and version in the dialog and press «Install». Do not tick overwrite or force options. Never load the `.ipk` in «Flash new firmware image»: it is not firmware.

6. Read the output. If it shows an error or a code (`LIFECYCLE-…`, `MONITOR-ONLY-DEPLOYMENT`, a missing dependency), stop and look it up in section 14.

7. Open Services → HomenS.AI Auto VPN and press Ctrl+F5. If the page is empty or old, see the Help topic «The page is old, empty or says the monitor is not running».

### 9. First start: wizard and terms

1. Open LuCI → Services → HomenS.AI Auto VPN and press Ctrl+F5 (Cmd+Shift+R on macOS) so the browser loads the new page.

2. The four-step wizard opens: Router (the detected model and readiness lamps; the model cannot be chosen by hand) → Channels (primary and reserve: two different VPN clients from GL.iNet → VPN) → Behaviour (how fast to switch, router load, optional Telegram) → Terms and start.

3. On the last step press «Save without starting» (Auto stays off) or «Accept terms and turn Auto on» («Turn Auto on» when the terms are already accepted). Only you read and accept the terms; no script, helper or AI agent may accept them for you. Acceptance of the same terms version is remembered on the router. On a slow router the save can take longer than the browser waits: the page then shows «Saving… checking the router» and reads the settings for up to 3 minutes before «Settings saved» (ONBOARDING-SAVE-PENDING); press nothing meanwhile.

4. Every step has «Skip — open the interface». Skipping never starts Auto and never accepts the terms.

5. Later the pair is changed in Settings → Channels: primary and reserve (Console view: the Channels tab).

6. The page shows no data or no wizard. Right after an installation the router service may need a minute or two: the page then shows «The router service is not answering yet», asks again by itself every 10 s and opens the wizard as soon as the router answers. If nothing changes for a few minutes: press Ctrl+F5, run `sh /tmp/03-verify.sh wait` and `logread -e homensai-vpn | tail -n 30` on the router and look up the lines in section 15. The wizard opens by itself only on a router that is not configured yet; after an upgrade or with a saved pair the dashboard opens. To open the wizard anyway add `?wizard=1` to the page address.

7. Language: the page follows the language of your browser (Russian for Russian, Ukrainian, Belarusian or Kazakh, otherwise English) until you choose one with the language button at the top; the choice is kept in this browser.

### 10. What runs after installation

Monitoring starts at once and always runs: it checks both channels and keeps the history, traffic and response figures. It cannot be turned off (`MONITOR-ALWAYS-ON`); a page that says monitoring is not running shows an error: press «Restore monitoring», and if it does not come back, reinstall the package.

Auto is off until you start it with its switch or the wizard button, and only when the readiness checks pass. Saving settings never starts Auto.

While Auto runs, a failed primary leads to a switch only after the reserve passes its checks; the return follows the rule you chose. A switch can interrupt open connections. Auto changes only the routing order of the two chosen VPN channels and its own protection table; it does not edit Wi-Fi, DHCP, WAN or the VPN profiles.

Auto that you started comes back by itself after a reboot or a power cut, with all its start checks. Stop cancels that.

### 11. Upgrade to a newer version

1. Read the notes of the new release and make a fresh backup (section 6).

2. Turn Auto off on the page and wait until the page shows Auto off and no recovery running; «accepted» or «queued» is not finished yet. The install script refuses while Auto is on.

3. Download and verify the new package and the kit of the same release (section 5), copy them to `/tmp` and run `01-preflight.sh`, `02-install.sh` and `03-verify.sh wait` as in section 7. Settings, the channel pair, the history and the acceptance of the same terms version are kept.

4. While the package operation runs, the page shows `MAINTENANCE-IN-PROGRESS`: Start and the switching buttons are refused, Stop always works.

5. Press Ctrl+F5, check the installed version, then start Auto yourself if you want it.

   ```text
   opkg status homensai-auto-vpn | grep Version
   ```

6. Automatic rollback (packages of the release that ships this guide and of later releases; not yet verified on a router): if the new package fails its file self-check during the upgrade, the program restores exactly the previous working version from its verified copy and starts it. Settings, journal and history are not touched; Auto runs again only if you had started it. The page shows `UPGRADE-ROLLED-BACK`: download the package again, verify it and install again. Without a matching copy (`UPGRADE-ROLLBACK-UNAVAILABLE`, `UPGRADE-ROLLBACK-VERSION`, `UPGRADE-ROLLBACK-FAILED`) the service stays off until you install a verified package; less than 8 MB free flash prevents the copy (`INTEGRITY-SNAPSHOT-NO-SPACE`).

7. «Own VPN» (Full VPN control) on: a package upgrade never hands the VPN back to GL. The upgrade refreshes the module's boot service and, with the mode on, restarts it with the new version; the kill switch and the tunnels stay during the restart. A firmware upgrade is different: press «Return control to GL» first, upgrade the firmware, install the package again, then enable the mode again (docs/KNOWN-LIMITATIONS.md L-18; the firmware path is not verified on a real GL upgrade).

### 12. Roll back to the previous version by hand

1. You need the older package and the source archive of its own release (its kit). Verify the package checksum as in section 5.

2. Make a backup (section 6), turn Auto off on the page and wait until it is off.

3. Only when going back from 2.x to an older line (1.x or 0.9): if the file below exists, restore the old history format first. Events recorded after the change to the new format are lost.

   ```text
   cp /etc/homensai-vpn/native-history.v1.json /etc/homensai-vpn/native-history.json
   ```

4. Remove the current version. Settings and history stay on the router; the script refuses while Auto or the protection table is active.

   ```text
   sh /tmp/04-uninstall.sh
   ```

5. Copy the older package and the scripts of its own kit to `/tmp` (they replace the newer scripts), then run its preflight and install. If a signed kit stops with `CHAIN-DOWNGRADE`, the router remembers a newer release; if you really want to go back, repeat the install command with ` --allow-downgrade` at the end.

   ```text
   sh /tmp/01-preflight.sh && sh /tmp/02-install.sh /tmp/homensai-auto-vpn_OLDVERSION_all.ipk
   ```

6. Verify with the old kit. An older version may show the terms again; you accept them yourself.

   ```text
   sh /tmp/03-verify.sh wait
   ```

7. Return the router settings as they were before the installation («as it was»). On the router, list the router copies of section 6 (the last 2 are kept):

   ```text
   ls -l /root/homensai-preinstall/
   ```

8. Check a copy without changing anything (a dry run): the list must show `etc/config/network` and the other settings files.

   ```text
   tar -tzf /root/homensai-preinstall/backup-DATE.tar.gz
   ```

9. Restore it. Warning: this replaces ALL current settings of the router (network, Wi-Fi, VPN, passwords) with the state saved right before the installation, and the router reboots at once; every change made since then is lost. The program itself stays installed: for a router exactly as before, remove the program first (section 13). Use the exact file name and run it only on the intended router:

   ```text
   sysupgrade -r /root/homensai-preinstall/backup-DATE.tar.gz && reboot
   ```

10. From the encrypted copy on your computer: decrypt it yourself (`7z x router-backup.7z` or `gpg -o router-backup.tar.gz -d router-backup.tar.gz.gpg`; you type the password), copy it to the router and restore it the same way. If you forgot that password, the router copy above still works: it needs none. The page does the same with the router copy: Settings → System and diagnostics → «Restore as it was» checks the copy (checksum, archive), stops Auto and reboots the router.

   ```text
   scp router-backup.tar.gz root@ROUTER_ADDRESS:/tmp/ && ssh root@ROUTER_ADDRESS 'sysupgrade -r /tmp/router-backup.tar.gz && reboot'
   ```

### 13. Remove the program

1. Turn Auto off on the page and wait until it is off.

2. With «Own VPN» on, the removal returns control to GL by itself after its own last checks (it can take a few minutes); a block kept for GL's VPN (hold_gl) is waited for about a minute and then ended by the removal, so the network is never left without internet. It goes ahead only when the mode is off; otherwise it is refused with `VPN-OWN-233`, «Own VPN» keeps protecting the network and the monitoring service runs again: press «Return control to GL» on the page, wait until the mode is off and remove again. The removal also withdraws the confirmation of the mode (a reinstall asks for it again). Never force the removal.

3. Remove only this application (`opkg remove homensai-auto-vpn` does the same without the extra checks). Shared dependencies such as python3 or lua are never removed: other software may need them.

   ```text
   sh /tmp/04-uninstall.sh
   ```

4. opkg can return 0 even when the lifecycle guard refused. Check: an empty result means the package is gone.

   ```text
   opkg status homensai-auto-vpn
   ```

5. Settings and history stay in `/etc/config/homensai_vpn` and `/etc/homensai-vpn` for a later reinstall. Delete them only if you want a clean router and keep a backup: they may hold your Telegram token. This cannot be undone. Files written by «Add a VPN channel» (`/etc/openvpn/homensai_*.ovpn` and `.auth`, they hold VPN keys) are deleted by the removal and by «Restore as it was» when no channel uses them any more; a file a configured channel still uses stays, and the removal names it: remove that channel in LuCI first.

   ```text
   rm -f /etc/config/homensai_vpn && rm -rf /etc/homensai-vpn
   ```

6. If the removal is refused, the message says why (for example an unfinished switch). Do not force it: follow the Help topic «I have no internet» and [router-test-kit/EMERGENCY.md](../router-test-kit/EMERGENCY.md).

### 14. Messages and codes: what to do

Messages of the install scripts and the most frequent codes. Every program code has a full explanation in [ERROR_CODES.md](ERROR_CODES.md) and in the app (Settings → Reference); a code on the page opens its explanation with one click.

| Message or code | What to do |
|---|---|
| `PC-PREREQUISITES-NOT-READY, == RESULT: NOT READY (PC-PREREQUISITES-NOT-READY) ==` | `pc-prerequisites.sh` or `.ps1` (section 0) could not make the computer ready: a required tool is still missing or too old. Do what its `FIX` lines say (for example install it with your system's package manager, update Windows, or install winget), then run the script again. Do not continue with the router steps before `READY`. |
| `ARCHIVER-MISSING` | Neither 7-Zip nor GnuPG could be installed on the computer, so the backup of section 6 cannot be encrypted. Install one of them from your system's official repository (packages `p7zip-full`/`7zip` or `gnupg`) or keep the backup only on an encrypted disk; the router copy of section 6 is made anyway. |
| `SUDO-PASSWORD-NEEDED` | Installing on Linux needs `sudo`, and `sudo` must ask for your computer password, which an AI agent's terminal cannot do. Run `sh router-test-kit/pc-prerequisites.sh` yourself in your own terminal window, then let the agent continue. |
| `PREINSTALL-BACKUP-SKIPPED, PREINSTALL-BACKUP-FAILED` | `02-install.sh` could not keep the router copy (less than 1 MiB of free flash, or `sysupgrade -b` failed). The installation continues; only the encrypted copy on your computer exists, so keep it safe. |
| `INSTALL-USAGE, FINGERPRINT-NEEDED, KIT-INCOMPLETE, KIT-TAG-MISMATCH, KIT-KEYS-MISMATCH, KIT-MODIFIED` | `install-all.sh` refused an option, got no `--fingerprint`, misses a kit file, was asked for another release, found no kit key with your fingerprint, or a kit file differs from the signed kit list. Nothing was changed. Take the fingerprint again from an independent source (section 0), unpack the whole source archive again; on KIT-KEYS-MISMATCH or KIT-MODIFIED do not use that archive. |
| `DOWNLOAD-FAILED, PACKAGE-SIZE-MISMATCH, PACKAGE-HASH-MISMATCH` | A release file did not download over HTTPS, or the package differs from the kit or its `.sha256` (a changed download is deleted on the computer). Run the command again; if it repeats, do not install. Without internet on the computer use `--from-dir FOLDER` with files downloaded by a browser. |
| `HOSTKEY-UNVERIFIED, HOSTKEY-MISMATCH, ROUTER-UNREACHABLE, SSH-LOGIN-FAILED, SSH-PASSWORD-NEEDED` | The router's key was not confirmed or differs, the router does not answer, the login failed, or the password must be typed by you. Compare the key (section 3), check address and cable, or run the command in your own terminal window (or with `--identity`). Never skip the host key check. |
| `PERSON-STEP-NEEDED, PC-BACKUP-ENCRYPTED, PC-BACKUP-FOUND, BACKUP-ENCRYPT-FAILED` | The computer copy of the backup: you must type its password yourself (run the printed `--backup-only` command, then the install again; nothing was saved before), it was encrypted, an encrypted copy of this router from today exists, or encrypting or the test decryption failed (nothing kept; run again; the router copy of section 6 still follows). |
| `ROUTER-PACKAGES-NEEDED, ROUTER-FEEDS-UNSIGNED, ROUTER-PACKAGES-FAILED, COPY-FAILED, PREFLIGHT-NOT-READY, INSTALL-FAILED, VERIFY-FAILED` | A router step of `install-all.sh` stopped: packages need your yes (`--install-router-packages`), the router's opkg does not check feed signatures (install them by hand, section 4), they could not be installed, the copy to `/tmp` failed, or the preflight, install or verify script reported FAIL or STOP (its own line above names the code). Follow that code here, then run the command again. |
| `FIX   opkg update && opkg install …` | A line of `00-prerequisites.sh`: the exact command that installs what is missing. Run it on the router, then run the check again. |
| `STOP: size … / STOP: sha256 …` | The file is damaged or belongs to another version. Download it again from the same release; never edit the expected values in the script. |
| `KIT-UNAVAILABLE` | The scripts belong to a version that was not released (for example a development branch). Use the kit from the source archive of the same release as the package. |
| `WARN vendor hash differs … (native switching would be blocked VENDOR-CODE-CHANGED)` | A line of `01-preflight.sh`: a GL.iNet system script of this firmware differs from the audited one (a newer or changed GL.iNet firmware, or a test router). The installation may continue and monitoring works. Auto will be refused (VENDOR-CODE-CHANGED) until the vendor code matches the audited version. If the person wanted Auto, tell them this first and continue only after their yes. The explanation is in [ERROR_CODES.md](ERROR_CODES.md). |
| `run 01-preflight.sh first` | Run `sh /tmp/01-preflight.sh` before the install script. |
| `SIGNATURE-MISSING` | `.ipk.sig` and `CHAIN.jsonl` are not next to the package in `/tmp`. Copy them. `--allow-unsigned` only for a release that has no signature. |
| `SIGNATURE-INVALID, SIGNATURE-KEY-UNTRUSTED, SIGNATURE-KEY-REVOKED` | The package is not signed by a trusted release key. Do not install it; download from the official releases page again and report the case. |
| `SIGNATURE-TOOL-MISSING` | The router has no `usign` (it is part of the stock firmware). Stop and ask for help; do not install other tools to bypass it. |
| `CHAIN-HEAD-MISMATCH` | The package is not the newest entry of that `CHAIN.jsonl`: files of different releases are mixed. Take all files from one release. |
| `CHAIN-DOWNGRADE` | This release is older than the history the router remembers. Only for a deliberate rollback: repeat with `--allow-downgrade` (section 12). |
| `CHAIN-FORK, CHAIN-FORMAT, CHAIN-SEQ-GAP, CHAIN-PREV-MISMATCH, CHAIN-KEY-…` | The release history is damaged or differs from the one installed. Do not install; report it. |
| `native_enabled=1; stop Auto first, LIFECYCLE-STOP-AUTO-FIRST` | Auto is on. Turn it off on the page and wait until it is off, then repeat. |
| `owned nft guard present` | The program's own protection table is still active (a recovery is unfinished). Do not delete it by hand first: follow the Help topic «I have no internet» and [router-test-kit/EMERGENCY.md](../router-test-kit/EMERGENCY.md). |
| `pending uci changes, LIFECYCLE-PENDING-UCI-CHANGES` | The program has unsaved settings changes. Look at them with `uci changes homensai_vpn` and save or discard them deliberately. |
| `LIFECYCLE-RECOVERY-UNFINISHED and other LIFECYCLE-…` | A switch or recovery is not finished. Wait, read the code explanation; never delete journals to get past it. |
| `dependency … missing, older than the minimum, PREREQUISITES-NOT-READY, DEPENDENCY-…, LIFECYCLE-PYTHON-REQUIRED` | Run the `FIX` command `00-prerequisites.sh` printed (section 7) and check again. A package that is not in the feed or a firmware with only older versions: section 4. |
| `free writable storage, CONFIG-STORAGE-FREE` | Less than 20 MiB free or the configuration storage is read-only. Free space; never remount or repair the flash by force. |
| `NOT-SUPPORTED, PLAIN-OPENWRT-NOT-SUPPORTED, FIRMWARE-NOT-OPENWRT, == RESULT: NOT SUPPORTED ==` | `00-prerequisites.sh` found no OpenWrt (`FIRMWARE-NOT-OPENWRT`), an apk-based OpenWrt 25.x (`PLAIN-OPENWRT-NOT-SUPPORTED`) or GL.iNet firmware on another model (`MONITOR-ONLY-DEPLOYMENT`); nothing was changed. Install no packages for it. Plain OpenWrt 21.02 to 24.10 is not refused: it passes for monitoring (`PLAIN-OPENWRT-MONITOR-ONLY`, section 1a). Help topic «Plain OpenWrt and other models». |
| `MONITOR-ONLY-DEPLOYMENT` | The board is not a GL-MT3000 or GL-MT6000. This router is not supported: the package starts no service there. |
| `UNSUPPORTED-BOARD, UNSUPPORTED-FIRMWARE, FIRMWARE-UNKNOWN` | Auto is refused on this model or firmware (switching is verified only with GL.iNet 4.11.0); monitoring keeps working. Choosing a model does not bypass it. |
| `TERMS-NOT-ACCEPTED` | Open the page and accept the terms yourself. |
| `SERVICE-AUTO-OFF` | Press «Switch the Auto service on» in the Monitoring block; this does not start Auto by itself. |
| `MAINTENANCE-IN-PROGRESS, MAINTENANCE-INTERRUPTED` | A package operation is running, or it was interrupted. Wait and reload; after an interruption install the package again. |
| `UPGRADE-ROLLED-BACK, UPGRADE-ROLLBACK-…, UPGRADE-NOT-INSTALLED` | The upgrade was rolled back or could not be finished (section 11). Follow the action of the code in [ERROR_CODES.md](ERROR_CODES.md). |
| `INTEGRITY-TOOL-MISSING, INTEGRITY-NO-AUTO` | The file self-check cannot run, so Auto is not started; the page and monitoring work. Reinstall the same version. |
| `status call timed out, status RPC object homensai-vpn not found, ubus homensai-vpn status unavailable` | «timed out»: the service is there but answers slowly (first start, a busy router, a monitor that keeps restarting); wait two minutes and verify again. «not found» (and the older «unavailable»): rpcd has not registered the object yet; run `sh /tmp/03-verify.sh wait` (it waits up to 5 minutes); do not reload rpcd, that starts the wait again (section 7). |
| `LUA-MODULE-MISSING` | A Lua module or curl is missing; the Python monitor runs instead (works, uses more memory). Install the named package and restart: `opkg update && opkg install PACKAGE && /etc/init.d/homensai-vpn restart`. |
| `RPC-INVENTORY-UNAVAILABLE` | The page could not read the settings: the router service does not answer yet. Wait a minute or two (the page retries by itself), then section 9, «The page shows no data or no wizard». |
| `ONBOARDING-SAVE-PENDING, ONBOARDING-SAVE-UNCONFIRMED` | PENDING: the router is still saving the wizard settings; the page checks them by itself for up to 3 minutes. UNCONFIRMED: no save showed up in that time; press the save button again, and if it repeats read `logread -e homensai-vpn` (line ONBOARDING-SAVE-RESULT). |

### 15. Problems found in test installations and what to do

Found in the emulator installs of 07.11.2026 (G1-G13: GL-MT3000 emulator, 2.1.0-alpha9; E-1 to E-9: runs 3 and 4 on a plain OpenWrt 21.02.7 and the GL-MT3000 emulator, 2.1.0-alpha10 build) and fixed in the release that ships this guide and in later releases. For each: what you may see, what it means, what to do. With a package older than this guide the message may still appear; the action is the same.

| Problem | What it means and what to do |
|---|---|
| `G1: FAIL configuration filesystem is read-only or writability is unknown` | Older preflights checked the writability with python3, so a router without python3 showed this second FAIL although its storage was fine. Now the check needs no Python. If it still fails: free space or see «free writable storage»; never remount the flash. |
| `G2: Host key verification failed, REMOTE HOST IDENTIFICATION HAS CHANGED, a key prompt inside the backup command` | The first SSH connection is the backup: check the host key first (section 3). A changed key means another device or a reset router: stop and find out why; never delete the saved key just to get past it. |
| `G3: ssh is not recognized as the name of a cmdlet` | Windows without the OpenSSH Client: Settings → Apps → Optional features → Add a feature → OpenSSH Client, or use Git Bash from Git for Windows (section 3). |
| `G4: module 'uloop' not found (logread), LUA-MODULE-MISSING, monitor processes: 0` | A Lua module the fast monitor needs was not installed (plain OpenWrt has no libubox-lua). In packages older than this guide the monitor then restarted endlessly; now the Python monitor runs instead. Fix: `opkg update && opkg install libubox-lua libubus-lua luci-lib-nixio curl && /etc/init.d/homensai-vpn restart` (section 4). |
| `G5: LIFECYCLE-AUTO-DISABLED on a first installation` | Older packages printed «Auto was switched off for the upgrade» even on a first installation. Nothing was switched off: Auto had never run. Now a first installation prints LIFECYCLE-INSTALL-READY. Nothing to do. |
| `G6: Command failed: Not found (during opkg install)` | The package restarted a service that was not registered yet; the stop half reported it. Harmless; fixed in the release that ships this guide. Continue with `03-verify.sh wait`. |
| `G7: monitor processes: 0 (enable in LuCI Settings -> Start monitor), rpcd not reloaded?` | Older 03-verify.sh counted only the Python monitor and called every status timeout an rpcd problem. Monitoring cannot be switched off (`MONITOR-ALWAYS-ON`): there is no «Start monitor». Use the 03-verify.sh of the same release; its lines now say «one monitor process (lua/monitor.lua …)», «status call timed out» or «not found». |
| `G8: the identify command ends with exit code 1` | On a first installation `opkg status … \| grep Version` finds nothing and returns 1. Harmless: it means «not installed». The command in section 7 now prints «homensai-auto-vpn: not installed» instead. |
| `G9: how to keep the backup encrypted` | The archive holds passwords and keys. Encrypt it (7-Zip AES-256 on Windows, `gpg --symmetric` on Linux/macOS) or keep it only on an encrypted disk, then delete the unencrypted copy (section 6). |
| `G10: WARNING: connection is not using a post-quantum key exchange algorithm` | OpenSSH 10+ talking to the router's dropbear 2020.81. A notice, not an error; the session is encrypted. Change nothing (section 3). |
| `G11: which release keys to compare` | The first installation trusts the keys in the `TRUSTED_KEYS` line of `02-install.sh`; compare those (and the copies in `router/files/etc/homensai-vpn/keys`) with the published fingerprints (section 5). |
| `G12: no wizard, only a dashboard with RPC-INVENTORY-UNAVAILABLE` | The router service did not answer (in the test: the monitor crash of G4 and a slow status). The page now says so, retries by itself and opens the wizard once the router answers. Otherwise: section 9, «The page shows no data or no wizard». |
| `G13: the page is in Russian although the browser is English` | In packages older than this guide Russian was the default. Now the page follows the browser language until you choose one with the language button at the top. |
| `E-1: FAIL board 'linux,dummy-virt' … (MONITOR-ONLY-DEPLOYMENT) without a FIX line on plain OpenWrt` | Plain OpenWrt has no GL.iNet VPN client profiles, so the program could watch no channel pair there; older guides still promised «installs and monitors». Now `00-prerequisites.sh` prints one `NOT-SUPPORTED` line (`PLAIN-OPENWRT-NOT-SUPPORTED`) with the reason, offers no package and never says READY; the guide says the same everywhere. Pre-creating `homensai_vpn.main.monitor_only` before the installation is no workaround: opkg then keeps that file and puts the package defaults into `/etc/config/homensai_vpn-opkg`. What to do: use a GL-MT3000 or GL-MT6000 with GL.iNet firmware. |
| `E-2: Settings not saved — ONBOARDING-SAVE-UNCONFIRMED after «Save without starting», although the router saved later` | LuCI waits 20 s for every answer; the save needed longer on a slow router. Now the router answers within 8 s (ONBOARDING-SAVE-PENDING when it is still saving) and the page reads the settings for up to 3 minutes until they show the save. With an older package: reload the page (Ctrl+F5); if the dashboard shows your pair, the save worked. |
| `E-3: status RPC object homensai-vpn not found right after the installation and again after rpcd reload` | rpcd registers the object only after the program answered its «list» call, and older packages answered it with a slow Python start (26 s in the emulator); every rpcd reload started that again. Now the list is a ready file (immediate) and `03-verify.sh wait` waits up to 5 minutes with progress lines. With an older package: wait two or three minutes and verify again; do not reload rpcd. |
| `E-4: the page names GL-MT6000 / GL-MT3000 on a router without GL.iNet firmware` | The page now names such a router «OpenWrt · board» and shows PLAIN-OPENWRT-NOT-SUPPORTED in Router readiness instead of GL models and «GL.iNet firmware unknown». |
| `E-5: 01-preflight FAIL board_name / FAIL GL.iNet firmware='' and «install what the FAIL/FIX lines above name (dependency lines)» when only the board failed` | The preflight now uses the same levels as `00-prerequisites.sh` (an untested GL.iNet firmware is a WARN) and names the real next step: NOT SUPPORTED (nothing to install), run the FIX command, or fix the FAIL lines. |
| `E-6: a stock OpenWrt accepts SSH as root with an empty password` | OpenWrt 21.02 has no root password until one is set and then accepts a blank SSH login. Set a password first (section 3); never leave a router without one. |
| `E-7: LIFECYCLE-INSTALL-READY printed twice in one installation` | Both package scripts printed it when settings already existed. Harmless; now it is printed once. |
| `E-8: wizard step 2 says «VPN clients configured in the GL.iNet panel were found» above «No suitable VPN clients»` | Misleading text when none was found; now it says «No VPN clients found.». Set up two VPN clients in the GL.iNet panel → VPN, then reload the page. |
| `E-9: logread shows «manual_switch_control in Lua: PAGE-CONTROLS-UNAVAILABLE» every few seconds` | Not a fault: the Python helper answers that page field instead. It is now logged at most once per 10 minutes. Nothing to do. |

### 16. Safety rules

The `.ipk` is an application, not firmware: never load it as firmware and never use a factory reset as a shortcut.

No `opkg --force-…` options, no `opkg upgrade` of all packages, no foreign package feeds.

Work only on the intended router and check its model and address before each change. If your home network depends on a GL-MT6000, do not install there unless you deliberately want to: continuous Auto is not accepted on the MT6000.

The computer scripts of section 0 install only from the official repositories of your system (or winget's official source, or Homebrew), print every package before they change anything, and never run downloaded text as code. Download over HTTPS only (`--proto '=https'`), never pipe a downloaded script into a shell, and read a script before you run it.

Backups contain secrets. Never put passwords, tokens, keys or full configuration files into a chat, a screenshot or a public repository.

Never accept the terms on someone else's behalf: only the person accepts them, AI agents never do. Start Auto only when the person wants it: an AI agent may press Start only when the person explicitly asks it to start Auto.

Do not delete the program's journals or protection tables to get unstuck, and do not reorder VPN rules by guess: use Help and [router-test-kit/EMERGENCY.md](../router-test-kit/EMERGENCY.md).

### 17. Let an AI agent do it

If you do not want to type commands, an AI agent with a terminal on your computer (Codex, Claude Code or similar) can do these steps for you. A plain chat without tools cannot install anything.

Copy the prompt from the Help topic «Prompt for your AI agent» (it has a copy button); the same text is in [AI-INSTALL.en.md](AI-INSTALL.en.md) and [AI-INSTALL.ru.md](AI-INSTALL.ru.md) and at the end of the guide files [INSTALL.en.md](INSTALL.en.md) and [INSTALL.ru.md](INSTALL.ru.md).

The prompt makes the agent ask you first, check read-only before changes, make a backup, verify sha256 and the signature, show every command and wait for your yes before each change. It forbids accepting the terms for you, starting Auto unless you explicitly ask for it, changing unrelated network or firewall settings and bypassing any refusal.

Stay at the computer: type the router password only into the terminal prompt, answer the agent's questions, and press Accept on the page yourself; press Start yourself too, or explicitly ask the agent to start Auto.

[Installation guide](INSTALL.en.md)

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Install, upgrade, roll back or remove: step-by-step guide.
You want to install the program, upgrade it, go back to the previous version or remove it yourself, with commands you can copy. Reading it changes nothing.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="ai-lan-prompt"></a>
## Prompt for your AI agent: run the LAN helper

You do not want to run the LAN helper by hand: an AI agent that can run commands on your computer does the steps and asks you only for what it must not do itself.


Check the real client path yourself, or give this prompt to ChatGPT/Codex or Claude Code(Sonnet/Opus) with tools on a computer in this LAN. The helper is optional for prepared-MT3000 router-probed IPv4 Auto. A full switching trial is a separate operation.

The prompt forbids the agent to ask for or type your password or the word TEST, and to turn Auto on; it must get your explicit yes before the full trial and stop at the first error. Read it before you paste it; the text below is exactly what is copied.

```text
Help me use the Windows LAN witness for HomenS.AI Auto VPN on the specific router I identify. Do the available technical work with real tools; do not pretend a hosted chat is a client on my LAN.

PARAMETERS
Ask me (the owner) for these values first and verify each before use; never guess them and never run with an example value. Router address and port: the address of the router web page (usually 192.168.8.1; ask whether the computer is on the LAN cable - recommended). Cable interface index: the index of the cable adapter (Get-NetAdapter shows it). Mode: CheckOnly by default; SelfTest; ProbeOnly; the full client-confirmed trial only when I authorize it in this chat. Time and session-loss scope: ask only for a full trial. Helper source: the same selected/installed release, not an unrelated mutable script.

SCOPE
Prepared continuous MT3000 router-probed Auto does not require this LAN trial or a LAN certificate. This is an optional separate client witness. A full client-confirmed trial edits application trial settings and can switch router traffic; it must not compete with a running continuous session. First finish its normal Stop/recovery and verify the actual baseline.
Reuse an explicit full-trial authorization already given for this same scope; do not ask again for it. Otherwise prepare a concrete bounded test/undo and ask once before the full mode. The owner enters the password and TEST privately themselves; never type those confirmations for them or accept terms for them.
No computer NIC/DNS/routes/firewall changes, no disabling another VPN, no firmware/feed replacement or resetting budgets. Diagnose refusals rather than inventing a bypass.

1. Verify the intended device and management path, not just a responding private IP. Two adapters can reach different routers with the same address. Check the ordinary management route as well as the explicit cable path before any credential request. Current helpers refuse CLIENT-CONTROL-PATH-MISMATCH; an older release may lack that guard, so do not rely on the filename as proof. A browser loopback gateway is not the real LAN-witness address.
2. Check pwsh -v. PowerShell7 is required; if installation is within my already authorized setup scope, use the official package: winget install --id Microsoft.PowerShell --exact. Otherwise explain the missing dependency and the specific required action.
3. Download client-test.ps1 and start-lan-helper.ps1 from the verified application's own origin at /luci-static/resources/view/homensai-vpn/. Keep them together in one new private folder. Optional start-lan-helper.cmd requires both files. Preserve release/hash/source identity and inspect the script. Do not fetch from the other router merely because its private IP matches.
4. In that folder use: pwsh -NoProfile -File .\client-test.ps1 -SelfTest
For path prerequisites use: pwsh -NoProfile -File .\client-test.ps1 -Router http://192.168.8.1:8080/ -CableInterface 3 -CheckOnly
Replace the example address and index with the verified parameters before running. CheckOnly is not an Internet or switching test and asks for no password. The same check through the launcher: pwsh -NoProfile -File .\start-lan-helper.ps1 and choose mode 1 (check only) - it reads and changes nothing; report its result before anything else.
5. For actual bound DNS/HTTPS without starting Auto use: pwsh -NoProfile -File .\client-test.ps1 -Router http://192.168.8.1:8080/ -CableInterface 3 -ProbeOnly
Again substitute the real parameters. It measures that IPv4 client path, not every app/IPv6. It makes network requests but does not alter router settings.
6. Only for the separately authorized full trial, verify that prior Auto/recovery is complete and the client-trial platform/pair is ready. Run: pwsh -NoProfile -File .\start-lan-helper.ps1
Choose mode3 only after mode 1 passed, with a bounded deadline/window. Tell me first that I will be asked for the router password and the word TEST and must type both myself. The owner enters the private password and TEST. Management HTTP is not encrypted; use only the intended trusted LAN or HTTPS with a properly trusted certificate. Do not disable certificate validation. Never inspect, print, log or save their password, session, token or full configuration.
7. Wait for the actual final result. A queued Stop is not restoration. Exit0 applies to the selected mode; exit2 is refused/unverified/failure; exit3 means verified retained reserve, not a successful original-path return. Do not tell the owner that continuous Auto is ready merely because CheckOnly or a separate trial ended. Starting continuous Auto is its own requested outcome with current readiness.
8. Report source/version, selected mode/path, exact diagnostic codes, final Auto/channel and verified/unverified areas. Keep original failed attempts, redact addresses/private transaction data from shared output, and save the stopping point. Do not turn recipes, short probes or SelfTest into physical LAN/IPv6/day-long/external-model certification.

```


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Prompt for your AI agent: run the LAN helper.
You do not want to run the LAN helper by hand: an AI agent that can run commands on your computer does the steps and asks you only for what it must not do itself.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="probe-boost"></a>
## Probe level and automatic boost: how it works

You want to know exactly when the router checks more often and when it returns to the chosen level.

Probe level 1-5 sets two cadences. Channel health check (is internet working through the VPN): level 1 every 60 s, 2 every 30 s, 3 every 20 s, 4 every 15 s, 5 every 10 s. Three-site response measurement: 300, 120, 60, 45 and 30 s. The probe level is set in Settings → Router load (Console: Auto tab). The ping has its own interval in Router load → How response is measured: once a minute by default, from every 10 s to every 5 min. With the "Previous rule" detector a failure is confirmed after 3 failed health checks in a row, so level 1 confirms in about 3 minutes and level 5 in about 30 s. With the default HMM detector Auto decides by a probability model instead (about 25 s into a long outage); the probe level still sets how often the model receives new evidence.

Automatic boost starts when Auto is running and watching (OBSERVING, COMMITTED or working on the reserve) and the primary or reserve channel fails one health check. From that moment the router checks every 10 s and measures the three-site response every 30 s, whatever level you chose (the ping keeps its own interval). Nothing is switched by the boost itself: it only makes the checks frequent so that a real failure is confirmed in about 30 s.

An episode lasts 10 minutes from the last failed check, but never longer than 20 minutes in total. It ends earlier in effect when its job is done: after Auto switched the channel, or after the failure was confirmed by the detector, further failures no longer extend it.

When the episode ends, the router returns to your level and writes the result to the decision log: switched (Auto changed the channel), failure-confirmed (the channel really failed), false-alarm (one check failed, then the channel worked) or disabled (you turned the boost off). Then there is a 10-minute rest: no new episode starts, and the same channel cannot start one again until it has passed a check. A channel that stays down therefore cannot keep the router at the fast cadence forever.

The decision log lists every level change and every episode: time, level, what happened, which channel and its error code. Open it with the link «Decision log: levels and boost» in Router load → How response is measured, or in the Console on the Log tab. The Router load summary shows the chosen level and «· boost on» when the boost is enabled.

If the router refuses a level change (for example while a switch is running), the settings are not saved and a window shows the code; press Save again after the switch. A manual channel switch does not turn Auto off: Auto keeps watching the channel you chose, so the boost works the same way after a manual switch.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Probe level and automatic boost: how it works.
You want to know exactly when the router checks more often and when it returns to the chosen level.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="response-measurement"></a>
## How the response is measured

You want to know what the response numbers mean and why the reserve is slower.

The method is chosen in Settings → Router load → How response is measured (Console: Auto tab → Router load). Default: ping (ICMP echo to 1.1.1.1, or 8.8.8.8 / 9.9.9.9) through each tunnel: small numbers, almost no router load, best for comparing the channels. Alternative: three websites. The router itself measures through each VPN tunnel, not your computer. Three websites are opened fresh: Google, Cloudflare and Wikipedia. Each time includes the DNS lookup, the TCP connection, the TLS encryption handshake and the complete HTTP headers.

The response shown is the average of the three sites and appears only when all three answered (3/3). A partial result is shown as coverage without an average, so a slow site that timed out cannot make the number look better.

Opening a site needs 5-7 round trips, so the response is several times the ping. Example from the MT3000: WireGuard ping 53 ms gives about 430 ms; OpenVPN over TCP ping 241 ms gives about 2.4 s, because TCP inside TCP waits and resends on any loss and OpenVPN costs more router CPU.

How often: the ping has its own setting, Ping interval, in the same place (Router load → How response is measured): from every 10 s to every 5 min, once a minute by default. More frequent pings give fresher numbers but cost the router a little more CPU and traffic. The ping is sent during a channel check, so it is never more frequent than the checks of the probe level. The three websites follow the probe level in Router load (every 30 s at level 5, every 5 min at level 1, every 30 s during automatic boost). Each channel card shows the last value in ms and how long ago the channel was checked, for example 42 ms, checked 12 s ago; a dash means the router has no value for that channel yet. An old ping is only old: it never means the VPN is down. The response is information only: Auto decides on DNS and HTTPS health checks, not on the response time.

The delay chart and the statistics follow the method you chose; the ping history is kept separately. The option "Measure all methods (comparison)" makes every check also ping the other DNS addresses and open the three websites; the router collects these extra values for comparison, while the page shows the chosen method. Switching still uses only the chosen method.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: How the response is measured.
You want to know what the response numbers mean and why the reserve is slower.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="auto-two-channels"></a>
## How two-channel Auto works

You want to know what Auto does after you turn its switch on and what the router checks.

Auto starts the saved primary and reserve, checks IPv4 DNS/HTTPS, switches after repeated failures and returns after stable recovery according to your settings. The Auto switch is on «Home» in the Simple view and in the top strip of the Console view; you can turn Auto off during startup too. Auto that you turned on comes back by itself after a reboot or power cut, with every start check; turning it off cancels that.

About these checks: two selected VPN channels; the router checks them itself through each tunnel (router probes: the internet of an outside LAN computer is not independently verified by this mode). How often is set by the probe level in Settings → Router load, Console: Auto tab (every 60 s at level 1 down to every 10 s at level 5); a failure is judged by the detector (by default a probability model; "3 failed checks in a row" only in the Previous rule mode).

Lamp colours are the same in both views (Simple and Console). A channel lamp: green — the channel works (the chip "Traffic here" marks the one carrying your traffic, "Standing by" the other); yellow — it is being checked or a switch is under way; red — it does not respond or its tunnel is off (with the code); grey — no fresh data from the router. The big lamp next to the status line shows only the internet: green — Auto is on and there is internet, through the primary or the reserve (on the reserve the status says "Works via the reserve": there is no spare channel until the primary is back); yellow — a switch or a check is under way, or Auto is handling a failed channel (at most 60 s); red — there is no internet (both channels fail, the router itself sees no internet, the channel carrying traffic fails while Auto is off, or it still fails 60 s later; red wins even while Auto is off); grey ○ — you turned Auto off: "Auto is off, internet via the primary" (or "via the reserve"), nothing switches by itself until you turn Auto on again; grey ⚠ — Auto is on but not working: "Auto is not working: blocked" (or "recovery needed", "stopped on the reserve", "waiting for over 3 min"), internet via the primary or the reserve; the internet works, but nothing switches if a channel fails, and the line names the reason and the code (if the channel carrying traffic fails at that moment the lamp is red at once); grey ? — no fresh data. The Auto switch is a separate indicator: green — Auto is on; red — manual mode, Auto is off (○), or "Auto stopped: recovery needed" (⚠); yellow — Auto is starting or paused for a speed test (the big lamp stays green: the internet works during the test); grey — no fresh data (?). It says its state in words; when Auto is stopped, the line under it names the reason (HELD, BLOCKED) and the code. After you turn Auto off it says "Auto is off" even while the router notes what the next Start would wait for (for example RESERVE-NOT-CONNECTED, shown in the line). A short re-check right before a switch (PAIR-READINESS-CHANGED, usually a few seconds) shows as "Updating data", not as a failure; if it lasts more than 3 minutes both lamps turn grey ⚠ "Auto is not working: waiting for over 3 min" with that code. Both indicators are also in the header of every page: the "Internet" and "Auto" lamps. "Switch here" appears only on the card of the channel that does not carry traffic.

No internet? Open the Help topic "I have no internet" for the recovery steps (Simple view: "? Help" in the top menu; Console: System tab → Help, codes, training).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: How two-channel Auto works.
You want to know what Auto does after you turn its switch on and what the router checks.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="auto-return-after-power-on"></a>
## Internet is back after power-on but Auto takes ~3 minutes: why

You switched the router on after a power cut or a reboot, the devices already have internet, but the Auto line still says that Auto is returning.

This time is the start of the GL.iNet firmware itself, not the work of our program. After power-on GL reloads its firewall, DNS and route policy several times, and the router cannot hand the routes to Auto until GL has finished.

You are not left without internet meanwhile: our product gives the devices internet from about 72 s after power-on through its own temporary path via WireGuard.

Auto takes over only after GL has finished and the routes are verified. If it took over earlier, GL would overwrite the routes of Auto.

Stages, in seconds after power-on (measured on the MT3000 stand, P1 cycle of 18.11):

0–62 s: the router boots; our program starts at about 62 s.

64 s: the product starts both tunnels.

72 s: the product's temporary path through WireGuard is up: the devices have internet.

76–134 s: Auto waits for GL.iNet's own start (GL rebuilds its firewall, DNS and route policy).

162–169 s: GL restarted its DNS and built its route policy; the product verified it.

176 s: the temporary path is removed; GL and Auto carry the traffic.

about 185–250 s: Auto checks both channels, then shows that it works.

The line under the Auto button shows the countdown: "Auto is returning: ~N s" and the current stage. The estimate is the median of the last 10 boots that this router measured itself (200 s until there are measurements). Past it the line says "longer than usual" and never a negative number.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Internet is back after power-on but Auto takes ~3 minutes: why.
You switched the router on after a power cut or a reboot, the devices already have internet, but the Auto line still says that Auto is returning.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="planner-wait"></a>
## Why Auto waits before switching

You want to understand why a single failed check does not immediately switch the channel.

The planner compares consecutive failed checks of the channel in use with consecutive successful checks of the other channel. The configured thresholds help avoid switching because of a brief interruption.

A green observation describes a successful check or an unmet failure threshold. It is not a separate confirmation that Auto is ready or that a route change is allowed.

Faster detection is your choice: Settings → For experts → Detector and sensors → «Fast verdict from the tunnel counters» (off by default). With it the full check starts at the first unanswered echo of the primary, and Auto leaves only when all of these hold at once: echoes to two targets unanswered, the tunnel's kernel counter shows nothing received for the set silence (3 s by default) while it sends, the full check (DNS + 3 sites) failed, and the reserve answers. Detection then takes about 6–9 s instead of 20–30 s; a blackout shorter than the silence time is still ridden out. The decision is logged as DATAPLANE-SILENT (VPN-MON-078).

Auto also considers fresh observations, the selected VPN pair, controller state and the configured return policy. A recommendation alone does not switch traffic.

The current Auto state and the channel carrying traffic are on Home (Simple view) or the Channels tab (Console). The sequence of decisions and their reasons is in Events and reasons on Home, the Log tab of the Console, and the live log (Settings → System and diagnostics → Live log; Console: Log → Live log). If observations are stale, press Check now; it refreshes checks without choosing a channel for you.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Why Auto waits before switching.
You want to understand why a single failed check does not immediately switch the channel.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="auto-stop"></a>
## What Stop does

You want to turn Auto off, or Auto is off and you are not sure the VPN still works.

Stop turns only the automation off (Option A, 07.11.2026). The route goes back to the primary order, the LAN guard is removed and the tunnel that carries the traffic stays up. A tunnel you had turned on in GL before Auto stays as it is; only a second tunnel you had turned off in GL goes down again, and never the last one still up.

After Stop the status says “Auto is off — VPN keeps working through …”. From now on GL manages the tunnels. After a power cut a kept tunnel comes back only if its autostart was on before Auto; Auto itself stays off until you press Start.

If the status shows “No working VPN tunnel” (TUNNEL-DISCONNECTED) while Auto is off, the Kill Switch keeps the devices without internet. Press Start, or turn a tunnel on in GL. Do not disable the Kill Switch to get around it.

A restart of the application while Auto runs (a crash or a service restart, not a Stop) ends the old session by the same rule since 08.11.2026: the tunnel that carries the traffic stays up. If you had started Auto yourself and both tunnels are up, both stay and the monitor starts Auto again with them, so no tunnel is rebuilt and Auto does not wait minutes for GL to settle; without that start within 10 minutes, or after your Stop, the Stop rule above applies.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: What Stop does.
You want to turn Auto off, or Auto is off and you are not sure the VPN still works.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="no-internet"></a>
## I have no internet

Devices on your network cannot open sites after Auto ran or after you changed VPN settings.

Keep a working way to reach the router, such as the LAN cable and a phone with mobile data. Confirm that the page belongs to the intended router.

If «Own VPN» is on (the switch shows «Own VPN»): a red «Internet» lamp with VPN-OWN-055 (005-015-055) means no server of either pair tunnel answers, and VPN-OWN-194 (005-015-194) means every server of the held country was tried; in both cases the network waits without internet on purpose - the kill switch holds it, traffic never goes outside the VPN. First use the page: «Give control back to GL» (GL runs VPN again with its own settings) or, while the return holds the block, «Remove the block». Without the page, over SSH: «restore» gives control back to GL, «hold-release» removes the block of a return (the network then goes as GL is set up - possibly outside the VPN). homensai-vpn-emergency does not manage «Own VPN».

```text
lua /usr/lib/homensai-ov/lua/ov_main.lua --conf /etc/homensai-ov --ram /var/run/homensai-ov restore
lua /usr/lib/homensai-ov/lua/ov_main.lua --conf /etc/homensai-ov --ram /var/run/homensai-ov hold-release
```

On Home (Console: Channels tab) check which channel carries traffic and whether both channel cards have fresh results. A working reserve is a normal state. Select another channel only when its readiness is confirmed; do not return to a failed primary just because it is called primary.

Read the local emergency summary over SSH. Keep it private until you remove addresses, policy identifiers and private transaction data.

```text
homensai-vpn-emergency show
```

Steps from here on are for the «GL» mode with Auto only (with «Own VPN» on use the step above). If managed recovery is stuck, stop the application services. This can restore the managed policy/interface baseline and disable the saved Auto flag; it is not a read-only command. Pending application edits must be resolved separately.

```text
homensai-vpn-emergency stop-auto
```

After services have stopped, remove only a verified application-owned traffic guard if it remains. Never delete vendor firewall tables or disable Kill Switch. Verify the resulting route and client Internet.

```text
homensai-vpn-emergency remove-guard
```

If needed, inspect the stock VPN Dashboard. Choose a known working configuration deliberately; do not reorder unrelated rules or import new keys as an emergency shortcut.

A router reboot is a last recovery step when you still control the device. It interrupts connectivity and does not repair a bad VPN configuration. Auto that you turned on comes back by itself after the reboot, with every start check; if you turned Auto off, it stays off.

Once connectivity is restored, start the application services and confirm fresh monitoring. This command alone does not confirm Internet or start continuous Auto.

```text
homensai-vpn-emergency start
```

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: I have no internet.
Devices on your network cannot open sites after Auto ran or after you changed VPN settings.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="ssh"></a>
## How to connect by SSH

You need a command line on the router for the steps in this Help.

Use the real LAN address of the intended router. The address in the examples is a factory default, not an instruction to change your computer or router addresses.

Open a terminal. Windows may provide OpenSSH Client; otherwise use your installed SSH client. Replace the example address with the verified router address.

```text
ssh root@192.168.8.1
```

If Git for Windows supplies your SSH client, its usual executable path is shown below. Use the actual path installed on your computer.

```text
& "C:\Program Files\Git\usr\bin\ssh.exe" root@192.168.8.1
```

At the first connection compare the host-key fingerprint with trusted router information before accepting it. If a saved key changes, stop and establish the device identity; do not disable host-key verification.

Enter the router root password only in the local hidden prompt, or use the already authorized SSH key. Do not paste credentials into chat or command text. The shell prompt can contain your router hostname.

If two adapters lead to different devices with the same private address, resolve which path reaches the target before logging in. The address-conflict topic explains this case.

Leave the SSH shell when finished.

```text
exit
```

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: How to connect by SSH.
You need a command line on the router for the steps in this Help.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="reserve"></a>
## The router stays on the reserve VPN

The reserve carries traffic, you want to return, or turning Auto off left the router on the reserve.

Check both channel cards on Home (Console: Channels tab): which one shows "Traffic here" and whether both have fresh checks. Being on reserve does not by itself mean an error.

For an intentional return, press "Switch here" on the Primary card when the primary is confirmed working and the button is available. A manual switch never turns Auto off: Auto keeps watching the channel you chose and moves traffic to the other one if it fails (there is no separate Resume Auto button). If turning Auto off left the router on the reserve, use the same "Switch here" on the Primary card and verify its actual result.

Automatic return depends on the saved return policy and fresh primary health. The hold-reserve preference keeps a WORKING reserve: it does not return merely because primary probes succeed. If the pinned reserve itself fails (the failure detector and a fresh router probe both say so) while the primary is healthy, Auto rescues the traffic to the primary after the short rescue stability (rescue_stable, default 10 s) under any return policy; an unknown reserve check keeps the hold. After an Auto restart or a package upgrade Auto returns to the primary when it is healthy.

If neither channel works or a recovery command is refused, read its code and use No internet. Do not change stock VPN profiles while Auto owns a transition.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: The router stays on the reserve VPN.
The reserve carries traffic, you want to return, or turning Auto off left the router on the reserve.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="return-policy"></a>
## Return policy: which channel Auto keeps

You want to choose whether Auto stays on the working channel, returns to the primary, or prefers one channel.

Open Settings, section "How fast to switch", block "Return policy". Choose one of three options and press Save. Saving needs Auto off (the page offers to stop it) and never starts Auto by itself.

1. Hold the working channel (default). Internet at once and without needless switching: Auto stays on the channel that works. It moves to the other channel only if the current one stops working. Switch time: only on a failure, within seconds.

2. Return to the primary when it is stable. When running on the reserve, Auto returns to the primary once it has worked without failures for the guard time. After frequent failures the time grows, so it does not jump back and forth. Time: usually 2.5–3 min, up to ~11 min after frequent failures (an estimate, to be refined by measurement).

3. Priority channel — as fast as possible. Choose the priority channel (primary or reserve); the choice is active only for this option. Auto moves to the chosen channel as soon as it is healthy (a short check of ~10 s), even if the current one works. At most 3 switches per 15 minutes, then a pause. Time: ~15–40 s (an estimate).

In any mode: if the current channel stops working, Auto first tries every live server inside that channel (setting «A failed server: first all servers of the channel», on by default) and moves to the other protocol only when no live server is left (see «Switching the server inside a channel»). The same under «Hold the working channel» when the reserve you stand on stops working, even if its server has just been changed and GL has not rebuilt the reserve yet (the identity of the reserve is unknown): the servers of its channel are walked first, and when none is live while the primary channel is healthy and verified, Auto returns to the primary. A reserve that works is not left by this mode.

A router without an explicit setting behaves as "Hold the working channel" after the update to 2.1.0-alpha12-38. A choice you saved earlier is kept.

Journal codes of this setting: PRIORITY-CHANNEL-HEALTHY — Auto moved to the priority channel because it is healthy. PRIORITY-CHANNEL-LIMIT — a pause: 3 switches within 15 minutes were used. BOOT-CARRY-PRIMARY-KEPT — after power came back Auto kept the internet on the working primary channel instead of leaving for the reserve recorded in an old journal.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Return policy: which channel Auto keeps.
You want to choose whether Auto stays on the working channel, returns to the primary, or prefers one channel.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="auto-refuses"></a>
## The Auto button refuses to start

Turning the Auto switch on shows a message with a code.

Open Router readiness (Settings → System and diagnostics; Console: System tab) and read the Auto status line on Home or in the Console strip. Press the code in the message: its explanation names the exact refused condition. A green dry-run forecast is not a separate permission to start.

Verify the actual model, firmware and saved pair. Model selection does not enable unsupported firmware or turn two profiles of one tunnel into two channels.

Use the persistent-preparation help for acceleration, IPv6, stock workers and routing policy. Inspect before changing anything; one checkbox alone is not evidence that preparation is complete.

Prepared MT3000 router-probed IPv4 Auto uses fresh router evidence without a LAN certificate. A separate client-confirmed trial requires its own LAN helper and certificate. Keep these modes distinct.

Wait for current observations after changing profiles. Turning the switch on again and again does not repair an identity, worker or policy mismatch. The Auto switch remains available to turn Auto off or cancel startup.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: The Auto button refuses to start.
Turning the Auto switch on shows a message with a code.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="helper-what"></a>
## What is the LAN helper and how do I start it

You want independent client evidence or a separate bounded LAN-confirmed trial.

The Windows PowerShell helper runs on a separate computer. SelfTest is offline; CheckOnly checks path prerequisites; ProbeOnly sends real bound DNS/HTTPS probes without starting Auto. The full trial changes application trial settings and may switch router traffic.

PowerShell 7 is required. Install the stable Microsoft package if it is missing; this is a computer software installation, not a router command.

```text
winget install --id Microsoft.PowerShell --exact
```

Download client-test.ps1 and start-lan-helper.ps1 into one folder: Settings → System and diagnostics → "Download LAN helper" and the launcher link next to it (Console: System tab → Help, codes, training). The optional start-lan-helper.cmd shortcut needs both of those files.

Run the launcher from that folder and enter the real private router address and the verified cable adapter number. A loopback browser gateway is not a LAN-witness target.

```text
pwsh -NoProfile -File .\start-lan-helper.ps1
```

Start with mode 1. It does not authenticate or change router/network settings and does not prove Internet health. For real DNS/HTTPS without a switching trial use ProbeOnly explicitly.

Choose mode 3 only for an authorized bounded client-confirmed trial. Enter credentials privately and type TEST yourself. Read the final restoration result; queued Stop is not proof that the original client path returned. Finish any continuous Auto session and verify its normal Stop/recovery before starting this separate trial.

The helper does not add/remove routes, change DNS/NIC settings or disable another VPN. A conflicting control route is refused before credentials or a session are sent.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: What is the LAN helper and how do I start it.
You want independent client evidence or a separate bounded LAN-confirmed trial.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="helper"></a>
## The LAN helper fails

client-test.ps1 stops with a code before or during the trial.

Use the real router address and your cable adapter number in this prerequisite check; the example values are not universal.

```text
pwsh -NoProfile -File .\client-test.ps1 -Router http://192.168.8.1:8080/ -CableInterface 3 -CheckOnly
```

Inspect adapter names and addresses without changing them. The cable must reach the intended router rather than another device using the same private subnet.

```text
Get-NetAdapter | Select-Object InterfaceIndex,Name,Status
```

CLIENT-CONTROL-PATH-MISMATCH means the normal management route differs from the selected witness interface. Stop before logging in; establish an unambiguous management path. Do not change computer routing automatically.

CLIENT-CABLE-HTTPS-FAILED or error 10051 can indicate a missing usable route on the selected cable. Inspect IPv4 interface properties; this read-only command does not repair them.

```text
Get-NetIPInterface -AddressFamily IPv4 | Select-Object InterfaceIndex,InterfaceAlias,ConnectionState,IgnoreDefaultRoutes
```

The current helper never creates temporary probe routes. If an old version left routes, identify their owner and a specific approved cleanup; do not delete unrelated routes.

```text
Get-NetRoute -DestinationPrefix 1.1.1.1/32,1.0.0.1/32
```

A computer VPN or DNS protection can conflict with the selected client path. Diagnose ownership first; the helper does not stop those programs. CheckOnly, ProbeOnly and a full trial have different scopes.

Exit 0 is successful completion for the selected mode, not proof of all networks. Exit 2 is refusal/unverified/failure; exit 3 means a verified retained reserve rather than successful original-path restoration.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: The LAN helper fails.
client-test.ps1 stops with a code before or during the trial.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="stale"></a>
## The page is old, empty or says the monitor is not running

After an update, the page looks old, shows errors, or the status is stale.

Press Ctrl+F5 to reload without cache, then sign out of LuCI and sign in again (new permissions after an update).

Check the Monitoring service lamp (Settings → System and diagnostics; Console: System tab). If it offers "Restore monitoring", press it; if the monitor services stay stopped, start those services over SSH and wait for a fresh timestamp; this is separate from turning Auto on.

```text
homensai-vpn-emergency start
```

If an update left RPC registration stale, reload rpcd deliberately and sign in again. This restarts the router RPC service and may interrupt management sessions; it is not a read-only inspection.

```text
/etc/init.d/rpcd reload
```

Check that exactly one monitor is running:

```text
ps w | grep homensai-vpn
```

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: The page is old, empty or says the monitor is not running.
After an update, the page looks old, shows errors, or the status is stale.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="outside-change"></a>
## I changed VPN rules in the GL.iNet panel and Auto stopped

The page says the VPN rules were changed by someone else.

Auto refuses to compete with an external policy/profile edit. Read the actual controller phase and cleanup result; do not assume that every refused operation already restored Internet.

Check the current selected pair and the stock VPN configuration. If you intend to edit stock profiles, turn Auto off and wait for the managed recovery first.

Wait for fresh consistent identities and readiness. Prepared continuous-pair mode can then be started explicitly; a legacy client-confirmed mode needs a new matching trial/certificate after a relevant edit.

Keep failed attempts and unrelated edits. Do not forge a confirmation, erase the journal or remove a foreign firewall table to make a status green.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: I changed VPN rules in the GL.iNet panel and Auto stopped.
The page says the VPN rules were changed by someone else.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="writer-stuck"></a>
## Red bar: a policy writer did not confirm its end (WRITER-UNRESOLVED-ALARM)

The Overview shows a red bar with WRITER-UNRESOLVED-ALARM and the button "Clear the stuck writer record", or Telegram sent the same notice.

What happened: Auto writes every command that changes the switching policy (uci, rtp2) on flash before it starts and removes that record once the command's end is confirmed. If the end cannot be confirmed, recovery waits and changes nothing (WRITER-UNRESOLVED), so a late write can never land after a restore. Normally the wait lasts seconds. After 5 minutes in the same boot, or when the record cannot be read back, the page shows the red bar and Telegram (if on) gets one notice.

Safest fix: reboot the router. No writer survives a reboot, so the record of the old boot is dropped by itself and recovery continues.

Without a reboot: check over SSH that no such command runs: ps | grep -e uci -e rtp2. If nothing but the grep itself is listed, press "Clear the stuck writer record" on the Overview and confirm. The router checks the recorded process once more and refuses with WRITER-STILL-RUNNING while it is alive. After the clear it writes WRITER-CLEARED-BY-OWNER to the system log and recovery resumes by itself.

Do not delete /etc/homensai-vpn/writer-pending.json by hand while a uci or rtp2 command still runs: its late write could undo the restored settings.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Red bar: a policy writer did not confirm its end (WRITER-UNRESOLVED-ALARM).
The Overview shows a red bar with WRITER-UNRESOLVED-ALARM and the button "Clear the stuck writer record", or Telegram sent the same notice.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="restore-as-it-was"></a>
## Restore as it was: the router settings from before the installation

You want the router settings exactly as they were right before this program was installed (or upgraded), for example after a wrong change of network settings.

What it uses: before every installation the installer keeps a copy of the router settings ON the router (/root/homensai-preinstall, the last 2 copies, with a .sha256 checksum since alpha12), and the one-command install also keeps an encrypted copy on your computer.

Open Settings → System and diagnostics and press "Restore as it was…". The panel shows which copy will be used (date, size) and its check: the checksum matches the saved one (or, for an older copy, the gzip stream is whole) and the archive holds etc/config/. A missing or damaged copy is refused with PREINSTALL-RESTORE-NO-COPY or PREINSTALL-RESTORE-COPY-DAMAGED; nothing is changed.

Read the warning and confirm: ALL current router settings (network, Wi-Fi, VPN, passwords) are replaced by that copy and every change made since then is lost; Auto is stopped with your Stop and does not start by itself afterwards; the router reboots and the page reloads in 1-3 minutes. The program itself stays installed: for a router exactly as before, remove the program first.

The router refuses while a package operation runs (PREINSTALL-RESTORE-MAINTENANCE), while a policy writer is recorded (PREINSTALL-RESTORE-WRITER-PENDING), while a restore already runs, or when another copy or another checksum than the one you confirmed is found (PREINSTALL-RESTORE-COPY-CHANGED). Since alpha12-25 the checked bytes of the confirmed copy are set aside, so exactly that copy is restored; while the restore runs, package installation/removal (LIFECYCLE-RESTORE-IN-PROGRESS), Start, manual switching and the tests are refused, Stop always works. A record of every phase is kept next to the copies: a failure before sysupgrade -r means nothing was replaced (PREINSTALL-RESTORE-FAILED); a failure during it means settings may be partly replaced (PREINSTALL-RESTORE-POSSIBLY-PARTIAL); a failed reboot after a successful restore is PREINSTALL-RESTORE-REBOOT-FAILED (reboot by hand; Start waits for it: PREINSTALL-RESTORE-REBOOT-REQUIRED). Nothing is repeated automatically: the next restore after such a state asks for your confirmation (PREINSTALL-RESTORE-RECONCILE-REQUIRED). The journal /root/homensai-preinstall/restore-journal.log and the system log keep every code; Telegram (if on) gets one notice.

Without the page (the same restore by hand over SSH; use the exact file name). The page checks this for you, by hand do it yourself first: switch Auto off with its power button (or «Own VPN» back to GL), make sure no installation or update is running, and check the copy against its checksum (copies before alpha12 have no .sha256: then check at least that tar lists the files). Only then restore:

```text
cd /root/homensai-preinstall && ls -l && sha256sum backup-DATE.tar.gz && cat backup-DATE.tar.gz.sha256 && tar -tzf backup-DATE.tar.gz
```

The two sums above must be identical (the .sha256 file may hold the bare sum or the sum with the file name); a different sum - stop, the copy was changed or damaged. If they match and tar listed etc/config/:

```text
sysupgrade -r /root/homensai-preinstall/backup-DATE.tar.gz && reboot
```

No router copy or a damaged one: use the encrypted copy on your computer (install guide section 12: decrypt it yourself, copy it to the router, restore it the same way).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Restore as it was: the router settings from before the installation.
You want the router settings exactly as they were right before this program was installed (or upgraded), for example after a wrong change of network settings.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="lanes"></a>
## Lanes: several GL tunnels with different purposes (view, advice, Auto for the chosen lanes)

Your GL panel has more VPN tunnels than the primary and reserve of the pair, for example one only for a bank's addresses, one only for the TV, one for a guest VLAN, and you want to see how the program groups them.

Replace a lane server that fails its checks (setting, on by default; Settings, Channels, and the top of the Lanes window): when a lane's own check (DNS and HTTPS through its tunnel) fails twice in a row on its current server, Auto puts another live server from the same GL tunnel list into that tunnel (same protocol; same country first; a Stable lane only the same country; another host than the dead one) and checks it without holding up the pair. The same is done for the standby protocol of the lane that does not carry the traffic now (for example the OpenVPN member of a lane carried by WireGuard): if its check fails or it sends but receives nothing (TUNNEL-DATA-SILENT), Auto changes the server inside ITS own tunnel by the same rules without touching the carrying protocol or the pair; if the carrying protocol has failed too, it is repaired first. Not working within 60 s (WireGuard: no handshake within 20 s) - the previous server comes back and the failed one is skipped for 30 min; three failures within an hour stop the replacements for 1 h. Order (the golden rule): FIRST every server of the same tunnel in turn, ONLY THEN another protocol or channel. Which server is next is set by the setting «Order of servers when one fails» (server_order; Settings, the Detector group, next to «A failed server: first all servers of the channel»): «fastest» (default) - the next LIVE server with the lowest latency; «by the GL list» - the server AFTER the failed one in the GL list (No.1, No.2, No.3 ...), wrapping round at the end, latency never changes the order. The setting works the same in the repair of a lane, in the lanes of Auto for lanes (with «by the GL list» their own latency advice is not used when a server fails) and in the pair (primary and reserve). With «by the GL list» Auto does not re-sort the GL list of the tunnels by latency. The «alive» mark of a WireGuard candidate is the answer to a ping, not a handshake (on the stand all 10 servers of a lane were «alive» while 5 of 7 gave no handshake in a direct test), so it does NOT replace the probe: every WireGuard server is probed with a test handshake before the move (a separate temporary interface without routes, the lane traffic is not touched; no answer - the server is rejected and the next one is taken); only a server with a confirmed handshake not older than 3 min is applied without a probe; the order of the walk does not depend on «alive» (with «fastest» live ones go before unchecked ones, with «by the GL list» the list order); a known-dead one, a rejected one and a server of the same host are skipped. A failed server does not delay the next one. When no live or unchecked server is left the lane shows the code SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059: no live server in the channel), writes one line to the log per episode, and waits; the jump to protocol 2 happens only for a lane in «Auto for lanes» and only if its character allows it (Stable: the same country only). OpenVPN has no probe session (the provider limits sessions). A stale number in lanes_auto (no such lane any more) is ignored and shown with the code LANE-AUTO-NOT-FOUND. At most 4 changes per hour per tunnel apply only to a lane's change to a better server; the repair of a FAILED lane walks through every server of the channel with no limit, as GL does. It does not need Auto for lanes (lanes_auto) or the best-server switch; the primary/reserve channels that carry all traffic are never touched. While a lane is being repaired (GL restarts its tunnel, the GL worker is busy) the pair status stays «Observing» (log line PAIR-VERIFY-GAP) for up to 60 s and does not flash «Blocked»; a real block for another reason is shown at once. A process rule of GL that goes through the same tunnel changes its exit with the lane. Codes: LANE-SERVER-REPAIR, LANE-SERVER-REPAIR-FAILED, LANE-SERVER-REPAIR-EXHAUSTED, LANE-SERVER-REPAIR-OFF, WG-SERVER-NO-HANDSHAKE. Two more switches in Settings → Channels (saved at once): «Re-bind a lane when GL renumbers its rule» (lanes_rebind, on by default) and «Reboot when the router freezes» (net_freeze_reboot, off by default; it reboots the router about 70 s after a kernel freeze, and after a kernel memory leak: the unreclaimable kernel memory SUnreclaim at 90 MB or more for 30 s, or up 20 MB within a minute and at 65 MB or more for 20 s, or at 65 MB or more while MemAvailable is under 40 MB for 30 s, or simply at 70 MB or more for 60 s (the marks follow the setting net_freeze_kmem_su_mb; on the GL-MT6000 measure the normal value first). Besides the monitor, this switch starts a tiny independent guard in plain ash (homensai-vpn-kmemwatch) that survives an OOM kill of the monitor: never in the first 300 s after the boot, not more often than once in 10 min and at most 4 per hour (a reboot held by that limit is logged once as NET-FREEZE-KMEM-ASH-RATE-LIMITED); an ordinary lack of memory without that growth never reboots. Codes NET-FREEZE-KMEM-REBOOT, NET-FREEZE-KMEM-ASH-REBOOT and NET-FREEZE-KMEM-ASH-RATE-LIMITED, evidence in the folders net-kmem-evidence and net-kmem-ash-evidence).

Open the Console view, tab Servers, and press "Lanes". The window shows and advises (lanes, mode 1, steps 1 and 2); with the expert setting below Auto also manages ONE extra lane (step 3).

How the ladders are built: the router reads every GL tunnel (its routing rule, its server list and the provider) at its server check, at most every 10 minutes. Tunnels whose routing rule is the same form one lane; WireGuard is protocol 1, OpenVPN protocol 2; the servers of each protocol are listed by the measured ping (answering first). The lane number is the GL tunnel number, never a name.

The rule is shown in words only (all traffic / only addresses and domains / only devices / only a VLAN, with the count). The addresses, domains and devices themselves stay on the router and are never shown or sent. The program never changes the filter of a routing rule (which addresses, devices or VLAN it takes).

The lane of today's pair is marked "managed by Auto (pair)": Auto works exactly as before. Every other lane is "observe only" unless it is the one extra lane chosen below. With the expert setting "Lanes" off (option lanes, the default) nothing is switched in any extra lane and the pair is exactly as before.

Statistics by step of the ladder: availability of each server and protocol (observed up time of the stored days), server changes, and for the pair's lane the switches of 7 days (server / protocol), the minutes without VPN and on the reserve in 24 hours and the errors by level (server / protocol / whole lane). The numbers come from the same history the other pages use; a dash means no observed data.

Advice of each lane, with a plain reason. Server: "move to server X" by the same rule as the best server pick - the current server does not answer, was not measured or is not in the GL list, or X is at least 20 % faster. Protocol: "protocol 1 looks blocked" when none of its servers answers and at least 2 did not answer while protocol 2 works (typical of a provider blocking the protocol), or "protocol 1 is failing now" with fewer measurements. Whole lane: every protocol fails and no server answers - most likely no internet (WAN): change nothing, wait. Server answers come from the server check, so with "Pick the best server" off there is no server advice. Nothing is done: for the pair's lane Auto decides by itself as before.

Auto for the extra lanes you choose (expert): set option lanes '1' and option lanes_auto '<lane number> <lane number> ...' (up to 8; the GL tunnel number of protocol 1 of each lane), and if you wish option lanes_character '<lane>:stable <lane>:fast ...' (absent = normal; the setup_response call of the page API takes lanes, lanes_auto and lanes_character). Characters are combinations of the existing rules: stable (bank, government services) keeps the exit country - a server only of the same country, a protocol jump only when the other protocol's server is in the same country (the country is the location text before its first comma), a failure confirmed twice, a return after 15 minutes; normal as before (return after 5 minutes); fast (video, games) also leaves a working server for one at least 20 % faster and returns after 2 minutes. Only one lane changes at a time: stable lanes first, then normal, then fast; the others wait their turn. While Auto runs, the dispatcher decides for that lane: change the server inside the same tunnel first, jump to protocol 2 when none of the protocol 1 servers answers, return after 5 stable minutes; it waits while the pair or the GL firmware is switching, while the shared budget (3 switches per 15 minutes, pair included) is used up, and does nothing when every lane is down (that is the internet). A lane whose tunnel has no GL kill switch is never managed. The decision is applied by Auto itself inside its own lock, only while the pair rests, one change at a time: a jump or a return changes only the order of the two rules of that lane and turns its protocol 2 rule on, never their filter; a backup is saved first, the lane is checked through its tunnel (DNS and HTTPS, at most 60 s), and any failure, timeout, crash or power cut puts everything back exactly as before. The pair does not see the change as an outside edit. Your own commands come first: Stop (or Start, a manual selection, a fault test) pressed during the check interrupts it at once, the change is put back within a few seconds and then your command runs. If the lane tunnel is not in the profile list of Auto, the change is refused with PAIR-LANE-PROFILE-UNKNOWN and tried again only after a pause (5 minutes, doubled up to 1 hour); the Lanes window shows the last change, its reason and the next try. Not yet checked on a router: on the MT3000 only after the science window (after 14.11.2026).

Next steps (not in this version): the server line of the Servers page in the lane cards (prepared), science experiments per lane. A clean Linux/OpenWrt mode with providers entered by the user is planned; it will be marked as not tested on a real router, tested only in emulation (owner decision 09.11.2026).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Lanes: several GL tunnels with different purposes (view, advice, Auto for the chosen lanes).
Your GL panel has more VPN tunnels than the primary and reserve of the pair, for example one only for a bank's addresses, one only for the TV, one for a guest VLAN, and you want to see how the program groups them.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="server-switching"></a>
## Switching the server inside a channel: the test handshake and the server pool

A channel changed its server, did not change it, or you see WG-SERVER-SILENT (VPN-SRV-063), WG-SERVER-LOADED (VPN-SRV-064), WG-SERVER-NO-HANDSHAKE (VPN-SRV-050) or SERVER-PICK-EXHAUSTED (VPN-SRV-051); or you want to know how many servers a channel should have.

What the product does: in the mode «GL» with Auto, when a channel has a dead or a worse server, Auto changes the server INSIDE the same GL tunnel (same protocol, another host than the tunnel that just failed; the same country first). The order of a failure is the golden rule: FIRST every live server inside the failed channel is tried in turn (the server of the tunnel that carries the traffic is changed, one candidate after another), and only when no live server is left in the channel does the pair move to the other protocol as the SECOND stage (details in the step «Order of a failure»). A worse server of an idle member of the pair, or a failed server of a lane, is changed in that idle tunnel or in the lane's own tunnel, so the other channel keeps carrying traffic. A WireGuard change takes about 3 s after the command; an OpenVPN change about 0.2-0.3 s on a healthy server. «Own VPN» works differently: it changes a server ONLY WHEN IT IS DEAD (no change for a «worse» server, see the topic «Own VPN: the order of a failure (golden rule) and when a server is changed»).

The test handshake (WireGuard): a server that answers ping is not always a server that accepts your key. Before ANY write, Auto raises a temporary interface (hvp<N>, no address, no routes, the key is read from a 0600 file that is deleted before start, the interface is removed on every exit) with the candidate's key and address and waits up to 12 s for a handshake. Answered: the change is made. Not answered: nothing is written, the tunnel is not touched, the event WG-SERVER-SILENT (VPN-SRV-063, numeric 005-010-063: the WireGuard server is silent to a test handshake; WG-SERVER-LOADED, VPN-SRV-064, when it answers only with a cookie; the former WG-SERVER-NO-ANSWER, VPN-SRV-052, is invalid, replaced by WG-SERVER-SILENT) is logged, this server is skipped for 30 min and the next candidate is tried. If the candidate is already the current server of another WireGuard tunnel with the same key, the code is a different one - WG-SERVER-HOST-SHARED: one key, one server - two tunnels on one server would break each other.

If the probe could not run (no wg tool, no data), Auto falls back to the older path: change, then check the handshake for 20 s; no handshake - the previous server returns, WG-SERVER-NO-HANDSHAKE (VPN-SRV-050, 005-010-050), the server is skipped for 30 min. If three different servers of one tunnel fail within an hour, SERVER-PICK-EXHAUSTED (VPN-SRV-051, 005-010-051) stops the changes of this channel to a better server for 1 h. This limit (and 4 changes per hour) belongs only to the change to a BETTER server while the current one works. When a server FAILS, Auto goes through the whole server list of the channel with no limits, server after server, as the GL router does with its own list; which server is next is set by the setting «Order of servers when one fails» (server_order): «fastest» (default) - the next LIVE server with the lowest latency, «by the GL list» - the next one in the list (No.1, No.2, No.3 ...) after the failed one, wrapping round at the end; it works in the pair and in the lanes alike; the other protocol only when all of them failed. Limits will become settings later. OpenVPN has no test session on purpose (see the next subsection): its change is checked after it, the channel check takes up to 60 s, a failed server (for example AUTH_FAILED from the provider) is rolled back and skipped for 30 min together with its whole host.

Server pool - how many servers a channel needs: keep about 10 WORKING servers in the GL tunnel list of every channel, on DIFFERENT hosts (the same host in two channels breaks both when it fails; two tunnels with one key cannot share a server). Remove servers that do not answer: the product only skips them for 30 min and tries them again later, so dead servers in the list waste switches. Never delete the server a tunnel is using right now. Check a new list with the Servers tab (a server that answers ping may still refuse your key; the test handshake above is the real check).

Other countries: replacing a dead server inside a lane is on by default (Settings, Channels, and the top of the Lanes window: Replace a lane server that fails its checks). The same country is tried first. A lane of the Normal or Fast character may take a server of another country when its own country has no live candidate; a Strict lane NEVER leaves its country (the lane waits and shows the reason). To allow other countries for a lane, set its character to Normal or Fast in the Lanes window; to forbid them, set Strict. Put servers of the neighbouring countries you accept into the tunnel list, otherwise there is nothing to switch to. Codes of the lane replacement: LANE-SERVER-REPAIR (VPN-PAIR-375), LANE-SERVER-REPAIR-FAILED (VPN-PAIR-376), LANE-SERVER-REPAIR-EXHAUSTED (VPN-PAIR-377), LANE-SERVER-REPAIR-OFF (VPN-PAIR-378).

What the message server does not answer means and what you can do: the server is alive (ping works) but does not complete a WireGuard handshake with YOUR key, or an OpenVPN server refuses your login. The cause is on the provider's side (the server or the key), not in the router or in the product. Nothing needs to be done: Auto skips such a server and takes another one. If WG-SERVER-SILENT repeats on EVERY candidate: check the key and the subscription in the GL panel (VPN), add servers on other hosts or in other countries (see above), and save the Journal for the developer. A server that is skipped is tried again after 30 min; remove it from the list if it never answers.

WireGuard and OpenVPN: how the server change differs. Both protocols change the server inside the same GL tunnel, but they are not the same operation. The rows below compare them; the codes are explained after the rows.

What changes: WireGuard - the peer of the tunnel (the server's public key and address; your own key stays). OpenVPN - the client_id of the GL tunnel, that is the provider profile (host, port, certificates); the account login stays.

How it is applied: in both cases the tunnel record is changed (uci) and the tunnel is restarted through GL; the idle member of the pair (or the lane's own tunnel) is used, so traffic is not interrupted. If the new server fails, the previous one is put back the same way (rolled back).

Connect time: WireGuard about 3 s after the command (the handshake itself takes 0.1-0.2 s; clean test without GL). OpenVPN 0.2-0.3 s of the protocol itself on a healthy server (clean test without GL); through GL a few seconds, and the product waits up to 60 s for the tunnel and for the channel check (DNS and HTTPS through the tunnel).

Check BEFORE the change: WireGuard - the test handshake from a temporary interface (up to 5 s, nothing is written if there is no answer; see above). OpenVPN - NO test session: since 2.1.0-alpha12-69 Auto does not open an OpenVPN session to the candidate, because NordVPN allows about one OpenVPN session per host per ~60 s, and a test session would take the slot the real tunnel needs one second later. Only checks without a connection are made: the profile and the remote address exist; the host is not the current server of another channel (OVPN-SERVER-HOST-SHARED, VPN-SRV-061); the same account is not reconnecting ANOTHER tunnel right now (less than 30 s ago); no session to this host was opened less than 60 s ago. If the account or the host is busy, Auto simply asks later: nothing is written and nothing is marked as bad.

Typical failures: WireGuard - the server is silent (alive by ping, but no handshake with your key). OpenVPN - the server answers AUTH_FAILED (refuses the login, including the provider's session limit), a TLS error, or the tunnel does not come up at all. The same NordVPN host may refuse a login right after another session and accept it a minute later.

What is checked AFTER the change: WireGuard - the kernel handshake of the tunnel (20 s on the older path). OpenVPN - the GL log of the tunnel (lines are tagged `ovpnclientN[pid]:`): «Initialization Sequence Completed» means connected, AUTH_FAILED or TLS Error is the evidence of a refusal; then the channel check (DNS and HTTPS through the tunnel, up to 60 s). A tunnel that is up but passes no traffic is NOT counted as «did not connect»: the change is rolled back with the note «the tunnel connected, but DNS/HTTPS did not pass through it» and the server is skipped, but it gets no false «dead server» mark.

Exclusion rules: a failed WireGuard server is skipped for 30 min. A failed OpenVPN server is skipped for 30 min AND the whole HOST of that server is skipped for 30 min (other profiles of the same host share its session limit and its outage). Three different servers of one tunnel failing within an hour stop server changes of that channel for 1 h. The two tunnels of a pair are never put on one host (PAIR-SAME-HOST).

Codes of the server change (code, numeric code, decoding): WG-SERVER-NO-HANDSHAKE VPN-SRV-050 (005-010-050) - after the change there was no WireGuard handshake in 20 s, the previous server is back; SERVER-PICK-EXHAUSTED VPN-SRV-051 (005-010-051) - three servers failed within an hour, changes of this channel to a better server stop for 1 h (a failed server is always replaced); WG-SERVER-SILENT VPN-SRV-063 (005-010-063) - the WireGuard server is silent to the test handshake, nothing was written; WG-SERVER-LOADED VPN-SRV-064 (005-010-064) - it answers only with a cookie (under load); WG-SERVER-NO-ANSWER VPN-SRV-052 (005-010-052) - the code is invalid, replaced by WG-SERVER-SILENT; OVPN-SERVER-AUTH-FAILED VPN-SRV-054 (005-010-054) - the OpenVPN server refused the login (AUTH_FAILED), also when the provider limits fresh sessions; OVPN-SERVER-TLS-FAILED VPN-SRV-055 (005-010-055) - the OpenVPN server did not complete the TLS connection; OVPN-SERVER-NO-CONNECT VPN-SRV-056 (005-010-056) - the OpenVPN server did not connect in time and the log has no refusal.

More codes: OVPN-SERVER-HOST-SHARED VPN-SRV-061 (005-010-061) - the chosen server is the current server of another channel, the change to it is not made; PAIR-SAME-HOST VPN-SRV-062 (005-010-062) - both tunnels of the pair stand on one host (a risk: one outage takes both channels down), the next change moves away from that host; SERVER-PICK-FAILED VPN-SRV-017 (005-010-017) - the server of the channel was not changed: the command failed or the new server did not pass the channel check in its window (60 s; for an attempt inside a channel: server_first_wait plus one extension), the previous server is back (the journal line starts «SERVER-PICK-FAILED VPN-SRV-017 (005-010-017):» and ends with the window and the part of the check that did not pass); SERVER-PICKED VPN-SRV-022 - the change succeeded; ROLLBACK-GIVE-UP-AUTO-RESUME VPN-PAIR-398 (005-001-398) - an emergency stop of the pair ended by itself and Auto came back on its own (your last word was Start; your Stop always wins).

What you can do: nothing is needed after a single refusal - Auto skips the server (and, for OpenVPN, its host) and takes another. Keep about 10 working servers on DIFFERENT hosts in each channel, for OpenVPN too (with the host exclusion, one provider host takes all its profiles out for 30 min). Do not connect the same provider account to the same OpenVPN host by hand or from another device while Auto changes the server: the provider allows about one session per host per 60 s. If AUTH_FAILED repeats on every host, check the login and the subscription in the GL panel (VPN). If you do not want Auto to replace servers, turn off «Replace a lane server that fails its checks» (Settings, Channels). Save the Journal for the developer if SERVER-PICK-FAILED repeats. See also the known limit L-12 (docs/KNOWN-LIMITATIONS).

WireGuard and OpenVPN: how the server change differs. What changes: WireGuard - the peer (server key, address, port) of the same GL tunnel; the tunnel key is yours and stays. OpenVPN - the profile (remote host) of the same GL tunnel; the login is one for the whole account.

How it is applied: WireGuard - the peer is rewritten in the GL configuration and the tunnel is restarted. OpenVPN - the profile is switched and the GL client is restarted (ifdown/ifup). The regular round of the monitor (the best server by latency) touches only an idle member of the pair or the own tunnel of a lane; a tunnel that carries traffic is not changed by that round (SERVER-PICK-CARRYING, VPN-SRV-015, 005-010-015: the channel carries traffic, the server is kept). The exception is a FAILED carrying channel: then the supervisor changes its server itself, candidate after candidate - the first stage of the order of a failure (setting «A failed server: first all servers of the channel», on by default). With that setting off the carrying tunnel keeps its server and the pair moves first.

Order of a failure (the golden rule): FIRST all live servers inside the channel, only then the other protocol. Stage 1: the carrying channel fails on its server - Auto changes the server of that same tunnel (same protocol): live candidates by latency first, then the unverified ones; a server known dead, one skipped for 30 min, one standing on the host of the other channel and a not-switchable one are passed over; a server that did not come up is NOT rolled back (the old one is dead too) and the next candidate is taken. Stage 2: when no live server is left in the channel (every one tried, dead or skipped; the 4-per-hour limit and SERVER-PICK-EXHAUSTED do NOT stop this walk: they are for the change to a better server only, limits will become settings later), the WAN is down or the protective limit is over, the pair moves to the other protocol (the fast switch without waiting for GL). The same walk is done for the reserve channel when it carries the traffic and fails: OpenVPN reserve servers first, then back to WireGuard. A failure of the whole WAN (no internet from the provider) is never walked: no server is to blame (WAN-DOWN). Log codes: PAIR-SERVER-FIRST (VPN-PAIR-401: the servers of the channel are being tried first or the pair now switches) and PAIR-GAP-BROKEN (VPN-PAIR-402: waiting checks no longer hold the decision).

A manual choice of a channel keeps the channel, but not the server: when the server fails, Auto tries the servers of that channel one after another. This is true for the reserve you chose by hand (the hold on the reserve, also after an automatic switch with the hold-reserve policy) and for the primary you chose by hand, WireGuard or OpenVPN alike: the hold stays, only the server inside the channel is replaced, the chosen channel is not left for as long as it has a live server. The pair moves to the other protocol only when no live server is left in the channel (OpenVPN has no test session, so the change itself is the check: if the new server does not come up, the next candidate of the same channel is taken, not WireGuard).

The reserve that carries the traffic after an automatic switch is walked the same way when its server fails, also when the primary channel is dead too: Auto changes it to the next server of the same channel (an OpenVPN reserve: the next OpenVPN server, one candidate after another) and does not wait for the primary; this also holds right after the previous change of its server (the word of the monitor that the tunnel sends but receives nothing, TUNNEL-DATA-SILENT, is enough, even while the identity of the reserve is still unknown). When no live server is left in the reserve channel and the primary is healthy, the pair returns to it. When no live server is left in EITHER channel, Auto stays on the reserve, shows PAIR-NO-LIVE-SERVER (VPN-PAIR-403, 005-001-403: no live server in either channel), changes nothing and repeats nothing in a loop, and goes on by itself as soon as any server answers.

Exclusions inside a failure walk expire, and a walk is never slowed down by an old proof. A server that failed in an EARLIER walk is skipped only for server_first_fresh seconds (300 s by default); after that it counts as unverified again and is tried after the live and the unverified ones, always with a test handshake first (the tunnel is not touched until it answers). A server that failed in THIS walk is never taken again in it, so the walk cannot loop. Once a WireGuard candidate of a walk failed after a change, an older success of the background check no longer counts: the next candidates are checked by the test handshake (a silent server ends it after about 6 s) instead of a blind change with a 20 s wait. The walk of the failed carrying primary does not wait for the reserve still connecting or for GL being busy right after a Start or a boot. The return to the primary waits primary_stable; it waits longer only for a primary that failed AGAIN after the traffic was returned to it (a flap, flap_limit within flap_window): two separate outages without a return between them are no flap. A longer wait is named once in the log as PAIR-RETURN-DAMPED (VPN-PAIR-404, 005-001-404: the return waits longer than its hold, the primary failed again after a return), while the state shows PAIR-RATE-LIMIT.

Settings of the order of a failure (expert settings, change them while Auto is stopped; most need «Best server inside a channel»). server_order (fastest by default; works everywhere, also without «Best server inside a channel»): which server follows a failed one, in the pair (primary and reserve) and in the lanes (the repair of a lane and Auto for lanes) alike. fastest: the next LIVE server with the lowest latency; list: the next server of the GL list after the failed one (No.1, No.2, No.3 ...), wrapping round at the end, a not yet checked one is probed, a known-dead or rejected one is passed over; in the list mode Auto does not re-sort the GL list by latency. The golden rule is the same in both: FIRST every server of the channel, only then the other protocol. The change to a better server while the current one works always goes by latency. server_first (on by default): the order above; off - the pair moves first and the server is changed afterwards in the background. server_first_wait (25 s by default, 5 to 30): the limit of ONE attempt - the probe, the connection window and the check of one candidate; past it this candidate is dropped and the next one is taken; it is not the limit of the whole walk. The window counts from the start of the attempt itself (not from the start of the pass, before which Auto may have spent a long time reading the router). If the OpenVPN tunnel is already up at the end of the window but the DNS/HTTPS check has not passed yet, the window goes on once by 25 s (never past the protective limit of the walk), so that a working server is not rejected for 30 minutes. Waiting for GL (a busy or not provably quiet GL worker) holds a decision no longer than gap_starve (30 s by default): after that the pass decides on the monitor data, and every write still meets its own check. server_first_total (0 = none by default, else 10 to 600 s): the protective limit of the whole walk. server_first_fresh_s (300 s by default, 120 to 900): a candidate that answered a probe or a change within this window is changed to without a new probe. server_warm (on by default) and server_warm_every (240 s by default, 60 to 1800, never longer than the fresh window less 60 s): the background check, see the next step. gap_starve (30 s by default, 10 to 120): how long waiting checks of the monitor (for example a busy GL) may hold a decision about the reserve before it goes on without them. dataplane_target_series (2 by default, 2 to 10): how many checks of the carrying reserve in a row must go unanswered before the traffic verdict calls it dead.

Background check of the candidates: while nothing fails, every server_warm_every seconds Auto gives the best two live candidates of each carrying WireGuard channel the same test handshake a change makes, and remembers both successes and failures. The next change then goes straight to a proven server, and a server known dead is skipped. Only WireGuard is checked in the background. OpenVPN is NOT: NordVPN lets one account open about one session per host per minute, so a test session would take the slot the real tunnel needs (see «The check BEFORE the change» below); for OpenVPN the change itself is the check (the limit of the provider, known limitation L-12). The background check keeps at least two free sessions of the account, does not run while a channel fails or a round of the monitor runs, and never waits for the lock of a change.

Honest numbers of the gap (design limits and measurements of single steps; the time of a whole walk across several candidates is NOT yet measured on the stand). Detecting a failure takes about 6-9 s with the fast verdict and 20-30 s without it. After that, WireGuard to a candidate with a fresh success (background check or a recent change): no probe, the change about 3 s - about 9-12 s of the whole gap. Without a fresh proof the probe adds up to 12 s (a silent server takes all of it, then the next candidate follows). OpenVPN: 8-15 s through GL. One attempt is cut at server_first_wait (25 s by default). Every dead candidate costs up to one attempt, so three failed candidates in a row can mean about 75 s without the channel before the pair moves (the move itself about 5 s more). With server_first_total set, the walk ends at that limit.

Connect time: WireGuard about 3 s after the command (the handshake is the proof). OpenVPN about 0.2-0.3 s of pure switching without GL and usually 8-15 s through GL (TLS login, route binding); the channel check allows up to 60 s. Measured without GL on real servers: WireGuard 0.1-0.2 s, OpenVPN 0.2-0.3 s; the old tunnel keeps carrying traffic during such a change.

The check BEFORE the change: WireGuard - a test handshake from a temporary interface (up to 5 s); nothing is written when there is no answer. OpenVPN - NO test session: NordVPN lets one account open one session per host about once per 60 s, and a test session right before the real tunnel used up that slot, so the real change was refused and rolled back (version -68). From -69 the check opens no session: it only looks at the profile, at whether another channel uses this host (VPN-SRV-061), at whether another tunnel of the same account is reconnecting (less than 30 s ago) and at whether this host got a session less than 60 s ago. The change itself is the test; its check and the rollback decide.

Typical failures: WireGuard - the server answers ping but does not accept your key (WG-SERVER-SILENT, VPN-SRV-063, 005-010-063: the WireGuard server is silent to a test handshake; WG-SERVER-LOADED, VPN-SRV-064, 005-010-064: the server is under load and answers only with a cookie; the former WG-SERVER-NO-ANSWER, VPN-SRV-052, is invalid, replaced by WG-SERVER-SILENT; WG-SERVER-NO-HANDSHAKE, VPN-SRV-050, 005-010-050: no handshake within 20 s after the change, the previous server returns). OpenVPN - the login is refused or TLS fails (OVPN-SERVER-AUTH-FAILED, VPN-SRV-054, 005-010-054: the OpenVPN server refused the sign-in; OVPN-SERVER-TLS-FAILED, VPN-SRV-055, 005-010-055: the TLS handshake with the OpenVPN server failed) or the tunnel did not come up in 60 s (OVPN-SERVER-NO-CONNECT, VPN-SRV-056, 005-010-056: the OpenVPN server did not connect in time). The overall result of a failed change is SERVER-PICK-FAILED (VPN-SRV-017, 005-010-017: the channel server was not changed, the previous one returns). From -69 «the tunnel is up but no traffic passes» is NOT recorded as NO-CONNECT and does not count as a dead server; the failure note says which part did not pass (the tunnel did not connect within 60 s, or it connected but DNS/HTTPS did not pass).

What is checked after the change: WireGuard - a fresh handshake. OpenVPN - the tunnel is up (netifd) and, through it, DNS plus at least 2 of 3 HTTPS checks within 60 s; AUTH_FAILED and TLS errors are read from the GL lines of the router log (the tag looks like ovpnclient3[pid], from -69 these lines are recognised; a line of ANOTHER tunnel is never taken as evidence).

Exclusion rules: a failed server is skipped for 30 min (both protocols). WireGuard - only that server. OpenVPN - from -69 the WHOLE HOST of the failed server (the other profiles on the same host would fail the same way), and within one pick a rejected host is not tried as the next candidate. Three different failed servers of one tunnel within an hour stop its changes for 1 h (SERVER-PICK-EXHAUSTED, VPN-SRV-051, 005-010-051: server changes of the channel are exhausted). Never taken: the current server of another channel (OVPN-SERVER-HOST-SHARED, VPN-SRV-061, 005-010-061: the server is already used by another channel) and the host of the other tunnel of the pair (PAIR-SAME-HOST, VPN-SRV-062, 005-010-062: both tunnels of the pair answer on one host, its outage takes both channels down; the pick avoids it). If the pair gave up and later proved a working channel, Auto returns by itself when the last word of the owner was Start (ROLLBACK-GIVE-UP-AUTO-RESUME, VPN-PAIR-398, 005-001-398: the give-up ended by itself, Auto comes back); the Stop of the owner always wins.

What you can do (WireGuard and OpenVPN): keep about 10 working servers on DIFFERENT hosts in each channel (for OpenVPN several profiles of one host count as one); do not start two server changes of one NordVPN account by hand at the same moment; after a failed OpenVPN change do not retry the same host within a minute - Auto waits 60 s on its own; if AUTH_FAILED repeats on every host, check the login and the subscription in the GL panel (VPN); if the tunnel connects but nothing passes, save the Journal: the failure note names the part that did not pass. This provider limit cannot be removed by the product (see Known limitations, L-12).

OpenVPN: NordVPN login refusals. NordVPN sometimes refuses an OpenVPN login (AUTH_FAILED) although the credentials are right; this is a provider-side limit (most likely a login rate/series limit), not a product fault: it happens with 1 tunnel on the router as often as with 8 of 10 account connections, in clusters, and depends on the server. The product pauses 120 s after a refusal, excludes a server only after the 3rd refusal in a row, does not penalise servers on refusals from different hosts, takes a lane client on pause down so the firmware stops retrying every 7 s (OVPN-AUTH-CLIENT-HELD, VPN-SRV-071, 005-010-071), and shows ACCOUNT-SESSION-LIMIT-SUSPECTED (VPN-SRV-066, 005-010-066) and OVPN-AUTH-RETRY-PAUSED (VPN-SRV-067, 005-010-067). Prefer WireGuard (NordLynx), keep OpenVPN servers that refuse less often, do not connect one account to many devices at once. See the known limitation L-13 (docs/KNOWN-LIMITATIONS).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Switching the server inside a channel: the test handshake and the server pool.
A channel changed its server, did not change it, or you see WG-SERVER-SILENT (VPN-SRV-063), WG-SERVER-LOADED (VPN-SRV-064), WG-SERVER-NO-HANDSHAKE (VPN-SRV-050) or SERVER-PICK-EXHAUSTED (VPN-SRV-051); or you want to know how many servers a channel should have.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="server-display"></a>
## How a VPN server is shown: protocol, country, city, real IP

You want to know where a server of a channel stands and what the line «OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034)» means.

Every place that shows a server (channel cards, the server lists of the Servers tab, the Lanes window and its advice, Telegram messages and reports, the system log, «Boot by seconds» in the Log tab) uses one line: protocol · country, the city when the provider writes it into the server name · the real IP address (GL's internal id). Example: «OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034)». On the page the internal id is small and grey; where there is room the provider's server name follows for information (de-fra.prod.surfshark.com). A server the router has not checked yet shows only the protocol and the id, for example «OpenVPN (40354_2034)».

Where the country comes from: first the server name of known providers (NordVPN de1234.nordvpn.com, Surfshark de-fra.prod.surfshark.com, ProtonVPN, Mullvad de-fra-wg-001, PIA, ExpressVPN, CyberGhost, IVPN, Windscribe, PureVPN, IPVanish, hide.me); then GL's own location text of the profile; only then the official IP address registries. A country from the registries is marked «by registry»: it is the country where the address is registered, the machine itself may stand in another country. A country from the server name always wins.

The IP address: the router asks its own DNS at every server check (at most every 10 minutes), so the address is the current one. A name with several addresses shows the one the tunnel is connected to («connected address») or the first one with «and N more».

The switch «Find server countries online» (Settings → Channels: primary and reserve) is on by default. Only the server's IP address goes, over HTTPS, to the regional registries (RIPE NCC first; it may forward to ARIN, APNIC, LACNIC, AFRINIC or registro.br). The answer is kept on the router for 30 days (a failed question 6 hours), at most 3 questions per server check and 12 per hour, never through your home network. Off: the router asks nothing; answers it already has are still shown.

The diagnostic bundle for support still hides server names and addresses as before; only the page and your own Telegram reports show them.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: How a VPN server is shown: protocol, country, city, real IP.
You want to know where a server of a channel stands and what the line «OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034)» means.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="wg-endpoint-fix"></a>
## Auto-correct server addresses (NordVPN WireGuard from the GL list)

A NordVPN WireGuard tunnel added through GL stays on «Connecting…», sends traffic and receives nothing, or GL changes servers every 8–15 seconds; or you see VPN-SRV-044…047.

Why it exists: GL's built-in NordVPN list writes for each WireGuard server the key of ONE specific server (for example de1554) but a shared CITY address (berlin.de.wg.nordhold.net). The city address points to a random server of the city whose key is different, so the server silently ignores the connection.

What the product does (setting «Auto-correct server addresses», on by default): it checks in the NordVPN server database, through a working channel, that the key really belongs to that server, and then puts the server's own address (de1554.nordvpn.com). A copy of the old values is kept and is put back if the server still does not answer (VPN-SRV-047). Nothing else is touched: no firewall, route or LAN rule.

If the database cannot confirm the key (no internet, another key), nothing is changed and you see VPN-SRV-046. The corrected address is VPN-SRV-045; the problem found is VPN-SRV-044.

If the setting is OFF: WireGuard tunnels added through GL's NordVPN list may not connect at all (traffic is sent, nothing is received) or connect only sometimes by luck; GL keeps cycling servers every 8–15 s; the main channel stays on the reserve, or the lane has no VPN. The product then only warns (VPN-SRV-044).

By hand: GL → VPN → WireGuard → the server → Address = <server name>.nordvpn.com:51820 (for example de1554.nordvpn.com:51820).

After you add or refresh NordVPN servers in GL, GL writes the city addresses again. With the setting ON the product corrects them again by itself.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Auto-correct server addresses (NordVPN WireGuard from the GL list).
A NordVPN WireGuard tunnel added through GL stays on «Connecting…», sends traffic and receives nothing, or GL changes servers every 8–15 seconds; or you see VPN-SRV-044…047.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="switch-nowait"></a>
## Fast switch without waiting for GL (the pair, with lanes too)

A switch between the primary and the reserve channel took 50 seconds or more, failed with COMMAND-FAILED (rtp-dispatch) or ended in ROLLBACK-GIVEN-UP while GL was restarting the failed tunnel; or you see PAIR-FAST-… codes (VPN-PAIR-393…397).

What it does (setting, on by default; Settings → How fast to switch, under «Fast switch»): after the new rule order is saved in the GL settings, the switch writes only the two rules of the pair directly to the kernel in one atomic write (lanes stay where they are) and does not wait for the stock GL rebuild (rtp2.sh, 20–100 s). The kernel check and a live probe through the new channel prove it before the switch is confirmed (PAIR-FAST-SWITCH-NOWAIT).

GL busy: when GL is restarting the failed tunnel at that moment, the switch does not wait for it (PAIR-FAST-VENDOR-BUSY-IGNORED). If GL then rebuilds the rules from the old order, the pair rules are written again, at most 3 times per switch (PAIR-FAST-REASSERT); a fourth time undoes the switch the normal way (PAIR-FAST-REASSERT-LIMIT) — the program never fights GL in a loop.

Safety: the VPN-only protection is never released; the rollback, the recovery after a power cut and the switch journal work as before. When the rules are not in the expected shape (a lane below the pair, a chain missing, GL in the middle of a rebuild), the switch uses the GL rebuild with the previous waits (PAIR-FAST-FALLBACK with the FAST-… reason).

Turn it off to go back to the previous behaviour (always wait for GL). It needs «Fast switch (no GL rebuild)» on and works on the GL-MT3000 only.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Fast switch without waiting for GL (the pair, with lanes too).
A switch between the primary and the reserve channel took 50 seconds or more, failed with COMMAND-FAILED (rtp-dispatch) or ended in ROLLBACK-GIVEN-UP while GL was restarting the failed tunnel; or you see PAIR-FAST-… codes (VPN-PAIR-393…397).
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="fw-zone-restore"></a>
## Missing firewall zone of a VPN tunnel (restore it)

Auto is blocked with «FW3-TUNNEL-ZONE-MISSING» (VPN-SRV-048), usually after you signed in again to the VPN provider in the GL panel or re-created a tunnel there.

What happened: the firewall settings of GL have no zone (a block named like the tunnel, for example wgclient2) for a tunnel of your pair. Without it GL cannot protect and route that tunnel, so Auto refuses to use it. GL lost the zone, most often when a tunnel was re-created.

Simple way: in the GL panel delete the tunnel and add it again (GL → VPN), then wait about a minute.

Let the product do it: setting «Restore a missing GL firewall zone» (OFF by default, because it writes the GL firewall config and reloads the firewall once). When ON and the zone of a tunnel of your pair is missing, the product copies the zone of another GL VPN tunnel of the same kind (WireGuard from WireGuard, OpenVPN from OpenVPN) with its forwardings, keeps a copy of /etc/config/firewall on flash first (/etc/homensai-vpn/firewall-before-zone-restore-*.bak), commits and reloads the firewall ONCE. Other zones are never touched. Result: VPN-SRV-049.

If no tunnel of the same kind exists in GL there is nothing to copy: nothing is changed, re-create the tunnel in GL.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Missing firewall zone of a VPN tunnel (restore it).
Auto is blocked with «FW3-TUNNEL-ZONE-MISSING» (VPN-SRV-048), usually after you signed in again to the VPN provider in the GL panel or re-created a tunnel there.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="boot-timeline"></a>
## Boot by seconds: what the router did after power-on

You want to see when, after the power came back, the VPN tunnels came up and the clients got internet.

Console → Log → «Boot by seconds». Every line is «+seconds after power-on · who · what»: GL (the GL.iNet firmware: firewall, VPN client, routes), VPN (a tunnel came up), Net (an internet link) and Auto (this program: carried the clients through a VPN, kept or removed the carry, took over the session). Servers are named by the standard line, for example «OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034)».

The router builds the list once per boot from its own system log and file times, without any extra command during the boot; while the router has been up less than 15 minutes the list is renewed at most once a minute, then it stays as it is until the next power-on. The router cannot see your devices: «clients online» is the moment Auto carried them or GL took the network over. The system log is in RAM: after a long uptime its oldest lines may be gone.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Boot by seconds: what the router did after power-on.
You want to see when, after the power came back, the VPN tunnels came up and the clients got internet.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="lanes-wizard"></a>
## Lane architecture: the wizard, the completeness check and multi-lane statistics

The router found several GL tunnels with different routing rules (an invitation «Set up the lanes»), or a lane code LANE-… is red or yellow in the log.

Console → Servers → Lanes → «Wizard «Lane architecture»» (or the invitation): 1 tunnels and rules in words, 2 purpose and character, 3 server chains per protocol with the check, 4 free route, 5 queue priority and save. Every step has a metro diagram: ▶ plays it, ■ or a click on a station stops at that step.

Red: the country of the lane is on one protocol only, the protocols have different countries or there is no second protocol — a protocol failure moves the exit to another country (a bank may block the login). Yellow: one server only in a protocol. Fix it in the GL panel (VPN client), then «Check again». Each finding goes once to the log and Telegram.

Free route 0 «By the rules» (default), 1 «Any country», 2 «Any tunnel» is only stored in this version; never around the VPN, the GL rule filter never changes. A Stable lane keeps it closed unless you confirm the warning. Auto → «Multi-lane mode» shows every lane: lamp, current exit, switches with the reason, reserve time, minutes without VPN, latency and the findings.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Lane architecture: the wizard, the completeness check and multi-lane statistics.
The router found several GL tunnels with different routing rules (an invitation «Set up the lanes»), or a lane code LANE-… is red or yellow in the log.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="plain-lanes"></a>
## Lanes on plain OpenWrt (without GL.iNet firmware): the program builds them itself — Developed, verified only in emulation; not tested on a real router; tested on a customer's request.

Your router runs plain OpenWrt 22.03 or newer (not GL.iNet firmware) and you want some devices, destinations (IP, networks, domains) or a VLAN to go through their own VPN servers with a kill switch. On GL.iNet firmware use the GL lanes instead (Console → Servers → Lanes); this mode is never offered there.

Status: Developed, verified only in emulation; not tested on a real router; tested on a customer's request. The owner did not test it on a real router; if you need it, ask for a test on your router first. What was verified (12.11.2026): in the emulation (every step, a power cut at every operation) and in docker OpenWrt 23.05.5 and 24.10.4 containers (x86_64, official rootfs) with both executors (Python and Lua): the firewall (fw4) loads the kill switch as a ruleset-level include at boot and on every firewall restart; netifd keeps the lane rules and blackhole routes; dnsmasq-full fills the domain sets; the lane DNS redirect comes before fw4; DoT/DoH drops; no packet on the WAN without a server, with the tunnel down or after a reboot before the selector; full removal leaves nothing. Still assumed: real router hardware, real WireGuard/OpenVPN tunnels (a dummy device stood in), flow offloading, IPv6 traffic in a lane, OpenWrt 22.03.

Add the provider files first: Settings → System and diagnostics → «Add a VPN channel» (WireGuard .conf or OpenVPN .ovpn). Then, in the same place, open «OpenWrt channels: up / down» → «Plain OpenWrt lanes». The mode is OFF by default: «Turn the lanes mode on» asks for a confirmation.

«New lane»: purpose, what goes into the lane (devices by MAC and IP, destinations by IP/network/domain, a VLAN or a whole interface network), the lane DNS servers (asked through the lane tunnel), the character (normal; stable never returns to a higher server by itself; fast) and the servers in ladder order: WireGuard first (protocol 1), then OpenVPN (protocol 2). «Check» shows what the router would write; «Create» asks once more.

Auto of the lanes: OFF until YOU press «Start» in the window (it asks for a confirmation; the program never starts it by itself). Then every monitor pass picks the server of each lane down its ladder (failover after 3 failed passes for stable, 2 for normal, 1 for fast; normal and fast lanes come back to a higher server, stable never by itself). «Stop» wins at once: nothing is switched, the current routes and the kill switch stay. The tunnels of the lanes go into the firewall zone hs_vpn (masquerade) unless you already put them into a zone.

Never a WAN leak: the kill switch is loaded with the firewall at boot, before the network; the lane routing has a blackhole under the tunnel route, so a down tunnel, a missing server or a failed step means NO internet for the lane clients, never the provider's direct line. A lane that could not be finished is shown «blocked» until you remove it. Your Stop wins: with Auto stopped nothing is switched and the kill switch stays.

DNS of a domain lane: «strict» (default) sends every LAN DNS query to the router, drops DNS-over-TLS (port 853) and the known public DNS-over-HTTPS addresses (list: /usr/share/homensai-vpn/doh-endpoints.json). «relaxed» only sends DNS to the router. Residual (you confirm it when you create a domain lane): an app with its own DNS-over-HTTPS to an address not on the list, or with a hard-coded IP, can bypass the domain list. The addresses the router has learnt stay in the lane until it is removed and come back after a power cut.

Codes: PLAIN-OWNED-* (mode off, GL firmware), PLAIN-LANE-* (a field, the limit of 32 lanes, no server, confirmation, busy, NO-CONNTRACK: opkg install conntrack), PLAIN-DNS-UNAVAILABLE (needs dnsmasq-full with nftset and nftables), PLAIN-DOH-BESTEFFORT, PLAIN-TABLE-CONFLICT (mwan3/pbr/manual rules in the lane numbers: nothing written), PLAIN-KS-* and PLAIN-APPLY-FAILED / PLAIN-NFT-CHECK-FAILED (the lane stays blocked). Remove a lane with «Remove» (confirmed); its clients then go the usual way again.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Lanes on plain OpenWrt (without GL.iNet firmware): the program builds them itself — Developed, verified only in emulation; not tested on a real router; tested on a customer's request..
Your router runs plain OpenWrt 22.03 or newer (not GL.iNet firmware) and you want some devices, destinations (IP, networks, domains) or a VLAN to go through their own VPN servers with a kill switch. On GL.iNet firmware use the GL lanes instead (Console → Servers → Lanes); this mode is never offered there.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="telegram"></a>
## Telegram reports do not arrive

The page shows a Telegram error code, the test message does not arrive, or you set Telegram up for the first time. You need three things: a bot, its token and the chat ID.

Open the official https://t.me/BotFather in Telegram and send /newbot there, not in a terminal. Follow its current instructions.

```text
/newbot
```

BotFather asks for a name (shown in the chat, any text, e.g. “My Router VPN”) and then a username that must end in “bot” (e.g. my_router_vpn_bot).

BotFather provides the bot token. Treat it as a password and paste it only into the dedicated private token field. Do not put it into a browser URL, chat, Git or diagnostic output.

Open your new bot (the link at the end of BotFather’s message, https://t.me/<your_bot_username>) and press Start or send /start. A bot cannot write to you first.

Way 1, the simplest: in Telegram open the bot @userinfobot (https://t.me/userinfobot) and press Start. The bot answers with your data; the line Id: 123456789 is your ID. Copy only the digits and paste them into the field Recipient. This is a third-party bot, not ours and not Telegram’s: never send it your token. Your own bot is still needed: open it and press Start once, otherwise Telegram will not let it write to you.

Way 2, without a third-party bot: to read chat.id send /start or a message to your own bot, then use this PowerShell recipe locally. It asks for the token privately and prints only IDs. Do not record a transcript or share raw updates. If another bot program consumes updates, stop and inspect that configuration rather than invent an ID.

```text
$privateKey = Read-Host 'Bot token' -AsSecureString
$botKey = [Net.NetworkCredential]::new('', $privateKey).Password
try {
    $updates = Invoke-RestMethod -Uri ('https://api.telegram.org/bot' + $botKey + '/getUpdates') -TimeoutSec 15 -ErrorAction Stop
    $ids = foreach ($item in $updates.result) {
        foreach ($kind in @('message','channel_post','edited_message','my_chat_member')) {
            if ($null -ne $item.$kind.chat.id) { [string]$item.$kind.chat.id }
        }
    }
    $ids | Sort-Object -Unique
} catch { Write-Output 'CHAT-ID-NOT-READ: check the bot token, a fresh /start and other update consumers.' }
finally { Remove-Variable privateKey,botKey,updates,ids -ErrorAction SilentlyContinue }
```

On the router open Settings → Telegram notifications (Console: System tab → Telegram notifications; in the first-run wizard it is step 3, Behaviour). Tick Send reports, enter the token privately and the verified chat ID or channel username as Recipient, choose when and what to send and press Save. An empty token field keeps the stored token.

Press “Send a test message”. A message should arrive within a few seconds. If a code is shown instead: TELEGRAM-… with “401” or “Unauthorized” means a wrong token; “400”, “chat not found” or “Forbidden” means a wrong Chat ID or you never pressed Start; a timeout means the router has no internet or a wrong clock.

Still nothing? Create the token again in BotFather (/token or /revoke) and enter the new one. Never send the token to anyone, including in a support chat.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Telegram reports do not arrive.
The page shows a Telegram error code, the test message does not arrive, or you set Telegram up for the first time. You need three things: a bot, its token and the chat ID.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="clock"></a>
## Dates are wrong, history or statistics are blocked

Codes like CLOCK-001 or HISTORY-001, or events with impossible dates.

The router clock must be correct. GL.iNet panel → System → Time: enable time synchronisation (NTP) and pick your time zone.

Check the clock over SSH:

```text
date
```

After the clock is right, statistics continue by themselves. Gaps are shown as unobserved time and are never filled with invented numbers.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Dates are wrong, history or statistics are blocked.
Codes like CLOCK-001 or HISTORY-001, or events with impossible dates.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="backup"></a>
## Make a backup before changes

Before an update, a LAN trial or any manual repair.

First verify the intended router and SSH host key. Replace the example address. On Windows use binary redirection through cmd so Windows PowerShell does not decode the compressed stream. sysupgrade -b exports a backup; it does not flash firmware.

```text
cmd /c "ssh root@192.168.8.1 sysupgrade -b - > router-backup.tar.gz"
```

On Linux or macOS, redirect the binary export to a private local file. Check the SSH command result and read the archive before using it as recovery evidence.

```text
ssh root@192.168.8.1 'sysupgrade -b -' > router-backup.tar.gz
```

The archive contains secrets and this export is not encrypted by itself. Store it in protected encrypted storage, outside Git, and verify your encryption key and recovery procedure independently. Never upload the raw export or its key.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Make a backup before changes.
Before an update, a LAN trial or any manual repair.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="remove"></a>
## Remove or roll back the program

You want the router without this program, or you need an older version.

Turn Auto off and verify the actual managed recovery and guard state before removing the package. If turning Auto off retained a reserve or recovery is unconfirmed, resolve the recorded condition first; do not force a return to an unhealthy primary. Then remove normally over SSH.

```text
opkg remove homensai-auto-vpn
```

Removal is not a complete data wipe. Preserve a private backup and check the actual conffile/history state before reinstalling; do not rely on unmodified defaults being retained by opkg.

If the removal is refused, the program tells why (for example a transaction is active). Do not force it: first use “I have no internet”.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Remove or roll back the program.
You want the router without this program, or you need an older version.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="report"></a>
## What to send when asking for help

You report a problem and want it solved quickly.

Record the time, installed/running version, selected channel and the exact code. Keep command output local until addresses, policy names, tokens, session values and private transaction data are removed.

```text
homensai-vpn-emergency show
```

Check the installed package version. It can differ from a cached browser page or running process after an interrupted update.

```text
opkg status homensai-auto-vpn | grep Version
```

Read the relevant recent log locally. Share only a reviewed redacted excerpt, not the complete configuration or archive.

```text
logread | grep -i homensai | tail -30
```

Never send passwords, Telegram tokens, cookies, SSH/VPN keys, full backups or private certificate/transaction nonces. A screenshot can contain addresses and identifiers too.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: What to send when asking for help.
You report a problem and want it solved quickly.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="history-retention"></a>
## Journal size and retained history

You want less browser memory or fewer saved observation days.

Settings → History and memory (Console: System tab): set Live log entries from 1 to 2000 and Keep detailed history from 1 to 7 days. These two change with Auto off. Save and verify the values.

The buffer limits browser observations; the period prunes stored details during processing/checkpoints. Monthly/lifetime counters remain separate. Increasing the period cannot restore removed detail.

Events and errors initially shows the latest 20 rows, with a triangle for more. Search and sorting use the downloaded retained snapshot, not just the visible rows.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Journal size and retained history.
You want less browser memory or fewer saved observation days.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="controlled-fault"></a>
## Test a transition from the current channel

You want a deliberate bounded traffic fault and a verified alternate route.

Open the failure test: Home → Tests → Failure test, button "Check that Auto rescues" (Console: Auto tab → "Run failure test"). Auto must be on. The channel carrying traffic is selected automatically; primary and reserve are both supported.

The router rechecks running Auto, private current-pair identity/policy, both healthy paths and session-loss consent. A preparation explanation means the destructive action has not started. Do not bypass a refusal.

The test temporarily drops IPv4 traffic on that tunnel device, not the VPN process or another server selected by name. It waits for failure thresholds and a fresh confirmed alternate route. "Stop and remove fault" removes the artificial fault early.

Only a confirmed route with fresh successful observations is success. A timeout removes the artificial block but is not a passed transition; inspect the reason, cooldown, budget and both channels. Kernel expiry is a safety limit, not proof of Internet.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Test a transition from the current channel.
You want a deliberate bounded traffic fault and a verified alternate route.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="address-conflict"></a>
## The router page opens the wrong device or refuses connection

Two networks use the same private address, or the browser chooses another adapter.

Verify the intended model and the physical management connection first. The same IPv4 address can identify different devices on different adapters; a responding web page is not sufficient identity.

Inspect IPv4 addresses and interface indexes read-only. Do not silently change Wi-Fi, adapter addresses, routes or another router to fix a page.

```text
Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceIndex,InterfaceAlias,IPAddress
```

A separately verified fixed-target local gateway may provide browser access without network-setting changes. It is machine-local and temporary; it does not replace the real LAN router address for a client witness or remove router authentication.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: The router page opens the wrong device or refuses connection.
Two networks use the same private address, or the browser chooses another adapter.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="setup-guide"></a>
## First setup: the wizard step by step

Help for the first-run wizard (Terms → Mode → «Own VPN» or «On top of GL»). Reading it saves nothing.


The wizard opens by itself on the first visit: Terms → Mode → the steps of the chosen mode («Own VPN» or «On top of GL»), about 2 minutes. Saving never starts Auto (Auto is off in this version) and never enables «Own VPN» by itself; only your confirmation in the window «Own VPN» does. «Close the wizard without changes» (shown once setup is complete) keeps the router settings as they are; existing values that suit you can stay.


Terms

The wizard opens by itself on the first visit. First come the terms of use: the experimental-software agreement and the license (HomenSAI Personal & Commercial Source License v1.0). Read them and tick both boxes yourself, then press «Accept the terms and continue»; the boxes are never pre-ticked and the program never accepts anything for you. Terms accepted earlier are remembered on this router and are not asked again.



Mode

Choose how VPN will work. «Own VPN»: the HomenS.AI module runs the WireGuard and OpenVPN tunnels itself, the VPN in GL is switched off entirely (reversibly). «On top of GL»: GL runs the tunnels as usual with its own settings. Auto is off in this version (VPN-INST-187): it is not started in either branch. The mode can be changed later with the switch «Own VPN» / «GL» in the state band of «Home».



Own VPN: router and how it works

The router check: «Own VPN» runs only on a verified board and firmware (now GL.iNet MT3000 and GL.iNet MT6000, firmware 4.11.0; the MT6000 by its read-only facts of 27.11, checked again at every start; continuous-mode acceptance on the MT6000 is separate); another board or version is refused with VPN-OWN-044 / VPN-OWN-045, the model cannot be chosen by hand. Then the wizard says what the module does (the servers, keys and the login are taken from GL once; on a failure every server of the same channel first, then the other protocol; the kill switch) and offers one choice: the bridge through the live tunnel of the other protocol (on by default; without it the LAN has no internet for the whole walk - about 2 minutes per OpenVPN server).



Own VPN: reliability (logs on a USB stick)

The router's internal flash wears with frequent writes, and a power cut during a write can damage it (then the router's settings become «read-only»). With a USB stick the event log, the long transition history and the diagnostics are written to the stick, while the internal memory keeps only the small important state: the mode, the GL copy, the servers, the settings and the keys - the boot needs them, so they never go to the stick. The stick can be pulled out at any moment: the module goes back to the previous writing at once, VPN keeps working. The choice: «off» (the default: everything stays on the router as before), «auto» (the stick is taken by itself when it is plugged in) or «stick only» (without a stick the extra history stays in RAM). We recommend exFAT (read by Windows, macOS and Linux): one partition, MBR, at least 20 MB free. FAT32, ext4 and NTFS work too; no need to reformat a working stick. The folder on the stick: HomenSAI/<router name> (the router name is visible on the stick). The step shows live whether a stick is found and how much room it has. It can be changed later in «Settings › Own VPN › Mode and bridge»; Help: «Own VPN: logs on a USB stick».



Own VPN: enabling

The summary shows the mode, the bridge and where the logs go. «Save without enabling» keeps the choice and leaves VPN with GL; you can enable later with the switch «Own VPN» on «Home». «Go to enabling» opens the window «Own VPN»: tick «Allow «Own VPN»», read the warning, press «I have read it and confirm» and then «Enable «Own VPN»». Only you do this. To go back at any time, press «GL» on the same switch.



On top of GL: router

The router model, firmware and required parts are detected automatically and shown with lamps (Python, ubus · uci · ip · Lua · rpcd, certificates, settings storage, router preparation). A model cannot be chosen by hand: readiness checks are mandatory. A red row names its code; press it for the explanation. Nothing is changed in this step. Example: GL-MT3000, firmware 4.11.0, all rows green.



On top of GL: channels

The wizard lists the VPN clients already configured in the GL.iNet panel → VPN, with protocol and response. Choose Primary (used always) and Reserve (used on a failure); they must be two different clients. The prepared MT3000 uses one WireGuard and one OpenVPN client; either can be primary. Missing one? Add a profile in GL.iNet → VPN first and open the wizard again. Example: primary WireGuard Germany, reserve OpenVPN Netherlands. Auto is off in this version (VPN-INST-187): these choices are saved, VPN is run by GL.



On top of GL: behaviour

You can keep the defaults: they are checked by tests and on the MT3000 test router, but not in every network. The defaults: the detection model with threshold 0.8, the 0.90 return condition, the stability times of 120 s and 10 s, the flapping limit of 2 per 60 min, the Fibonacci retry pauses and the check spreading; the safe alternative is the Previous rule. How fast to switch: Calm, Normal (default; the model decides when to leave the primary, with the Previous rule 3 failures; 60 s pause, return after 2 checks and 120 s of a stable primary, or 10 s if the reserve itself failed) or Fast; when the primary is healthy again, return automatically or stay on the working reserve; allow a brief drop of calls and downloads: this consent is required to start Auto at all, because every switch can interrupt connections. Router load: probe level 1–5 (Balanced = a check every 20 s) and automatic boost. Telegram is optional: tick Send switch reports, enter the bot token and the recipient. Example: Normal, level 3, Telegram off. Auto is off in this version (VPN-INST-187): these choices are saved, VPN is run by GL.



On top of GL: summary and save

The last step shows the summary: primary, reserve, switching, load and Telegram. «Save without starting» writes the settings and leaves VPN with GL; Auto is not started (Auto is off in this version, VPN-INST-187). Every step has «Skip — open the interface»: it closes the wizard, starts nothing and never accepts the terms for you; it also works while an Auto of an older version is still running or a pair already exists.



### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: First setup: the wizard step by step.
Help for the first-run wizard (Terms → Mode → «Own VPN» or «On top of GL»). Reading it saves nothing.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="dependency-PYTHON-39-MINIMUM"></a>
## Python 3.9 or newer: install or repair

A required router check failed or is unknown.


Python 3.9 or newer · PYTHON-39-MINIMUM

Runs the application. Version 3.9 or newer is required; installing an older vendor Python is not a pass.

Install manually

Connect to the correct router, check firmware and free space, preserve a verified private backup. Use only the original matching vendor feeds. Run opkg update only when package lists need refreshing. Never run opkg upgrade or use force.

```text
opkg install python3
```

Verify the result

```text
python3 --version
```

Reload the page and reopen Router readiness (Settings → System and diagnostics; Console: System tab); require fresh evidence. A failed or stale check remains unverified even after a successful install command.

Let ChatGPT/Codex or Claude do it

Use an agent with a terminal and router access. This prompt addresses only this check; it does not authorize other network changes.

```text
On the specific router I identify, diagnose and repair this failed application check: PYTHON-39-MINIMUM — Python 3.9 or newer.
Start read-only: verify model/firmware, package feeds, actual failure and free space. Preserve a verified private backup. Use existing authorized access; never request secrets in chat.
Purpose: Runs the application. Version 3.9 or newer is required; installing an older vendor Python is not a pass.
After checking compatibility, install only from this firmware's original vendor feeds. Example: opkg install python3
Verify using: python3 --version
Do not use force flags, mass upgrades, foreign feeds, firmware flashing, firewall resets or computer network changes. Do not start Auto or accept terms for me. Reload readiness and verify a fresh result, not only installer exit. Report PASS/FAIL/BLOCKED/UNKNOWN and remaining checks.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/INSTALL.en.md
```


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Python 3.9 or newer: install or repair.
A required router check failed or is unknown.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="dependency-DEPENDENCY-UBUS"></a>
## ubus: install or repair

A required router check failed or is unknown.


ubus · DEPENDENCY-UBUS

Connects the application to router services. A missing command and a stopped ubus service need different diagnoses.

Install manually

Connect to the correct router, check firmware and free space, preserve a verified private backup. Use only the original matching vendor feeds. Run opkg update only when package lists need refreshing. Never run opkg upgrade or use force.

```text
opkg install ubus
```

Verify the result

```text
ubus call system board
```

Reload the page and reopen Router readiness (Settings → System and diagnostics; Console: System tab); require fresh evidence. A failed or stale check remains unverified even after a successful install command.

Let ChatGPT/Codex or Claude do it

Use an agent with a terminal and router access. This prompt addresses only this check; it does not authorize other network changes.

```text
On the specific router I identify, diagnose and repair this failed application check: DEPENDENCY-UBUS — ubus.
Start read-only: verify model/firmware, package feeds, actual failure and free space. Preserve a verified private backup. Use existing authorized access; never request secrets in chat.
Purpose: Connects the application to router services. A missing command and a stopped ubus service need different diagnoses.
After checking compatibility, install only from this firmware's original vendor feeds. Example: opkg install ubus
Verify using: ubus call system board
Do not use force flags, mass upgrades, foreign feeds, firmware flashing, firewall resets or computer network changes. Do not start Auto or accept terms for me. Reload readiness and verify a fresh result, not only installer exit. Report PASS/FAIL/BLOCKED/UNKNOWN and remaining checks.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/INSTALL.en.md
```


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: ubus: install or repair.
A required router check failed or is unknown.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="dependency-DEPENDENCY-UCI"></a>
## uci: install or repair

A required router check failed or is unknown.


uci · DEPENDENCY-UCI

Reads and saves router settings. Never delete configuration or reset the router to repair this check.

Install manually

Connect to the correct router, check firmware and free space, preserve a verified private backup. Use only the original matching vendor feeds. Run opkg update only when package lists need refreshing. Never run opkg upgrade or use force.

```text
opkg install uci
```

Verify the result

```text
command -v uci
```

Reload the page and reopen Router readiness (Settings → System and diagnostics; Console: System tab); require fresh evidence. A failed or stale check remains unverified even after a successful install command.

Let ChatGPT/Codex or Claude do it

Use an agent with a terminal and router access. This prompt addresses only this check; it does not authorize other network changes.

```text
On the specific router I identify, diagnose and repair this failed application check: DEPENDENCY-UCI — uci.
Start read-only: verify model/firmware, package feeds, actual failure and free space. Preserve a verified private backup. Use existing authorized access; never request secrets in chat.
Purpose: Reads and saves router settings. Never delete configuration or reset the router to repair this check.
After checking compatibility, install only from this firmware's original vendor feeds. Example: opkg install uci
Verify using: command -v uci
Do not use force flags, mass upgrades, foreign feeds, firmware flashing, firewall resets or computer network changes. Do not start Auto or accept terms for me. Reload readiness and verify a fresh result, not only installer exit. Report PASS/FAIL/BLOCKED/UNKNOWN and remaining checks.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/INSTALL.en.md
```


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: uci: install or repair.
A required router check failed or is unknown.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="dependency-DEPENDENCY-LUA"></a>
## Lua: install or repair

A required router check failed or is unknown.


Lua · DEPENDENCY-LUA

Runs the settings helper and the fast Lua monitor. The interpreter and its JSON/UCI/ubus/uloop modules must load; without ubus or uloop the slower Python monitor runs instead (LUA-MODULE-MISSING).

Install manually

Connect to the correct router, check firmware and free space, preserve a verified private backup. Use only the original matching vendor feeds. Run opkg update only when package lists need refreshing. Never run opkg upgrade or use force.

```text
opkg update && opkg install lua lua-cjson libuci-lua libubus-lua libubox-lua
```

Verify the result

```text
lua -e "require('cjson'); require('uci'); require('ubus'); require('uloop')"
```

Reload the page and reopen Router readiness (Settings → System and diagnostics; Console: System tab); require fresh evidence. A failed or stale check remains unverified even after a successful install command.

Let ChatGPT/Codex or Claude do it

Use an agent with a terminal and router access. This prompt addresses only this check; it does not authorize other network changes.

```text
On the specific router I identify, diagnose and repair this failed application check: DEPENDENCY-LUA — Lua.
Start read-only: verify model/firmware, package feeds, actual failure and free space. Preserve a verified private backup. Use existing authorized access; never request secrets in chat.
Purpose: Runs the settings helper and the fast Lua monitor. The interpreter and its JSON/UCI/ubus/uloop modules must load; without ubus or uloop the slower Python monitor runs instead (LUA-MODULE-MISSING).
After checking compatibility, install only from this firmware's original vendor feeds. Example: opkg update && opkg install lua lua-cjson libuci-lua libubus-lua libubox-lua
Verify using: lua -e "require('cjson'); require('uci'); require('ubus'); require('uloop')"
Do not use force flags, mass upgrades, foreign feeds, firmware flashing, firewall resets or computer network changes. Do not start Auto or accept terms for me. Reload readiness and verify a fresh result, not only installer exit. Report PASS/FAIL/BLOCKED/UNKNOWN and remaining checks.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/INSTALL.en.md
```


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Lua: install or repair.
A required router check failed or is unknown.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="dependency-DEPENDENCY-IP"></a>
## ip: install or repair

A required router check failed or is unknown.


ip · DEPENDENCY-IP

Inspects interfaces and policy routes. Keep the matching vendor package; do not remove networking packages to force a replacement.

Install manually

Connect to the correct router, check firmware and free space, preserve a verified private backup. Use only the original matching vendor feeds. Run opkg update only when package lists need refreshing. Never run opkg upgrade or use force.

```text
opkg install ip-full
```

Verify the result

```text
ip -Version
```

Reload the page and reopen Router readiness (Settings → System and diagnostics; Console: System tab); require fresh evidence. A failed or stale check remains unverified even after a successful install command.

Let ChatGPT/Codex or Claude do it

Use an agent with a terminal and router access. This prompt addresses only this check; it does not authorize other network changes.

```text
On the specific router I identify, diagnose and repair this failed application check: DEPENDENCY-IP — ip.
Start read-only: verify model/firmware, package feeds, actual failure and free space. Preserve a verified private backup. Use existing authorized access; never request secrets in chat.
Purpose: Inspects interfaces and policy routes. Keep the matching vendor package; do not remove networking packages to force a replacement.
After checking compatibility, install only from this firmware's original vendor feeds. Example: opkg install ip-full
Verify using: ip -Version
Do not use force flags, mass upgrades, foreign feeds, firmware flashing, firewall resets or computer network changes. Do not start Auto or accept terms for me. Reload readiness and verify a fresh result, not only installer exit. Report PASS/FAIL/BLOCKED/UNKNOWN and remaining checks.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/INSTALL.en.md
```


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: ip: install or repair.
A required router check failed or is unknown.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="dependency-RPC-PLUGIN"></a>
## Program plugin: install or repair

A required router check failed or is unknown.


Program plugin · RPC-PLUGIN

Connects this page to the installed application. Check the verified application package and rpcd registration; a Python package alone cannot repair it. Follow the installation prompt for a verified repair, without force flags.

Install manually

Connect to the correct router, check firmware and free space, preserve a verified private backup. Use only the original matching vendor feeds. Run opkg update only when package lists need refreshing. Never run opkg upgrade or use force.

This needs diagnosis/recovery, not an arbitrary additional package.

Verify the result

```text
ubus -v list homensai-vpn
```

Reload the page and reopen Router readiness (Settings → System and diagnostics; Console: System tab); require fresh evidence. A failed or stale check remains unverified even after a successful install command.

Let ChatGPT/Codex or Claude do it

Use an agent with a terminal and router access. This prompt addresses only this check; it does not authorize other network changes.

```text
On the specific router I identify, diagnose and repair this failed application check: RPC-PLUGIN — Program plugin.
Start read-only: verify model/firmware, package feeds, actual failure and free space. Preserve a verified private backup. Use existing authorized access; never request secrets in chat.
Purpose: Connects this page to the installed application. Check the verified application package and rpcd registration; a Python package alone cannot repair it. Follow the installation prompt for a verified repair, without force flags.
Verify using: ubus -v list homensai-vpn
Do not use force flags, mass upgrades, foreign feeds, firmware flashing, firewall resets or computer network changes. Do not start Auto or accept terms for me. Reload readiness and verify a fresh result, not only installer exit. Report PASS/FAIL/BLOCKED/UNKNOWN and remaining checks.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/INSTALL.en.md
```


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Program plugin: install or repair.
A required router check failed or is unknown.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="dependency-CA-BUNDLE"></a>
## Certificates: install or repair

A required router check failed or is unknown.


Certificates · CA-BUNDLE

Supplies trusted certificate authorities for HTTPS. Also check the router clock; never disable TLS verification to make a probe pass.

Install manually

Connect to the correct router, check firmware and free space, preserve a verified private backup. Use only the original matching vendor feeds. Run opkg update only when package lists need refreshing. Never run opkg upgrade or use force.

```text
opkg install ca-bundle
```

Verify the result

```text
test -s /etc/ssl/certs/ca-certificates.crt
```

Reload the page and reopen Router readiness (Settings → System and diagnostics; Console: System tab); require fresh evidence. A failed or stale check remains unverified even after a successful install command.

Let ChatGPT/Codex or Claude do it

Use an agent with a terminal and router access. This prompt addresses only this check; it does not authorize other network changes.

```text
On the specific router I identify, diagnose and repair this failed application check: CA-BUNDLE — Certificates.
Start read-only: verify model/firmware, package feeds, actual failure and free space. Preserve a verified private backup. Use existing authorized access; never request secrets in chat.
Purpose: Supplies trusted certificate authorities for HTTPS. Also check the router clock; never disable TLS verification to make a probe pass.
After checking compatibility, install only from this firmware's original vendor feeds. Example: opkg install ca-bundle
Verify using: test -s /etc/ssl/certs/ca-certificates.crt
Do not use force flags, mass upgrades, foreign feeds, firmware flashing, firewall resets or computer network changes. Do not start Auto or accept terms for me. Reload readiness and verify a fresh result, not only installer exit. Report PASS/FAIL/BLOCKED/UNKNOWN and remaining checks.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/INSTALL.en.md
```


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Certificates: install or repair.
A required router check failed or is unknown.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="dependency-CONFIG-STORAGE-FREE"></a>
## Writable configuration storage: install or repair

A required router check failed or is unknown.


Writable configuration storage · CONFIG-STORAGE-FREE

Settings need a writable filesystem and at least 1 MiB free; installation preflight separately needs 20 MiB. Read-only storage can have plenty of space but cannot save settings. Diagnose filesystem/recovery first; never automatically remount a production router, delete arbitrary files or reset it.

Install manually

Connect to the correct router, check firmware and free space, preserve a verified private backup. Use only the original matching vendor feeds. Run opkg update only when package lists need refreshing. Never run opkg upgrade or use force.

This needs diagnosis/recovery, not an arbitrary additional package.

Verify the result

```text
df -k /etc/config; cat /proc/mounts
```

Reload the page and reopen Router readiness (Settings → System and diagnostics; Console: System tab); require fresh evidence. A failed or stale check remains unverified even after a successful install command.

Let ChatGPT/Codex or Claude do it

Use an agent with a terminal and router access. This prompt addresses only this check; it does not authorize other network changes.

```text
On the specific router I identify, diagnose and repair this failed application check: CONFIG-STORAGE-FREE — Writable configuration storage.
Start read-only: verify model/firmware, package feeds, actual failure and free space. Preserve a verified private backup. Use existing authorized access; never request secrets in chat.
Purpose: Settings need a writable filesystem and at least 1 MiB free; installation preflight separately needs 20 MiB. Read-only storage can have plenty of space but cannot save settings. Diagnose filesystem/recovery first; never automatically remount a production router, delete arbitrary files or reset it.
Verify using: df -k /etc/config; cat /proc/mounts
Do not use force flags, mass upgrades, foreign feeds, firmware flashing, firewall resets or computer network changes. Do not start Auto or accept terms for me. Reload readiness and verify a fresh result, not only installer exit. Report PASS/FAIL/BLOCKED/UNKNOWN and remaining checks.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/INSTALL.en.md
```


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Writable configuration storage: install or repair.
A required router check failed or is unknown.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="router-preparation"></a>
## Persistent router preparation: inspect before changing

The row Router preparation (acceleration) in Router readiness is not done, or a PREP-… code is red or unverified. This is separate from installing application dependencies.

Read the actual model, firmware and the row Router preparation (acceleration) in Router readiness (Settings → System and diagnostics; Console: System tab); open each PREP-… code shown. The current profile is for prepared MT3000/4.11.0. Saved settings and loaded modules alone do not prove runtime readiness.

Before changing acceleration, stock VPN startup or DNS, preserve a verified private backup and the exact original values/files. Establish the specific preparation scope and undo procedure; do not copy another device's commands blindly.

Do not force-unload modules, remove drivers, disable a working DNS owner or alter computer networking. Recheck fresh status after the approved changes. A green preparation row does not start Auto or prove external LAN connectivity. The full operation/undo record is docs/ROUTER-PREPARATION.md in the project repository.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Persistent router preparation: inspect before changing.
The row Router preparation (acceleration) in Router readiness is not done, or a PREP-… code is red or unverified. This is separate from installing application dependencies.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="diagnose-all"></a>
## Cannot find the cause: complete AI diagnosis

No Help topic explains your symptoms or several parts fail together.


Ask ChatGPT/Codex or Claude to diagnose

The agent needs tools on your computer and router access. Copying runs no commands. Diagnosis does not authorize repairs.

```text
Find why HomenS.AI Auto VPN does not work, even if I cannot identify the right Help topic. Work systematically and perform available diagnostics yourself.

1. Ask for the symptom, expected result, when it began, target router and tool access. Do not ask questions already answered by available evidence.
2. Read project CURRENT-STATUS, installation and Help. Inventory actual model/firmware, installed/running versions, package integrity, services, logs, freshness and storage read-only.
3. Separate monitor errors, missing dependencies, stale UI/RPC, unconfigured pair, tunnel connection, selected traffic route, DNS/HTTPS failure, platform refusal and client-LAN proof. Router probes alone do not prove client internet.
4. Build a short hypothesis list. For each run the smallest read-only test that can support or reject it; retain timestamps/error codes and do not repeat irrelevant tests.
5. Inspect the matching Help topic and copied diagnostic prompt. If tools are unavailable, explain the limit and ask for one safe observation; never invent command output.
6. Produce a concrete minimal repair plan and rollback. Diagnosis does not authorize package/network/DNS/firewall/firmware changes, Auto Start/Stop, fault trials, Telegram messages or terms acceptance. Request the missing repair scope only when the evidence and concrete fix are ready.
7. After an authorized repair, repeat its actual failing check and verify fresh service/UI/configuration state. Preserve failed attempts and unrelated owner settings.
8. Report PASS/FAIL/PARTIAL/BLOCKED/UNKNOWN by area, known causes versus hypotheses, what changed, remaining limits and the next safe step. Never print credentials/full configs or claim a short/router-only test proves24hours/LAN/IPv6/hardware safety.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn
```


### Diagnostic prompt

```text
Find why HomenS.AI Auto VPN does not work, even if I cannot identify the right Help topic. Work systematically and perform available diagnostics yourself.

1. Ask for the symptom, expected result, when it began, target router and tool access. Do not ask questions already answered by available evidence.
2. Read project CURRENT-STATUS, installation and Help. Inventory actual model/firmware, installed/running versions, package integrity, services, logs, freshness and storage read-only.
3. Separate monitor errors, missing dependencies, stale UI/RPC, unconfigured pair, tunnel connection, selected traffic route, DNS/HTTPS failure, platform refusal and client-LAN proof. Router probes alone do not prove client internet.
4. Build a short hypothesis list. For each run the smallest read-only test that can support or reject it; retain timestamps/error codes and do not repeat irrelevant tests.
5. Inspect the matching Help topic and copied diagnostic prompt. If tools are unavailable, explain the limit and ask for one safe observation; never invent command output.
6. Produce a concrete minimal repair plan and rollback. Diagnosis does not authorize package/network/DNS/firewall/firmware changes, Auto Start/Stop, fault trials, Telegram messages or terms acceptance. Request the missing repair scope only when the evidence and concrete fix are ready.
7. After an authorized repair, repeat its actual failing check and verify fresh service/UI/configuration state. Preserve failed attempts and unrelated owner settings.
8. Report PASS/FAIL/PARTIAL/BLOCKED/UNKNOWN by area, known causes versus hypotheses, what changed, remaining limits and the next safe step. Never print credentials/full configs or claim a short/router-only test proves24hours/LAN/IPv6/hardware safety.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn
```

<a id="network-acceleration"></a>
## Auto blocked: hardware and network acceleration

Start reports HNAT, hardware acceleration or PREP-HNAT-CONFIG.

Disable network acceleration
GL.iNet → NETWORK → Network Acceleration

Turn Enable off and click Apply. Selecting Auto, Hardware or Software mode does not disable acceleration. Return here and check readiness again; Auto VPN needs a separate Start. Older firmware calls this menu Hardware Acceleration.
Open settings
GL.iNet instructions

If it is already off but the check still fails, open Router readiness (Settings → System and diagnostics; Console: System tab) and the code of the refusal for the exact failed check. Saved configuration and loaded runtime acceleration are checked separately.


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Auto blocked: hardware and network acceleration.
Start reports HNAT, hardware acceleration or PREP-HNAT-CONFIG.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="stats-retention"></a>
## How long statistics are kept and how much memory they use

You want charts and rankings to remember more or fewer days, or you worry about flash and memory.

Open Settings → History and memory (in the Expert group; Console: System tab).

Statistics collection: Work keeps only what is needed and saves flash; Diagnostics records in detail for a chosen period (24 h, 72 h, 7 or 14 days) and returns to Work by itself. Keep detailed history: 1 to 7 days; Live log entries: 1 to 2000.

Read the line below the fields: how much RAM and flash the statistics use now and how much flash is free.

Press Save. The history period and the live log change only with Auto off; saving then offers to stop Auto and never starts it again by itself. The router deletes statistics older than the period. Switching and Auto do not depend on this setting. Reset statistics… in the same section clears the counters and charts; old data is archived on the router.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: How long statistics are kept and how much memory they use.
You want charts and rankings to remember more or fewer days, or you worry about flash and memory.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="preparation-buttons"></a>
## Router preparation when Auto is turned on

Router readiness shows «Router preparation (acceleration)» as needed, or turning Auto on reports a PREP-… or PREPARATION-… code.

Where: Settings → System and diagnostics → Router readiness (Console: System tab). The page has no separate Disable buttons: turning the Auto switch on is your consent to the preparation Auto needs, and the router performs it itself before starting.

Each failed check that can be repaired without a router restart is fixed with the same reviewed writer as before: the app first preserves the original value privately, then changes only that setting and reads the result again. No VPN reconnect or automatic reboot occurs.

Startup switches do not stop a running service. SFE module autoload preserves the exact original file; live modules are not forcibly unloaded. Firewall offloading is saved without a firewall reload. When restart is required, Auto refuses with PREPARATION-RESTART-REQUIRED and remains blocked until a separate deliberate router reboot and fresh checks. Firewall flow offloading is not changed automatically: switch it off yourself as its code explains.

An uncertain reply is not success. Keep /etc/homensai-vpn/preparation-changes for recovery and inspect the actual state before another attempt. Unknown firmware, bindings, saved files or active recovery cannot be bypassed by turning Auto on again.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Router preparation when Auto is turned on.
Router readiness shows «Router preparation (acceleration)» as needed, or turning Auto on reports a PREP-… or PREPARATION-… code.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="website-response"></a>
## Three-site response: method and history

You want to understand the single displayed VPN response metric and gaps.

Every selected VPN checks the same three ordinary HTTPS addresses: Google generate_204, Cloudflare cdn-cgi/trace and Wikipedia. Fresh DNS, TCP, TLS and all HTTP response headers are timed. This is not full webpage rendering, ICMP, or the separate technical DNS/HTTPS health probe.

The displayed value is the arithmetic mean only when all three sites pass. A partial check shows coverage and no number; failures and timeouts are never zero and old metrics are never substituted. The value stays fresh for 1.5 × the measurement interval plus 15 seconds (60 s at a 30 s interval, 465 s at the 300 s of probe level 1) and is bound to the VPN generation.

Statistics follow the selected graph window. Mean is weighted by complete three-site cycles; minimum and maximum describe observed minute means. Missing periods and incomplete checks are not filled.

Storage follows the configured 1–7 days. Older deleted measurements cannot be restored. Wide views sample markers; lines and statistics use retained measurements. History starts when recording begins and is saved at the configured checkpoint interval.

Quality and ranking use these same complete website cycles. Resetting statistics sets a new counting boundary while preserving graph history. A lower mean is a recommendation, never permission to alter routes or enable Auto. Old event HTTPS measurements remain explicitly technical.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Three-site response: method and history.
You want to understand the single displayed VPN response metric and gaps.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="about-project"></a>
## About the program and the project

You want to know who made this program, why it contains so much science and where its ideas come from.

Why this project has so much mathematics, physics and biology. These experiments exist because the author, Serhii Khomenko, has always loved these sciences, even though they never came easily to him. That is why every idea is tested honestly: compared with the previous method in the simulator and on the router, and only what is really better is kept.

HomenS.AI Auto VPN, author and copyright holder Serhii Khomenko / HomenS.AI (homensai.com). Licence: HomenSAI Personal & Commercial Source License v1.0: source-available, free for private non-commercial use of the unmodified program; the licence text governs. Tested on GL-MT3000 with firmware 4.11.0.

Where the idea comes from. Tuning a threshold from a network's own history is a technique of large systems that ordinary home routers do not have: the phi-accrual failure detector (Cassandra, Akka, Hazelcast), anomaly detection in Amazon CloudWatch and Datadog, cake-autorate (OpenWrt), and TUF and Sigstore for signing releases. We took ideas, not their code.

Honestly: each method is known. In an offline search of open sources we did not find the same combination in one home router, but that does not mean nobody did it, and we claim no academic novelty for any single element. Our evidence is a simulator checked against one test router; samples are small and nothing is peer reviewed.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: About the program and the project.
You want to know who made this program, why it contains so much science and where its ideas come from.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="auto-adaptation"></a>
## Auto-adaptation and the master slider

You want to know how Auto learns your network, what the slider “Fast reaction ↔ No unnecessary switches” does and what the modes Advice, Auto and Manual mean.

The monitor keeps a short diary of your network (failed checks, outage lengths, response by hour, switches and unnecessary switches): about 3 KB a day in memory, saved to flash once a day, 30 days. Every night at 03:30, at the lowest priority, the advisor replays the past days through the same decision code that really runs, for different slider positions, and finds the position with the lowest cost: seconds of downtime plus a 20 s penalty for each unnecessary switch.

Advice (default): the recommendation is shown and you apply it with a button. Auto: the system moves the slider itself, by at most 0.1 at a time and at most once per 20 hours, never during an outage or a switch, and records every change with its reason. Manual: your own values (Custom), the advice is only shown. Auto will become the default for ordinary users only after a 7-day check of the advisor on the MT3000. A suggestion appears only if it saves at least 5 % and the window held at least 5 events; otherwise you see keep or not enough data.

Where: Settings → Auto-adaptation: failure reaction (expert); the Simple view has a card Auto-adaptation with the training. The page shows the chart (downtime per day against unnecessary switches per day), a table of all variables and Fine tuning. Safe limits are checked again by the router. None of this starts Auto.

Not yet verified on the router: the advisor over 7 days, the Auto mode and the slider positions away from the earlier measured ones. The figures shown (downtime, unnecessary switches) are simulator and replay estimates, not measurements.

Recovery time statistics keep an estimate and a guarantee apart. “P95 (estimate)” is the 95th percentile of the recorded sample itself; with fewer than 59 measurements it is shown as ≈P95, and with 19 or fewer it equals the maximum. A separate “P95 upper bound, 95 % confidence” appears only from 59 measurements: with 95 % confidence the true P95 is not above it. The number of measurements n is always shown; an empty value is shown as a dash, never as zero.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Auto-adaptation and the master slider.
You want to know how Auto learns your network, what the slider “Fast reaction ↔ No unnecessary switches” does and what the modes Advice, Auto and Manual mean.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="fine-tuning"></a>
## Fine tuning: when to leave, which outages to ride out, when to return

You opened «Fine tuning» under the master slider and want to know what its three knobs do and when to change them.

How it works: during an outage the model keeps estimating how likely it is a LONG one (then leaving for the reserve pays off) rather than a short one (then waiting in place is better). It leaves when that confidence reaches the first knob, treats outages up to the second knob as short, and returns to the primary when its confidence that the primary is healthy again reaches the third knob.

«How sure the model must be before it leaves» (developers: θ, 0.50–0.99). Bigger - it leaves later and only when almost sure: fewer needless switches, longer downtime on a real outage. Smaller - it leaves sooner: shorter downtime, more switches for small glitches.

«How many seconds of an outage count as short» (developers: dur_b, 1–15 s). Outages up to this length are ridden out in place. Bigger - fewer switches, but you feel such outages; smaller - the leave starts sooner.

«How sure the model must be before it returns» (developers: P(G), 0.50–0.99, never below the leave knob). Bigger - less back-and-forth but longer on the reserve; smaller - a sooner return, but the primary may fail again.

Situations: the internet blinks for seconds and the switches jump back and forth - raise the short outage to 6–8 s or the leave confidence to 0.85–0.90. Calls and games drop and the switch comes late - lower the leave confidence to about 0.70 and the short outage to 2–3 s. The primary fails again soon after the return - raise the return confidence to 0.95.

Any change detaches the values from the slider («Custom») and selects the mode «Manual»; the router checks the safe limits again at every save (codes ADVISOR-OUT-OF-BOUNDS, ADVISOR-PG-BELOW-THETA). The figures of the chart are forecasts of the offline model, not measurements of this router. These knobs belong to the detector of the «GL» mode (Auto); with «Own VPN» the failure is decided by the module (its rules are on Settings › Own VPN › Stops).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Fine tuning: when to leave, which outages to ride out, when to return.
You opened «Fine tuning» under the master slider and want to know what its three knobs do and when to change them.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="wan-and-server-keys"></a>
## Router has no internet (WAN-DOWN) and a changed VPN-server key

Auto shows WAN-DOWN or WAN-RECOVERING, or the page reports that a VPN server shows a different key.

WAN-DOWN means the router itself has no internet (not just a tunnel). Before, every check went through the tunnels, so both channels looked bad. Now the router also sends its own check around the VPN and reads the GL firmware verdict. If the evidence says no internet, Auto keeps the current route instead of jumping to the reserve; if the reserve answers, WAN-DOWN is not declared. After the internet returns Auto waits up to 30 s (WAN-RECOVERING) until the primary proves healthy, even when the reserve is healthy.

Other sensors only raise suspicion and never prove a failure: WireGuard events, and a tunnel that sends but receives nothing. The option wan_recover_grace (0 to 120 s, default 30) sets the wait after WAN returns.

Server key pinning: on the first good look the router remembers the key of each VPN server (WireGuard peer key, or the OpenVPN CA fingerprints) by profile and host name. If the same server shows another key, the event SERVER-KEY-CHANGED appears and the page offers Accept new key (Settings → System and diagnostics → Sensors). The default mode only warns; enforce, set over SSH, refuses a move onto the channel until you accept; leaving it stays allowed. A server change inside a provider pool is a new first use, not an alarm.

Not yet verified on the router: a real cut of only the router's uplink, the format of /proc/gl-kmwan/config, and key reading on the real provider profiles.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Router has no internet (WAN-DOWN) and a changed VPN-server key.
Auto shows WAN-DOWN or WAN-RECOVERING, or the page reports that a VPN server shows a different key.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="dead-servers"></a>
## Servers failing checks: how we know and what to replace them with

«Servers» or «How Auto performed» shows a server with the red mark «failing checks», or Telegram sent SERVER-FAILED-REPEATEDLY (VPN-SRV-070; the old SERVER-DEAD, VPN-SRV-057, is invalid since 2.1.0-alpha12-70: it claimed a dead server, while the evidence does not establish the cause).

The router keeps a health record of every server of every channel (WireGuard peers and OpenVPN profiles) on the flash: when it last worked, how many checks it failed in a row and the evidence. A server is marked «dead» (the code says what is known: it failed its check several times in a row, the cause is not established) after the number of failures in a row set in «Channels» → «Consider a server dead after failures in a row» (default 3). One success - a test handshake answered, a verified change or a passing channel check - brings it back (SERVER-ALIVE-AGAIN, VPN-SRV-060).

«How we know» lists the evidence, each with its code: WG-SERVER-SILENT (VPN-SRV-063) - ping may answer, but not one packet came back to a test handshake from a temporary interface (decided after two attempts, window up to 12 s); WG-SERVER-LOADED (VPN-SRV-064) - only cookie replies (server under load); WG-SERVER-NO-HANDSHAKE (VPN-SRV-050) - after a change no handshake within 20 s; OVPN-SERVER-AUTH-FAILED (VPN-SRV-054), OVPN-SERVER-TLS-FAILED (VPN-SRV-055), OVPN-SERVER-NO-CONNECT (VPN-SRV-056) - read from the OpenVPN lines of the system log after a failed change. Older records may still show WG-SERVER-NO-ANSWER (VPN-SRV-052, invalid, replaced by 063) and WG-SERVER-HOST-SHARED (VPN-SRV-053: since 2.1.0-alpha12-70 a host held by another channel of ours is no failure of the server and does not count). Click a code to open its description.

The recommendation SERVER-DEAD-REPLACE (VPN-SRV-058) names up to three servers of the same channel that the product has seen working within a week, or that answer ping (marked «not checked by a handshake»); the same country first. Other countries are offered only when the lane of this channel allows them (free route). Without a replacement: SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059).

Auto never deletes a server from the GL configuration: replace or delete it yourself in the GL.iNet panel → VPN. Telegram reports a server failing checks at most once a day per server, with the code, the numeric code and the evidence.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Servers failing checks: how we know and what to replace them with.
«Servers» or «How Auto performed» shows a server with the red mark «failing checks», or Telegram sent SERVER-FAILED-REPEATEDLY (VPN-SRV-070; the old SERVER-DEAD, VPN-SRV-057, is invalid since 2.1.0-alpha12-70: it claimed a dead server, while the evidence does not establish the cause).
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="account-sessions"></a>
## VPN account connections: limit, other devices, sign-in refusals

«Servers» shows «Account connections: used N of M», or the log / Telegram shows ACCOUNT-SESSION-BUDGET-FULL (VPN-SRV-069), ACCOUNT-SESSION-LIMIT-SUSPECTED (VPN-SRV-066) or OVPN-AUTH-RETRY-PAUSED (VPN-SRV-067).

A VPN provider account allows a limited number of simultaneous connections (NordVPN: 10). The router counts its own: every enabled GL tunnel rule of the account (WireGuard and OpenVPN; test probes never count). Your other devices on the same account (another router, a phone, a laptop) are invisible to the router: set their number in «Channels» → «Change the channel pair» → «Used by other devices» (default 0). The account limit is «Account connection limit» (default 10). Used = ours + other devices; «Servers» shows both parts separately.

At the limit Auto opens no extra connection: the WireGuard test handshake (the only extra session) is skipped - ACCOUNT-SESSION-BUDGET-FULL (VPN-SRV-069) - and a server change goes without a probe (GL closes the old session first), its check after the change decides.

A sign-in refusal (OpenVPN AUTH_FAILED) is handled like the NordVPN client, for the pair and for the lanes alike: the first refusals keep the server, Auto pauses it for 120 s and retries (OVPN-AUTH-RETRY-PAUSED, VPN-SRV-067); only at «Exclude a server after sign-in refusals in a row» (default 3) the server is excluded for 30 min. Refusals from two different servers within 10 min, or a refusal while at most one connection is free, mean the account is busy: ACCOUNT-SESSION-LIMIT-SUSPECTED (VPN-SRV-066), no server is penalised and no new OpenVPN session is opened at once, a stepped retry follows: 5, 10, 20, then 30 min after the last refusal. Meanwhile a lane on OpenVPN tries no other server (its repair waits), and the GL OpenVPN client of a lane whose check fails is taken down for the pause (it would retry the login every ~7 s) and brought back after it: OVPN-AUTH-CLIENT-HELD (VPN-SRV-071); the pair tunnels are never taken down.

No verdict against a server is taken before the router clock is synchronised (SERVER-CHECK-CLOCK-UNSYNCED, VPN-SRV-065) or without an uplink. A tunnel that sends but receives nothing for 15 s (TUNNEL-DATA-SILENT, VPN-SRV-068) counts as failed, also in a lane whose OpenVPN interface stays «up».

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: VPN account connections: limit, other devices, sign-in refusals.
«Servers» shows «Account connections: used N of M», or the log / Telegram shows ACCOUNT-SESSION-BUDGET-FULL (VPN-SRV-069), ACCOUNT-SESSION-LIMIT-SUSPECTED (VPN-SRV-066) or OVPN-AUTH-RETRY-PAUSED (VPN-SRV-067).
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="external-causes"></a>
## External causes: provider check

«Servers» → «External causes: provider check» shows a problem on the VPN provider side, or the log / Telegram has a VPN-EXT code (VPN-EXT-001 … 007, numeric 005-016-001 … 007), or you want to choose how often the router checks the provider.

The «Provider check» slider (owner draft 22.11). Two ways to know: an ACTIVE check - the product itself tries to connect to a few servers of the provider (2-5 min, at most 6 login attempts, at most 1 extra connection at a time, with pauses so that it does not hit the limit itself): an exact answer «now», but it spends login attempts at the provider; WATCHING - the product does nothing extra and only remembers what it sees in normal work (refused logins, silent servers and so on) and notices repeating patterns: no login attempts spent, the answer appears when the problem shows itself. Steps: Manual (default) - only when you press «Check the provider now», 0 extra logins; Once a week - an active check every 7 days, at most 6 a week, «just in case»; Once a day - an active check once a day at night, when you use the network least (the quietest hour of the traffic history, else 04:00), up to 6 a day; Every 6 hours - 4 times a day, up to 24, when outages happen and you want to know when exactly; Every hour - 24 times a day, up to 144, a short investigation: it returns to «Once a day» by itself after 48 h (the countdown is shown) because frequent logins can trigger the provider limit themselves; ∞ (always) - constant watching without extra logins + one active check a day for reconciliation, up to 6 a day: recommended - you learn about problems at once and it is the gentlest towards the provider. ∞ means «I always look», not «I check without a pause»: exactly this mode spends NO login attempts; frequent active checks are the most intrusive. For every step: a check is skipped when the account is full, a pause after a refused login runs or there is no Internet - it retries at the next window. Memory: in ∞ the watching takes a small constant place (fixed size, it does not grow); on the other steps nothing stays in memory between checks.

The module only REPORTS. It looks at what the router already sees (server checks, refused logins, the account connections) and, on request, at a short active check. It never switches a channel, never changes a setting and never claims certainty: every message says «likely» and shows the numbers it is based on. It is not reported while your own internet (WAN) is down - then the cause is on your side.

The five provider patterns: A1 VPN-EXT-001 (005-016-001) PROVIDER-LOGIN-RATE-LIMIT - the provider likely limits how often or how many logins it accepts (refusals on several different servers in clusters, the account is below its connection limit); A2 VPN-EXT-002 (005-016-002) PROVIDER-ACCOUNT-SESSION-LIMIT - likely the account connection limit is reached (including connections of your other devices); A3 VPN-EXT-003 (005-016-003) PROVIDER-SERVER-SILENT-TO-KEY - a server does not answer our key while others answer; A4 VPN-EXT-004 (005-016-004) PROVIDER-SERVER-OVERLOADED - a server accepts the connection but is too slow or busy (cookie / overload); A5 VPN-EXT-005 (005-016-005) PROVIDER-WIDE-OUTAGE - many servers of one provider fail together while your WAN works.

The slider «Provider check» (saved at once, default «Manual»): Manual → weekly → daily → every 6 h → hourly → ∞. Manual: only the button. Weekly … hourly: an active one-shot check at that interval. ∞: continuous PASSIVE watching (no extra logins) plus one active check a day - the gentlest mode for the provider. The more often the active check runs, the more intrusive it is towards the provider: frequent logins can themselves look like abuse, so keep it rare unless you are investigating.

The button «Check the provider now» starts the one-shot check at any time (EXT-CHECK-STARTED VPN-EXT-006, then EXT-CHECK-FINISHED VPN-EXT-007): at most 6 attempts, one at a time, OpenVPN logins at least 30 s apart, never more than one extra account connection; it does not start at a full account connection limit or during the pause after AUTH_FAILED (it is then shown as skipped). It takes 2-5 minutes; the button is disabled while it runs, and the report with each attempt stays under «Report of the last check».

NordVPN sometimes refuses OpenVPN logins with correct credentials (AUTH_FAILED); this is a limit on the NordVPN side that cannot be fixed on the router. See the item «L-13 · NordVPN sometimes refuses OpenVPN logins (AUTH_FAILED) with valid credentials - provider side» in docs/KNOWN-LIMITATIONS.md (Russian: docs/KNOWN-LIMITATIONS.ru.md), and the topic «VPN account connections» here.

Known limitation L-13 (docs/KNOWN-LIMITATIONS.md, section «L-13 · NordVPN sometimes refuses OpenVPN logins (AUTH_FAILED) with valid credentials - provider side»): it explains VPN-EXT-001 (005-016-001) PROVIDER-LOGIN-RATE-LIMIT - the refusals come from the provider, the product cannot fix them, it only reports them and keeps working servers. The button «Check the provider now» is accepted at most once per 10 min; an earlier press gets VPN-EXT-009 (005-016-009) EXT-CHECK-TOO-SOON with the seconds to wait (each check logs in to the provider).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: External causes: provider check.
«Servers» → «External causes: provider check» shows a problem on the VPN provider side, or the log / Telegram has a VPN-EXT code (VPN-EXT-001 … 007, numeric 005-016-001 … 007), or you want to choose how often the router checks the provider.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="release-signing"></a>
## Signed releases, release chain and recovery codes

You install a package and want to know how its authenticity is checked, or you are the owner and lost the phone with the one-time code.

Releases are signed with the owner's key (Ed25519, the router's stock usign) and entered in the file releases/CHAIN.jsonl, where each record carries the fingerprint of the previous one: deleting or rewriting history breaks the chain. The router remembers the verified chain and refuses a rollback or a fork (CHAIN-DOWNGRADE, CHAIN-FORK). The record's hash is also anchored in Bitcoin through OpenTimestamps as a public proof of the date; confirmation takes hours.

For a user: compare the package hash and signature as written in the installation guide. The first installation trusts the keys inside the kit, so compare their fingerprints with an independent source (the release page).

For the owner: signing asks for a TOTP code from the phone. Without the phone use one of the 10 one-time recovery codes printed on paper (format XXXX-XXXX-XXXX-XXXX-CCCC; the last four characters catch a typo and a typo does not burn the code). Five wrong codes in a row lock the check for 10 minutes. Secrets can move to a new computer in an encrypted archive in the age format.

Not yet verified: the first installation of a signed package on the MT3000 with real keys (the lab used test keys). TOTP and the key store live in one Windows session, so this is procedural, not absolute, protection.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Signed releases, release chain and recovery codes.
You install a package and want to know how its authenticity is checked, or you are the owner and lost the phone with the one-time code.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-guide"></a>
## How «Own VPN» works: the whole guide with diagrams

You want to understand in one place how «Own VPN» of this version works: the order of the walk, the bridge and the expected time without internet, OpenVPN logins and sessions, the check without a login, the reserve provider, lanes, new providers, the GL admin note, the USB stick, the journals, the news, codes and Telegram.

The main thing in one minute. «Own VPN» is the mode in which the HomenS.AI module runs the VPN of the GL.iNet router itself instead of the GL VPN client. It takes the WireGuard and OpenVPN connections of your provider that are already set up in GL (it copies them and does not touch the GL settings) and keeps a pair: one tunnel carries the traffic, the other one is the spare. It is switched on after you have read and confirmed the warning; the button «Give control back to GL» returns everything as it was. The main promise: the traffic of your network never goes to the internet directly, past the VPN. The block (kill switch) is always there - during every switch and after a power cut (it comes up before the network). When no server works, the network waits without internet and the module keeps looking for a live server by itself. Auto (switching between two GL clients) is not used in this version and never starts by itself. Every event has a code like VPN-OWN-NNN, a numeric code 005-015-NNN and a plain explanation - on the page, in this Help and in Telegram.

The golden rule: the order of the walk. The module changes a server only when it is dead: three checks in a row without an answer, or 15 seconds in which the router sends and receives nothing. A slow but working server is not changed. The order in one sentence: first every live server of the same protocol, once each (known-dead servers are skipped, recently answering ones go first), then every live server of the other protocol of the same provider, then - if you chose a reserve provider - its servers by the same rule. A new round starts only when everything was tried. The first server that answers carries the network. One WireGuard server takes about 11 seconds (its handshake). An OpenVPN host takes longer: its login waits for the pace your provider allows (see the OpenVPN section). Codes: VPN-OWN-012 - a server change inside the channel; VPN-OWN-034 - the channel moves to the other protocol; VPN-OWN-159 - the walk of the failed channel is over.

The bridge and how long the network can be without internet. Bridge on (the default): when the carrying tunnel dies and the tunnel of the other protocol is alive, the network goes through the live tunnel at once (VPN-OWN-175) and the servers of the failed channel are walked behind it. When a server of the failed channel answers steadily for 60 seconds, the traffic goes back to it. You see a pause of seconds, not minutes. Bridge off is the «maximum protection mode» (strict walk): while the failed channel is walked the network does not move to the other protocol and waits without internet the whole time. A rough estimate: about 11 seconds for every WireGuard server and about 2 minutes for every OpenVPN host (at least 120 seconds between two logins), so 5 OpenVPN hosts are about 10 minutes. The page shows the estimate for your servers and settings right at the bridge switch (button «How it is counted»). The outage guard (bridge on only): when the network has had no working path for 180 seconds (time without the WAN does not count) and some server of the pair answered a check recently, the network moves to that server at once (VPN-OWN-543). Setting «At most this long without internet while a server is alive (outage guard)», 60-1800 s. When nobody answers, the kill switch holds the network and the module tests both protocols all the time: WireGuard by a handshake, 4 servers per 6 seconds in a circle; OpenVPN by the probe without a login, once a minute per host. The first server that answers gets the network at once (VPN-OWN-540, 541, 542). In the computer model the WireGuard recovery after the servers came back took 4 s (median) and at most 11 s; on the router the real time is written into the transition statistics (VPN-OWN-203).

OpenVPN: careful logins, pauses and sessions. A provider (for example NordVPN) limits how often one account may log in over OpenVPN and refuses logins that come too often (AUTH_FAILED). So the module logs in carefully; every time below is your setting in «Settings › Own VPN › OpenVPN»: • «Gap between OpenVPN logins» - 120 s: two logins of one account for any reason are never closer (VPN-OWN-243). • «OpenVPN logins per 10 minutes» - 6: the next login waits instead of being refused (VPN-OWN-174). • «Pause of an OpenVPN host after a failure» - 180 s: a host that failed not on the password (TLS, silence) rests; inside one walk every host is still tried once. • «Pause after a refused login» - 300 s: after a refusal of the provider new logins of the account wait 5 minutes, on repeated refusals 10, 20 and 30 minutes (VPN-OWN-111, VPN-OWN-113). Servers are not punished for it. • «Pause after an OpenVPN session closes before the next login» - 0-120 s, 0 (off) by default: wait after the previous session closed so that the provider lets it go (measured 01.12: a login a fraction of a second after the close was sometimes refused, 20-40 s later it was not). The value is the owner's choice. Sessions: by default one account has TWO OpenVPN sessions for the whole router (owner decision 02.12: NordVPN allows up to 10 devices; on 01.12 one was used, after a second permanent session of the same NordVPN account was once refused on the stand - set 1 if your provider refuses). Proton Free - 1, Proton Plus - 10. The number can be set: «Servers and lines» › the OpenVPN profile › «Sessions…» (1-20), or the common value «Simultaneous OpenVPN sessions by default». The sessions are given in order: the carrier of the pair, then the carriers of the lanes, then the spares. A spare OpenVPN without a free session does not log in: it stays down and its liveness comes from the probe without a login. Every lane carried by OpenVPN of the account needs its own session: when more are needed than allowed, the lower lanes wait without internet (VPN-OWN-583) and the page and Telegram say it once (VPN-OWN-587). Raise the limit if your plan allows it, or move the lane to WireGuard. The module never raises the limit by itself. Honest numbers: NordVPN officially allows 3 sessions in 10 minutes and 10 devices. Our measurements of 30.11.2026 on one account (OpenVPN UDP, GL-MT3000, GL 4.11.0): one login every 60, 100 and 180 seconds - no refusal (6 of 6, 6 of 6, 20 of 20); one every 30 seconds - the sixth login was refused. This holds only for that combination; Proton and other providers were not measured.

The OpenVPN check without a login (probe). To learn whether an OpenVPN host is alive the module sends it ONE packet - the first packet of a connection, signed with the key of the profile. A live server answers with its own first packet and the module checks the answer with the same key. No login and no password leave the router and no account session opens: for the provider this is not a login, it counts neither in the login pace nor in the device limit. Why: dead hosts no longer eat logins. The walk skips a host that is silent to a fresh probe (VPN-OWN-665) and spends logins only on hosts that answer. When every server is silent, the OpenVPN hosts are probed in rounds every 60 seconds and a login goes only to the first host that answered. The outage guard may take an OpenVPN host that answered a probe within the last 900 seconds. In the background every host is probed once a minute (the setting «Period of the background OpenVPN probe», ovpn_probe_every, 60 s by default). Calibration: silence alone proves nothing - a wrong profile key also looks like silence. So the module believes «the host is silent» only after a host of that profile has answered at least once; after every successful login a probe of the same host checks the key. If it does not match, the probe switches itself off for that profile and the walk goes on as before, with logins only (VPN-OWN-666). An answer of the probe is not «the host works»: only the real login decides. Setting «OpenVPN probe without an account login» (on by default).

The reserve provider: NordVPN → Proton and back. You can add a second provider (for example Proton) as the reserve. It keeps one tunnel up (WireGuard by default) without your traffic (VPN-OWN-567) and takes the network only when EVERY live server of BOTH protocols of the main provider was tried: VPN-OWN-561 - the main provider is exhausted, VPN-OWN-560 - the network is on the reserve. The move is instant - one route change, the kill switch stays. The way back is automatic: while the reserve carries the network the main provider is tested all the time; when its server answers steadily for 120 seconds the network goes back (VPN-OWN-563, Telegram). If the main provider fails again within 120 seconds, the network goes straight back to the reserve and the next window is twice as long, up to 960 seconds (VPN-OWN-564). When both are silent the network waits without internet, both are tested and the first one that answers takes the network (VPN-OWN-566). «Reserve as a bridge on a long outage» (on; acts only with the bridge on): when the network has been without internet for 180 seconds and the walk of the main provider is not over yet, the reserve carries the network as a bridge while the walk goes on (VPN-OWN-562). Proton Free gives ONE connection and the kept-up reserve takes it. Do not connect this Proton account from a phone or a computer, otherwise the reserve is refused (VPN-OWN-569). For the same reason the OpenVPN of the reserve logs in only after its WireGuard was taken down (VPN-OWN-568), and there is no bridge inside the reserve. The plan is set in «Reserve plan: simultaneous connections». How to add Proton: «Settings › Own VPN › Servers and lines» › «Upload files» - the WireGuard .conf file from your Proton account (for OpenVPN also the .ovpn file and the OpenVPN user name and password from the OpenVPN / IKEv2 part of the Proton account), «Save». Then press «Make reserve» at Proton in the block «Reserve provider» and «Save» again (VPN-OWN-572). The same provider as the main one cannot be the reserve (VPN-OWN-576). The limits of Proton were not measured: the move follows the general rules, there is no guarantee for Proton yet.

Lanes: chosen sites through their own tunnel. A lane sends chosen sites (domains, IPv4 addresses, subnets) through its own tunnel, apart from the pair - for example a bank through a server of the right country. Lanes come from the VPN rules of GL or are created on the page: «Lines and rules» › «+ New lane…» (VPN-OWN-662). Inside a lane the same golden rule acts: first the servers of its own channel; the move of a lane to the other protocol is off by default. «Hold the country» keeps the pair or a lane in its country. A lane uses the reserve provider only when this is switched on in its window (VPN-OWN-574, VPN-OWN-575). The guest network and the other networks of the router go through your VPN by default; the path of each network can be chosen. Every tunnel of a lane is a connection of your account. For OpenVPN this means: every lane on OpenVPN needs its own session of the account (see «OpenVPN: careful logins, pauses and sessions»).

A new provider from a .ovpn or .conf file and the provider profile. On the page «Servers and lines» › «Upload .ovpn / .zip» (or a .conf file for WireGuard) you can add servers of another provider or account. The module checks the file: addresses inside your local network and unsuitable profiles are refused. An OpenVPN file with a new profile creates a NEW account: the form asks for the service OpenVPN user name and password (not the e-mail and password of the account), VPN-OWN-580. The secrets are kept only on the router in a protected file; they never reach the page or the log. The provider profile: the provider is recognised by the certificate, the server names and the file name (NordVPN, Proton, Mullvad, other); the button «Provider…» changes it by hand (VPN-OWN-584). The profile shows the login pace, the session limit and the mark «measured / official / not measured». Mullvad switched OpenVPN off on 15.01.2026 - its .ovpn is marked (VPN-OWN-582); use its WireGuard .conf.

The GL admin pages: the note and the caught VPN buttons. While «Own VPN» runs, the VPN pages of the GL admin show a note on top: the VPN of the router runs through HomenS.AI «Own VPN», its state and the channels (protocol, server, country), and a button that opens «Own VPN» (VPN-OWN-600). The GL buttons that switch VPN on are caught: instead of raising a GL client under the module (it would change the routes), a window offers «Open Own VPN» or «Cancel» (VPN-OWN-603). The files of GL are not changed: the module adds its own small file to the GL web server and removes it when the mode is switched off, the package is removed or the firmware is upgraded (VPN-OWN-601). To let GL run VPN itself again - «Give control back to GL». Without any note - switch off «Show the note in the GL admin pages and catch its VPN buttons» (on by default).

The USB stick: journal, mirror, trust, PIN and the «Stick» page. A USB stick is optional; without it everything works. It holds the journals (7 days), a mirror of the settings and of the state, the recovery kit and the page HomenSAI/INDEX.html, which opens on any computer without the router and without a network. VPN keys, passwords, the Telegram token and the PIN are never written to the stick in plain text. Trust: a new or foreign stick is not used until you decide («Use» / «Do not use»), VPN-OWN-413 and VPN-OWN-621. Mode A (the default): a stick this router already trusted (it carries the router's signed mark) is taken by itself (VPN-OWN-620). Mode C: every new stick waits for your decision. A PIN of 4 digits protects the dangerous actions with the stick. It can be set only with Telegram set up: a forgotten PIN is reset by a one-time code that comes only to your chat (VPN-OWN-627). Five wrong PINs - a pause of 15 minutes, then longer. The check of the stick: the exFAT checker built into the GL firmware cannot repair. The module recognises this: it does not unmount the stick for nothing, does not loop and takes the stick as it is with a clear message (VPN-OWN-431). The button «Prepare stick» mounts it the way GL itself does. All of this is on the page «Settings › Stick».

The state journal to the millisecond and how long it is kept. The module writes every event (server change, attempt, check, decision, error) at the moment it happens, and a full snapshot of all channels and servers on every change - with the time to the millisecond. From it the state of every server at any moment can be restored, for example after a power cut. Three identical copies: in the router's memory at once; in the internal flash not later than 0.05 s (within the wear budget); on the stick not later than 0.2 s. Retention: the internal flash keeps 2 hours while the stick copy works and 24 hours without a stick; the stick keeps 7 days (settings). A power cut during a write loses only the broken last line - it is recognised by its length and checksum (VPN-OWN-531).

The wear of the router flash. «Settings › System» › «Router flash wear (estimate)»: the most worn block and the average, from the erase counters of the router kernel, read once an hour, read only. On the MT3000 stand on 30.11.2026: the most worn block about 1 %, the average 0.3 %. Warnings: 70 % (VPN-OWN-536), 90 % (VPN-OWN-537), more bad blocks (VPN-OWN-538) - once each, also in Telegram. The module writes to the flash as little as it can: write budgets and journals on the stick.

Neuro: how the router's own small net learns. The button with the brain in the header opens the panel. The router checks its spare WireGuard servers every few minutes. Before each check a net of 6 neurons says how likely the server is to answer; after the check it learns from the real answer: did the server answer within 10 seconds. A check that was cut off, stayed unclear or ran during a fault test teaches nothing. This net decides nothing: it only learns. The order of the spare servers comes from the council of methods, see below. The picture replays the last real check, its time is under it. Blue = the net expects an answer, orange = a refusal, gold = it learns. «Who guesses better» compares the rule, the answer counter and the net on the last checks (up to 100): the smaller the mean error, the better. The rule itself gives no percent: it is worked out from its score of the server. The student (the next net) takes over only when its squared errors are at least 5 % smaller than those of the rule, the present and the former net. «What it has learned» shows how the forecast changes when one sign grows. «Download a copy of the net» saves what it has learned to a file (numbers only); «Load a copy» gives it back, for example after a reset. The router takes a copy only if it knows more than its own net. «Two teams of nets»: here every scientific method is a neuron. Team A works with constant parameters. Team B is its rival: for each method it keeps several copies with different parameters, and the copies that err less weigh more, so the parameter tunes itself. Both teams forecast the same events before the answer is known. Team B gets the word only when its lead is more than three times larger than the chance spread, and loses it when team A becomes better. The teams order the spare servers that are otherwise equal («Settings › Own VPN › Council of methods»). The second question, «does a real outage begin?» at the first lost probe, is only a forecast: nothing is switched by it.

The science shadow: which detection method would be better. The module declares «the server is dead» by its working rule (3 lost checks in a row). The science shadow runs other methods on exactly the same checks («3 of 5», EWMA, CUSUM on losses and on delay) and shows in the card «Comparison of failure detection methods» how many failures each one caught, how much earlier or later, how many false alarms and misses. The shadow never switches anything. It is on by default; «Start a comparison for 1 hour» gives a result after an hour (VPN-OWN-640, VPN-OWN-641).

News and the update check. A thin line under the header shows the news of the project and tells you that a new version is out. The module on the router reads two small files from the public GitHub of the project every 6 hours - only through the VPN, without the router number and without telemetry, only text up to 32 KB. Nothing installs by itself: the button «Update to …» only opens a window with the version, the changes and the checksum. By default only the stable channel is offered. It is switched off in «Settings › System › News and update check».

Error codes and Telegram. Every message has three parts: the code (for example VPN-OWN-560), the numeric code (005-015-560: 005 - the Auto VPN product, 015 - the «Own VPN» area, 560 - the number) and a plain explanation with what to do. A code is a link: press it and Help opens its explanation; the full list is «Help › Error codes» and the shared HomenS.AI error database. Telegram (if set up): the important events - the move to the reserve and back, «all servers silent», the return to GL, the flash wear, the stick - come through the VPN with the code, the numeric code and the explanation, plus the line of the mode. The look of the messages can be chosen (Compact, Lamps and blocks, Timeline).

Power cuts, the return to GL and what was verified. After a power cut the block comes up before the network, the mode goes on and remembers which servers failed and which provider carried the network (VPN-OWN-577). «Give control back to GL» keeps the block until the own VPN of GL answers. Verified on one GL-MT3000 with GL.iNet firmware 4.11.0, IPv4, by night test series with power cuts through a smart plug, server walks and the bridge on and off. Not verified: the MT6000 in continuous mode, IPv6 through the tunnel, plain OpenWrt on a real router, an external client in the LAN, a 24-hour run of this package, the limits of Proton and other providers.


Diagrams of this topic (drawn on the router page):

Diagram 1. The golden rule: in which order servers are tried after a failure.

Diagram 2. What the network sees after a failure: bridge on, bridge on with both protocols down (outage guard), bridge off.

Diagram 3. The OpenVPN sessions of one account: who gets a session first.

Diagram 4. One OpenVPN host: the probe without a login, then the login and its outcomes.

Diagram 5. The main and the reserve provider: the states and the moves between them.

Diagram 6. The state journal: three copies, how fast and how long.


### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: How «Own VPN» works: the whole guide with diagrams.
You want to understand in one place how «Own VPN» of this version works: the order of the walk, the bridge and the expected time without internet, OpenVPN logins and sessions, the check without a login, the reserve provider, lanes, new providers, the GL admin note, the USB stick, the journals, the news, codes and Telegram.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-vpn"></a>
## Own VPN: what the mode does and how to return to GL

You want the HomenS.AI module to run the VPN tunnels itself, or you want to know what changes when the mode is on.

Off by default. While it is off nothing changes: GL runs VPN as always.

The switch «Own VPN» / «GL» in the state band of «Home» (and the row «Mode» of «Settings › Own VPN › Mode and bridge») shows who runs VPN now: GL or the HomenS.AI module; the header lamp «Own VPN» is green only while a tunnel of the module really carries the LAN. The window «Own VPN» (button on «Mode and bridge») shows every value of the module

To enable: press «Own VPN» on the switch. The first time the window opens: tick «Allow «Own VPN»», read the warning and press «I have read it and confirm», then press «Enable «Own VPN»» (a running Auto is stopped after a question). Only the owner does this; the program never ticks or confirms it for you

Auto is off in this version (VPN-INST-187 (005-003-187) — Auto is off in this version): the mode never runs together with Auto, and giving control back to GL never starts Auto. An Auto left running by an older version is stopped after a question before the mode is enabled; the module itself never stops Auto: an enable while Auto runs is refused with VPN-OWN-047

The firmware is used as shipped, nothing is installed on the router. Verified: GL.iNet MT3000 and GL.iNet MT6000 (by its read-only facts of 27.11), firmware 4.11.0 (the board, the version and the pinned /etc/init.d/vpn-client are checked at every start; another board or version is refused with VPN-OWN-044 / VPN-OWN-045). The stock GL 21.02 firmware has no NAT in nft, so the masquerade into the tunnels and the DNS redirect of port 53 sit in two own iptables chains (HV_OV_POST, HV_OV_DNS); the kill switch, the marks and the counters stay in nft. The choice is made by a check at the start and is shown in the status and as VPN-OWN-153. If GL reloads its firewall and wipes them, the next tick of the module puts them back; «Give control back to GL» removes every rule the module added. Without any working NAT the mode is not enabled (VPN-OWN-154). In this variant a DNS query over IPv6 to the router itself is not redirected (IPv6 from the LAN to the internet stays blocked).

While the mode is on the tunnels have ONE owner: the module. GL VPN client is switched off by its own settings and GL own switching scripts (tunnel-switch.sh, vpn-failover-watcher.sh) must not compete. The hotplug of GL that starts its switching when a GL client goes down (99-vpn-client-tunnel-switch) is moved out when the mode is enabled and put back when you give control back to GL (reversible, kept on flash); the product itself does not touch the GL profile files while the mode is on. What in GL gets in the way, the module takes over and switches off in GL (owner decision 24.11), reversibly and with «how it was» recorded in the copy on flash. When the mode is enabled (VPN-OWN-156): the switching hotplug is moved out; the GL clients do not start by themselves and are down; the vpn-client autostart is off - with it the vpn-failover-watcher.sh watcher and the tunnel-switch.sh launches stay silent; the GL routing rules (route_policy) are off by the own GL switch (route_policy.global.enabled=0 and one run of rtp2.sh) - the packet marks, ip rules, DNS conntrack zones and the dnsmasq pair of every GL client no longer run or use memory and CPU; the marker /tmp/run/vpn-client-booted is removed, so the GL rtp2.sh rebuilds nothing. The GL parental control, MAC block and base firewall are not touched. If GL brings any of this back (a firmware or GL package update, the VPN pages), the module notices it once a minute and switches it off again (VPN-OWN-157); the mode window shows what is taken and what came back. «Give control back to GL» brings everything back exactly as it was (the option and the marker before vpn-client starts) and checks «GL before = GL after»; a difference is named by VPN-OWN-158. On the return GL first brings its clients up (our tunnels carry the LAN all that time); when every client that was up when the mode was enabled is up, the return completes at once; after 60 s one client up is enough (GL has a working VPN tunnel) - the return completes, the late clients are named by VPN-OWN-162 and GL keeps bringing them up itself. The GL switching hotplug comes back right after that wait. If no GL client came up within 120 s, the return rolls back (VPN-OWN-038, VPN-OWN-139): the LAN stays on our tunnels. The «Give control back to GL» button answers at once (VPN-OWN-163), the return itself runs in the background for up to a few minutes; the window reads the state again by itself and shows the result in the line «Return of control to GL». The GL «how it was» copy is taken anew at every enabling of the mode; an old copy is kept only while GL is still in the state the module left it in (a return that did not finish). A GL script that already runs is not stopped: a switch in progress delays the enabling (VPN-OWN-048), and a running script or changed GL profile files are reported once per change (VPN-OWN-152). The module watchdog is not a cron job (GL runs its own crond): it is a second instance of the module service. The window shows what was found.

While the mode is on, the GL app, the GL cloud and the VPN pages of the GL interface do not control VPN; IPv6 from the network to the internet is blocked.

The module keeps the WireGuard and OpenVPN tunnels itself: a hot reserve, server changes without a break, the kill switch (no traffic past the VPN).

Every network of the router goes through the VPN (since -107): the module reads the networks from the GL settings (every firewall zone GL lets out to the internet: the LAN, the guest Wi-Fi, IoT, the clients of the router VPN server) when the mode is enabled and within one tick after every change in GL - a guest network switched on later is carried at once. By default each goes into the module tunnels like the LAN: the same kill switch, the DNS only through the module, IPv6 out blocked, the lanes act for it too. «Settings › Own VPN › Mode and bridge» sets the path of each network: through VPN (the default), direct (outside the VPN, only after you confirm the warning, VPN-OWN-411) or block (nothing leaves). The LAN is always through VPN. VPN-OWN-410 lists the networks and their paths; the return to GL removes every rule of these networks and changes nothing of GL.

OpenVPN runs the way the router allows it. The firmware GL 4.11 has openvpn 2.6.12 built without the management interface; the module checks this once per boot and at every import (VPN-OWN-168 shows management=yes or no) and then starts OpenVPN like GL itself: the login lies in a file readable only by the system in the router memory and is removed together with the process, the state is read from the process log, the liveness from the traffic of its tunnel and the module own check. A start does not delay the other channels: the WireGuard server walk keeps its pace while OpenVPN connects or fails. If openvpn is missing or rejects the start options (VPN-OWN-167), the import does not take the GL OpenVPN clients into the pair and the lanes: they run on WireGuard only.

For OpenVPN the module uses what GL already keeps on the router and changes nothing: the server list of the tunnel (/etc/vpn_profiles.d/profile<number>), the profile of every server of that list (/etc/openvpn/profiles/...: one host, ports 1231-1234, the certificate name of the server) and the login from the GL file (or from the settings of the GL client or group). One OpenVPN tunnel walks every server of its list; a profile with other keys is skipped (VPN-OWN-160). The login and the password stay only in the module secrets file in RAM and reach the OpenVPN process only through a file in the router memory that only the system can read and that is removed together with the process (since -73: the GL 4.11 openvpn has no management interface) - they are in no log and no state. The process checks the certificate name of the chosen server. The module checks the liveness of an OpenVPN tunnel itself every second (a probe through the tunnel and the byte counter): a dead tunnel is noticed within seconds, without the 180-second ping-restart wait of the NordVPN server. Two GL rules with the same site list (for example WireGuard «Ukraine» and OpenVPN «Ukraine + Romania») become one lane with two protocols (VPN-OWN-161).

If the warning text changes in a new version, the mode asks for the confirmation again (code VPN-OWN-130).

To return: the switch «GL» (or «Give control back to GL…» in the window). One question for every place: Auto is not started (it is off in this version), and with «Keep the block until the VPN of GL» (on by default) the network has no internet until the VPN of GL is confirmed. The return runs in the background for up to a few minutes (VPN-OWN-163); unticking «Allow «Own VPN»» while the mode runs is the same return, the permission is withdrawn only after it succeeded (VPN-OWN-325). While the block holds, «Own VPN» cannot come back at once (VPN-OWN-324). If the module fails, it hands VPN back to GL by itself

When a server fails the module works like the GL router: it first tries the servers of the SAME channel one after another in list order (a server known to be dead is skipped, a freshly live one goes first). It moves to another protocol only when no live server is left in the channel. The first walk after a failure is held neither by the account check nor by the guard against frequent attempts: every server of the channel is tried once, and only then does the pair move to the other protocol (the end of the walk is VPN-OWN-159). When nothing answers at all, the kill switch holds the network without a leak and the next rounds of the walk go with the account protection pauses. A channel you chose by hand is held as a channel, not as one server: if its server fails, the module changes the server inside that channel and does not return to the primary channel on its own.

The module behaves like the product (owner decision 23.11.2026). After an emergency switch it follows the product return policy (default «Keep the working channel»: it does not return to the primary on its own; «return when the primary is stable» and «priority channel» are read from the product settings). The order of the walk through the servers follows the product setting «server order» (the fastest first, or the list order). A failed server counts as tried for 30 minutes (the walk memory: it goes to the end of the queue, so the walk never returns to the server that just failed); a failed WireGuard server is also blocked for 30 minutes, while a failed OpenVPN host as a whole is held only 180 s (owner decision 30.11; setting «Pause of an OpenVPN host after a failure», ovpn_fail_hold, 60..1800 s). The walk after a failure has no count limit of its own: every server of the channel is tried before another protocol; only the pacing of the provider stays (one login per host per about 60 s, the session limit of the account) and the account protection pauses. A lane returns to its home country after 15 / 5 / 2 minutes (stable / normal / fast) and may use another country (not the stable one). The second channel of a lane is the GL rule with the same site list on the other protocol (VPN-OWN-161); the lane moves to it when every server of its first channel was tried and the lane setting «other protocol» is on. Since -72e FIX a server that just failed (or the one the tunnel died on) is taken again only when no server of the channel is left untried (then round after round: the one that failed longest ago first); the key and account check (VPN-OWN-094 / VPN-OWN-095) never starts while an untried server is left - the kill switch holds the LAN only when every one has failed. The module takes the server list of a WireGuard tunnel from the GL list of that tunnel (the same file /etc/vpn_profiles.d/profile<number> GL itself walks); servers of the same GL group that are not in the tunnel list are not used and are named by the code VPN-OWN-164. While a server of the channel not tried yet is being tried, neither the account check pause nor the guard against frequent attempts holds the walk (since the merged -72e).

Every limit in one place (since -73): each rule that can refuse, skip, delay, pause or end an attempt, a move to the other protocol, a return, a restore or a heal is in one table of the module ov_stops (the handshake waits, the probe thresholds, the handshake age, the counters, the guard against frequent attempts, the budgets, the account pauses, the clock rules, the exclusion of failed servers, the heal pauses). Each rule has a description, a value and a switch; the master switch stops.master=off turns every non-safety rule off at once, the flag stops.rules.<rule> turns one on or off. While the current protocol still has an untried server no rule stops the walk: a cancelled stop is logged with VPN-OWN-165 and the rule name, a switched-off rule with VPN-OWN-166. The safety rules (Kill Switch, no leaks, the plan lock, the rollback of a return to GL, the board and firmware check) are never switched off.

The return to the primary has its own budget (since -73): at most 3 returns per 10 minutes (rule budget_return, together with the return delay and the flap guard). Repairs of the spare member use the other budget (budget_optional), so they can no longer delay the return (before, with the storm guard off, the return could wait up to 10 minutes). A return held by its budget is logged as VPN-OWN-064 rule=budget_return.

The bridge (on by default): when the carrying channel fails and the tunnel of the other protocol is alive, the LAN goes through that tunnel at once while the servers of the failed channel are tried one by one behind it - the internet does not drop for the whole walk (without the bridge there is no internet for the whole walk: about 11 s per WireGuard server and about 2 minutes per OpenVPN server, because two OpenVPN logins of one account are at least 120 s apart). A live server of the failed channel found = the traffic goes back to it (VPN-OWN-034 bridge=back); none found = the other protocol stays the carrier (VPN-OWN-159 bridge=end). The start is VPN-OWN-175; the bridge is switched off by the setting «Bridge through the reserve of the other protocol» in «Settings › Own VPN › Mode and bridge» (then the old order: every server of the channel first, then the other protocol). Fast servers first (since -73): after every attempt the module updates its speed table of the servers (seconds to the first answer; a failure counts as 30 s; a moving average), so with the server order «the fastest first» fast servers move up and slow or failing ones move down; a never measured server sits between them. The table is kept on flash (at most every 10 minutes) and survives a reboot. The OpenVPN account pause after a refused login (AUTH_FAILED) survives a restart of the module too, so a restart never sends the refused login again at once. NordVPN limits the pace of logins: about 7 OpenVPN logins of one account in 10 minutes pass, more are refused even with the right password, so the module itself keeps at most 6 OpenVPN logins of the account per 10 minutes and waits instead of being refused (VPN-OWN-174, the rule ovpn_login_pace); WireGuard servers stop answering a key moved too fast (about 5 changes within a minute).

Hold the country (OFF by default for the pair and for every lane; page «Lines and rules» → «Hold the country…»): when it is on and the carrying server fails, only the servers of the held country are tried (both protocols, the usual order: every live server of its protocol first, then the other protocol); the bridge goes only to a tunnel of that country - if the live tunnel of the other protocol is in another country there is no bridge. A server without a country is never taken. If no server of the country answers, the traffic of the line waits without internet: the kill switch holds it, it never goes outside the VPN nor through another country, and the servers of the country are tried again calmly (a failed server is blocked for 30 minutes, the OpenVPN login pace and the account pause stay) - VPN-OWN-194. The separate setting «after N minutes allow leaving per the list» (off by default, N = 30 minutes unless you set another value) lets a line that waited N minutes leave to other countries in the order of its list (a lane: its «another country on failure»; the pair: its own list; empty = any country) - VPN-OWN-195. Time without the WAN does not count; after a reboot the wait starts again. When a server of the held country carries the line again - VPN-OWN-196; after a leave the line tries its own country again after the return delay (the pair: 120 s, a lane: by its character) by a normal server change, without cutting a working connection. A lane of the character «Stable» keeps its country as before: it may hold and wait, it never leaves. Switching off every server of the held country is refused (VPN-OWN-180 why=hold). The three notices also go to Telegram (code + decoding).

OpenVPN logins of one account are calm (since -82, owner decision 26.11; failures are rare, so nothing here is hurried): between two logins of the account there are at least 120 seconds (VPN-OWN-243, setting ovpn.login_gap, rule ovpn_login_gap; 0 or off = no gap) whatever the cause - a start, a host change, a restart of the host, a restart of the module, an owner edit, the bridge or a lane; on the stand on 26.11 NordVPN refused the fourth login within 70 seconds. The pace of at most 6 logins per 10 minutes (VPN-OWN-174) stays the long ceiling. A session that ended uncleanly (the process needed SIGKILL, the tunnel was dead or the process died by itself, a process of an earlier run was stopped) pauses new logins of the whole account for 60 seconds, never less than the gap (VPN-OWN-244, setting ovpn.unclean_pause, rule ovpn_unclean_pause): the provider may still hold the old session. A restart of the module costs no login: the live OpenVPN process of the earlier run is adopted after it proved to be the module's own (pid file, command line, run directory, device) and healthy (probes through it) - VPN-OWN-245; otherwise it is stopped and VPN-OWN-246 names why. No OpenVPN process is started while there is no internet (VPN-OWN-060), and attempts whose host never answered do not count into the pace. An OpenVPN member with a single host is never off for good: its host is tried again after 120 -> 300 -> 600 -> 1200 -> 1800 seconds (rule ovpn_self_retry, setting ovpn.self_retry); a host that died while the internet was down is not punished - the same host comes back when the internet returns.

An OpenVPN host that failed not on the password (TLS, silence) is not tried again for this many seconds (owner 30.11: it was 30 minutes). Three hosts can be checked in 10 minutes, so 180 s by default. In one walk every host is tried once; a new round takes a failed host again after this pause. The login pace (6 per 10 minutes), the gap between logins, the pause after a refused password and after SIGKILL are unchanged (VPN-OWN-127). 60..1800 s.

The OpenVPN later round (owner 01.12): when every host of the walk was tried already, a login to them again comes at most once per this many seconds after the account's last login, so the maintenance of a dead reserve never uses up the login pace and the next real outage does not wait. The walk of the untried hosts and the continuous testing are not held by it. 0 = off.

The pause after an OpenVPN session closes (since -111, owner decision 01.12; setting «Settings › Own VPN › OpenVPN» - «Pause after an OpenVPN session closes before the next login», ovpn.session_gap, rule ovpn_session_gap, 0..120 s, 0 by default = no wait as before): the module first closes the old OpenVPN session and only then logs in again (a server change of a tunnel, a restart, the reserve OpenVPN of the failover, the walk). Before ANY new login of the account it waits until this many seconds have passed since the last OpenVPN process of the SAME account exited (a clean stop or a killed process; each provider account separately) - the journal says VPN-OWN-586 (005-015-586) «waiting N s after the close of the previous session so that the provider lets it go» once per wait. Why: on the stand 30.11-01.12 NordVPN refused about one login per series (AUTH_FAILED) when the new login came 0.1-0.2 s after the close of the old session; with 20-40 s between sessions there was no refusal (measured 01.12: 0 s → refusals, 20-40 s → no refusals; the owner chooses the value after the experiment). The wait is not a failure: a host that waits stays untried and the walk does not end; with the bridge on the internet goes through the WireGuard tunnel meanwhile; the gap between logins (VPN-OWN-243) and the pace (VPN-OWN-174) still apply; the expected time without internet («How it is computed») adds it before every login. The exit time is kept only in RAM (no flash wear); after a reboot there is nothing to wait for.

The risk question for the OpenVPN login values (a12-108, owner 29.11): more than 6 logins in 10 minutes (ovpn_login_pace), 0 seconds between logins (ovpn_login_gap) or 0 seconds after an unclean end (ovpn_unclean_pause) take the account protection off - the provider may take frequent logins for password guessing or extra devices and block the account for a while. The page «Settings» asks before saving such a value; the module itself refuses the same value without that confirmation: VPN-OWN-464 (005-015-464), nothing is changed (a request of another page or a script). Save it on the page and confirm the question, or keep a safe value (6 or fewer logins, a gap above 0). NordVPN officially: at most 3 sessions in 10 minutes (Too many connection attempts -> wait 10 minutes); 6 is tested on the stand, 3 is by the NordVPN documentation.

The module does not need the GL VPN (since -73). On the first start it saves its OWN copy: the servers of every tunnel in the GL order, the WireGuard keys and the OpenVPN login (only in the protected file secrets.json, never in a log), the OpenVPN profiles, the lane lists and which sites go through which tunnel (VPN-OWN-170). From then on it runs from this copy: you may switch the VPN in GL off entirely, switch its tunnels and rules off or delete them - the own VPN keeps working (VPN-OWN-171 says that GL has no VPN data now). A GL rule that is switched off is still used as data (VPN-OWN-172). The module reads GL again only when you press «Update from GL» with the mode off (the copy is replaced; VPN-OWN-173 while it runs; an empty GL never erases the copy). With the mode on the copy is not changed; an optional comparison with GL (setting gl_sync: report or add, off by default) names a difference with VPN-OWN-169. The site lists of the lanes follow GL while GL has them (an edit in GL works at once and the copy is updated; setting gl_lists=copy - only the copy); a list deleted or emptied in GL is taken from the copy.

When the own VPN is enabled, the VPN in GL is switched off ENTIRELY (since -73), not only the parts that get in the way: the vpn-client autostart, every GL VPN client, every GL VPN rule (the GL pages show them off), the GL routing rules and its failover scripts (VPN-OWN-156 lists the items, rules among them); the per-client ip rules and dnsmasq instances of GL go with them (one network reload makes the kernel follow the GL config) and stay off after a reboot. The GL VPN rules kept in the network settings (novpn_to_main, vpn_leak_block, vpn_block_*_leak, main_static_net - the ip rules 6000, 9910, 9920, 800: a second GL kill switch under ours) are moved into the module file /etc/homensai-ov/gl-neutral/network-rules and come back exactly at the return (item netrules); the own kill switch of the module does not need them. On the return, if GL starts its own OpenVPN client, the OpenVPN of the module stops first: NordVPN refuses a second OpenVPN session of the account on the same server. If GL switches anything back on, the module switches it off again (VPN-OWN-157). The GL protection stays untouched: parental control, the MAC block list and the base firewall. «Give control back to GL» restores exactly what was on before, the same GL rules included; a difference is reported as VPN-OWN-158.

Lane addresses (since -81): the button «Lane addresses» (the own VPN window, the Home page and the Channels tab) opens the list of domains, IPv4 addresses and subnets of one lane. Edit it, load a .txt / .lst file or take the GL list; nothing is sent before «Save». The router checks every line again (no local networks, nothing wider than /8, at most 512 domains and 2048 subnets) and saves the whole list or nothing (VPN-OWN-170 how=edit - saved, VPN-OWN-189 - refused and why). A saved list belongs to you: GL files are not touched, the lane no longer follows the GL list, and «Update from GL» does not overwrite it. It is bound to the GL rule (tunnel number, protocol, name): for another rule it is not applied (VPN-OWN-190). «Return to the GL list» puts it away and keeps a copy.

Background check: every few minutes the module checks ONE spare WireGuard server of each working channel with a throw-away connection (handshake only, no traffic through it). It needs at least two free sessions of your account and never runs while a channel is failing. OpenVPN servers are never checked in the background. The page shows, per server, alive or dead and how long ago it was checked. A server found alive (VPN-OWN-148) is taken first without a trial; a server found dead (VPN-OWN-149) is skipped, with no penalty. Answers older than the freshness window count as unchecked. Since -72e FIX a server counts as dead by the background check only after 22 s without a handshake (was 11 s), and when a channel fails such a server is not left out of the walk: it is tried after the other untried ones.

One source of truth: the module follows the SAME settings as the product (Settings, Help «Smart return» and «Server change inside a channel»), it keeps no copies with other defaults. From the product it takes: the return policy (Keep the working channel / return to the primary when it is stable / priority channel), the order of the walk (server order), servers of the own channel first and its cap, the background check of the spare servers (on/off, period, freshness window), the character of a lane (stable / normal / fast) and, with it, another country and the return home after 15 / 5 / 2 minutes, the account session limit and the sessions of your other devices, and the network watchdog (option «reboot on a frozen network»). The module reads them when it starts and then once a minute; if the router cannot read a value, the module settings file is the fallback. The window «Own VPN» only SHOWS these values, change them in Settings.

Only two things are saved in the window «Own VPN» because the product has no setting for them: the number of spare servers per channel (1-2) and, for each lane, the move to another protocol (off by default; it acts in a lane with two protocols, VPN-OWN-161). A saved value is confirmed with VPN-OWN-150; the running module takes it at once (the other protocol of a lane and any value saved while the mode is off: at the next start of the mode); a value out of range or a copy of a product setting is refused with VPN-OWN-151 and nothing changes.

Every event of the mode has a code VPN-OWN-NNN with the numeric code 005-015-NNN; the table of tunnels shows the code with its decoding, the full card has the cause and what to do.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: what the mode does and how to return to GL.
You want the HomenS.AI module to run the VPN tunnels itself, or you want to know what changes when the mode is on.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-first-enable"></a>
## Own VPN: the first enable, step by step

You enable «Own VPN» for the first time.

Check the router: «Own VPN» runs only on a verified board and firmware (now GL.iNet MT3000 and GL.iNet MT6000, firmware 4.11.0; the MT6000 by its read-only facts of 27.11, checked again at every start; continuous-mode acceptance on the MT6000 is separate). Another board or version is refused with VPN-OWN-044 / VPN-OWN-045; the model cannot be chosen by hand.

Set up VPN in the GL panel first (GL.iNet → VPN → WireGuard or OpenVPN client). The module takes the servers, the keys and the login from GL once and then works from its own copy; one working WireGuard client and one OpenVPN client of the same provider are enough.

Press «Own VPN» on the mode switch in the state band of «Home» (or in «Settings › Own VPN › Mode and bridge»). The window «Own VPN» opens: tick «Allow «Own VPN»», read the warning, press «I have read it and confirm», then «Enable «Own VPN»». Only you do this; the program never ticks or confirms anything for you. If the terms of use are not accepted yet, they are asked first.

The enable takes up to a few minutes: the module switches the VPN in GL off entirely (reversibly) and brings its tunnels up. The header lamp «Own VPN» turns green when a tunnel of the module really carries the network (VPN-OWN-051). If GL is still switching its own tunnel, the enable waits (VPN-OWN-310) and the mode turns on by itself.

To go back, press «GL» on the same switch: GL runs VPN again with its own settings. Auto is not started (Auto is off in this version, VPN-INST-187). If the internet is gone, open the topic «No internet» - it has a part for «Own VPN».

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the first enable, step by step.
You enable «Own VPN» for the first time.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-servers-lines"></a>
## Own VPN: servers and lines

You want to see or change the servers of the module, add servers from files or take the changes made in GL.

The page «Settings › Own VPN › Servers and lines» shows the copy of the module: the main pair (the primary channel and a hot reserve of the other protocol) and every lane, each with its servers. Working servers are listed first, failing ones at the bottom.

A server is shown by its short host name and its country. With the setting «server order» = the fastest first, fast servers move up after every attempt; otherwise the GL list order is kept. A server can be switched off, but a line always keeps at least one enabled server (VPN-OWN-180).

«Update from GL» adds the new servers and lanes of GL to the copy and keeps your edits; «Replace the copy from GL» replaces the copy as a whole and keeps the previous one in a backup file (VPN-OWN-323). Neither button switches the mode on or off.

Files: WireGuard .conf and OpenVPN .ovpn (or a .zip of them) can be loaded. An .ovpn of the provider and account the module already has adds servers to it; an .ovpn of a NEW provider (Proton and others) or with another login creates a NEW OpenVPN account (since -111): the window asks for its OpenVPN login and password (see «Own VPN: a new OpenVPN account from an .ovpn file»). For NordVPN the .ovpn files are on nordvpn.com/ovpn; the service login and password are in the NordVPN account under «Manual setup» (they are not the e-mail and password of the account).

Provider auto-pool (setting «Provider auto-pool», on by default): the module sees which NordVPN cities (else countries) and protocols you use by your own servers and keeps up to «Auto-pool: servers per city and protocol» (10) more servers of each from the public NordVPN list - asked only through its own working VPN tunnel, never directly, without an account login; the account, the CA and the login are the ones of your servers. They are marked «from the provider auto-pool», walked after your servers (the golden rule and the OpenVPN login rules do not change) and checked all the time (WireGuard: VPN-OWN-149, OpenVPN: the probe without a login VPN-OWN-664); a dead server or one NordVPN retired is removed and replaced from the same city. The list is refreshed every 24 h (setting) and at once after a death; one summary line VPN-OWN-684, a failure VPN-OWN-685, switched off VPN-OWN-686. GL is never changed.

Technical names (tunnel and device names, address sets, server ids) are shown only in the folded block «★ for developers».

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: servers and lines.
You want to see or change the servers of the module, add servers from files or take the changes made in GL.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-lanes"></a>
## Own VPN: lanes - chosen sites through their own tunnel

You want some sites (for example a bank) to go through a server of a chosen country while the rest goes through the main pair.

A lane sends chosen sites (domains, IPv4 addresses and subnets) through its own tunnel; the rest of the network goes through the main pair. Lanes are taken from the GL VPN rules at the import and are shown as «Lane N · Country» or by their GL name.

The list of a lane is changed with the button «Lane addresses»: edit it, load a .txt / .lst file or take the GL list; nothing is sent before «Save». The router checks every line (no local networks, nothing wider than /8, at most 512 domains and 2048 subnets) and saves the whole list or nothing (VPN-OWN-170 - saved, VPN-OWN-189 - refused and why).

When the server of a lane fails, the lane first tries the servers of its own channel, like the pair. The move of a lane to the other protocol is off by default (window «Own VPN», VPN-OWN-161). «Hold the country» can keep a lane in its country (see that topic).

Lanes on the Home page: one card «Lanes» under the cards of the pair. The switch at the top right of the card has three views: «Table», «Tiles» (default) and «Map»; the choice is remembered in this browser. Above all views is one summary line: how many lanes carry, switch, wait for the block or are off. Working lanes stand first (by latency), lanes with a problem and switched-off lanes are at the bottom. Each code is shown as «VPN-OWN-NNN (005-015-NNN) — decoding». With 0 or 1 lane the card shows one short line and a link to «Servers and lines» instead of the views. The buttons «Switch off» / «Switch on» ask for a confirmation; «Switch…» opens the lane on the page «Servers and lines».

A lane can be removed from the copy of the module; nothing changes in GL (VPN-OWN-321). Every tunnel of a lane is one connection of your VPN account: keep the provider limit in mind.

A lane of your own: «Lines and rules» › «+ New lane…» creates a lane without a GL rule (VPN-OWN-662): a name, the sites (domains, IPv4, subnets - checked like «Lane addresses»), its tunnels (at most one WireGuard and one OpenVPN; or a new WireGuard tunnel from chosen servers, for example a server of another provider loaded as .conf), its place among the lanes and the move to the other protocol. It is created at once by its own command; a refusal writes nothing and names the reason (VPN-OWN-663). «Update from GL» never touches it; «Delete the lane…» removes it with its site list (VPN-OWN-321).

Remove an account: «Servers and lines» › WireGuard › «Remove the account…» next to the account. Only an account no server or tunnel uses (else VPN-OWN-661 names them: remove those servers first, in the same «Save» is fine). After «Save» the account and its private key are erased on the router from secrets.json and from the previous copy secrets.prev.json (VPN-OWN-660); the key is never shown or logged.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: lanes - chosen sites through their own tunnel.
You want some sites (for example a bank) to go through a server of a chosen country while the rest goes through the main pair.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-bridge"></a>
## Own VPN: the bridge and what switching it off costs

You want to know what the setting «Bridge through the reserve of the other protocol» does, or why the internet was gone for minutes during a server walk.

The bridge (on by default): when the carrying channel fails and the tunnel of the other protocol is alive, the network goes through that live tunnel at once, while the servers of the failed channel are tried one by one behind it (VPN-OWN-175). When a server of the failed channel answers steadily (60 s by default, «Back from the bridge after stable answers»), the traffic goes back to it.

«Steadily» means: the tunnel is not dead (dead = three lost probes in a row) and does not lose answers often. A single lost probe does not restart the count; two in a row or more than two of the last 20 probes start it anew (the rule steady_miss on the Stops list of the Own VPN page; off = any miss starts the count anew). The return to the primary channel (VPN-OWN-063) and a lane's return home are counted the same way. Why: the module's own probe loses single answers on a working tunnel too (stand 29.11: a miss about once a minute while a PC had no loss through the same tunnel), and the traffic used to stay on the bridge instead of going back to a working WireGuard. A tunnel that loses answers often still does not get the network.

Bridge off is the maximum protection mode (strict walk): the network never leaves through the other protocol while a channel is walked, so it can stay without internet for the whole walk. Right at the switch (Settings › Own VPN › Mode and bridge, the window «Own VPN», the first-run wizard) the page shows the expected time without internet for both positions: bridge on - «internet almost always; a switch ≤ N s» plus the outage guard when the module has it (at most the set time without internet while a live server exists); bridge off - «up to M min» = the OpenVPN hosts of the pair, one login after the other under the gap and the pace of logins, plus the WireGuard servers × one server step. The router computes it (status bridge_est) from the number of hosts and servers and the login rules it runs with, so a changed pace or host count changes the numbers. The steps come from stand measurements until the router has at least 5 transitions of a kind in its own statistics (VPN-OWN-203): then its p95 is used. The OpenVPN gap, pace and failed-host hold are your settings (section «OpenVPN»): the estimate always uses the values saved now. The button «How it is computed» shows the formula, the numbers now and the sources (the measurements).

Without the bridge the network has no internet for the whole walk (the kill switch lets nothing past the VPN). One WireGuard server takes about 11 s to try; one OpenVPN server takes about 2 minutes, because two OpenVPN logins of one account are at least 120 s apart (VPN-OWN-243). Walking five OpenVPN servers without the bridge can mean about 10 minutes without internet.

The bridge needs «Servers of the own channel first» (VPN-OWN-253). It is set in «Settings › Own VPN › Mode and bridge» and in the first-run wizard.

The bridge starts only when the carrying channel is DEAD. «Own VPN» does not change a working server for a «better» one (the GL Auto does; the module does not). A working carrying tunnel stays even if another server is faster. See the topic «Own VPN: the order of a failure (golden rule) and when a server is changed».

The outage guard (owner 30.11: no more than 3 minutes without internet while servers are really alive). Only with the bridge on. When the network has had no working path for this many seconds (time without the WAN does not count) and a server of the pair answered a check recently (the background or the continuous one, within the last 120 s, and did not fail a real attempt after it), the network moves to that server at once, like a bridge: the walk of the failed channel goes on behind it (VPN-OWN-543, 005-015-543). While the network is down, the continuous testing of the WireGuard servers runs beside the walk too. Nothing goes out past the VPN. OpenVPN hosts are not checked in advance (only by a login, at the pace of the account). 60..1800 s, 180 by default.

The bridge is not «always internet»: when no tunnel works at all, the kill switch keeps the network offline until a server answers (VPN-OWN-055).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the bridge and what switching it off costs.
You want to know what the setting «Bridge through the reserve of the other protocol» does, or why the internet was gone for minutes during a server walk.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-hold-country"></a>
## Own VPN: «Hold the country»

A line must stay with servers of one country (for example, a bank that allows only home addresses).

Off by default for the pair and for every lane; it is set on the page «Lines and rules» → «Hold the country…». When it is on and the carrying server fails, only the servers of the held country are tried (both protocols, the usual order); the bridge goes only to a tunnel of that country.

By default the line waits for a server of its country. Optionally it may leave to other countries after the set number of minutes without a live server of its country (VPN-OWN-195); while it works abroad VPN-OWN-260 says so, and when a server at home answers again it comes back by a normal server change.

Switching off every server of the held country is refused (VPN-OWN-180).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: «Hold the country».
A line must stay with servers of one country (for example, a bank that allows only home addresses).
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-walk-memory"></a>
## Own VPN: the walk memory on flash (codes 333-338)

The journal shows VPN-OWN-333…338 after a reboot, a power cut or a WAN outage.

During a failure the module remembers which servers it has already tried, which OpenVPN hosts are held and which servers are blocked. This walk memory is kept on flash, so after a reboot or a power cut the walk goes on where it stopped instead of starting from the first server again (VPN-OWN-333).

If the router was off longer than the walk memory (30 minutes) or the file is older than a day, the memory is not continued and the next failure walks every server anew (VPN-OWN-334). If the clock was not synchronised at the boot, the memory is aged by the real gap once the clock is synchronised (VPN-OWN-338).

A damaged file is not used: the module starts with an empty memory, nothing to do (VPN-OWN-335). A failed write (usually no space on flash) keeps the memory in RAM and is retried by itself; free some space if it repeats (VPN-OWN-336).

When the WAN drops, the server failures marked a few seconds before are withdrawn: they were caused by the outage, not by the servers (VPN-OWN-337). The login pace and the pause of the OpenVPN account are kept on flash separately and are respected after a reboot too.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the walk memory on flash (codes 333-338).
The journal shows VPN-OWN-333…338 after a reboot, a power cut or a WAN outage.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-glog"></a>
## Own VPN: the state journal - every state of every server, to the millisecond (codes 530-535)

You want to know what the module did and in which state every server, channel and protocol was at a given moment (for example after an outage or a power cut), or you see VPN-OWN-530…535.

What is written: EVERY event of the module (a server change, a transition, an attempt, a probe result, a decision, an error - the same line as in the journal, the code first) at the moment it happens, and a full snapshot of every channel, tunnel, server state and of the walk memory whenever it changes (for example when the probe of a tunnel stops or starts answering) and every 5 minutes with the probe quality. Every record has two times in milliseconds: since the router was switched on and the calendar time. From the snapshot and the events after it the state of every server at any millisecond is restored. «Every millisecond» does not mean a photo 1000 times a second: the state changes only at events, and 999 photos of 1000 would be copies of the previous one.

Where, at the same time, the same records: the RAM of the router at once; the internal flash within 0.05 s (each record is written and flushed at once while the wear budget allows: 30 flushes in a row, then one per second); the USB stick within 0.2 s (when the logs go to a stick). A power cut loses at most the last fraction of a second on the flash and on the stick; RAM is erased by any power cut, that is why there are the two other copies.

Why not literally «every millisecond to the internal flash»: the router flash would wear out in about three weeks (a flush takes about 1 ms, 1000 flushes a second is ~350 GB of flash writes a day), and its 16 MB would hold only two minutes of history. The journal as built writes each event at once and uses a fraction of a percent of the flash life in decades. Protection of the flash: over 4 MB in an hour the flash copy is flushed once per 10 s, over 8 MB nothing more goes to the internal flash until the hour ends (VPN-OWN-532) - this is only for a «storm» of events, RAM and the stick still get everything.

The format, «like a database without a DBMS»: files gNNNNNNNN.glog of at most 256 KB (1 MB on the stick) in the folder glog (RAM, the internal flash, <stick>/HomenSAI/<router>/glog). One record = one text line «#length mono_ms wall_ms boot pid.n type data CRC32» - it can be read with any text editor. A power cut during a write leaves a torn tail: the reader recognises it by the length and the CRC and skips it, every record before it stays (VPN-OWN-531); nothing is ever appended to a torn file, the writer starts a new one. The oldest files go whole when the size limit is reached.

Reading: on the router `lua /usr/lib/homensai-ov/lua/ov_main.lua --conf /etc/homensai-ov --ram /var/run/homensai-ov glog-at 2026-11-30T14:03:07.412Z` gives the state of every channel, tunnel and server at that moment (UTC) and the events after the last snapshot; without a time - the last 20 records. On a computer with the stick: `python ov_glog.py read <stick>/HomenSAI/<router>/glog --at 2026-11-30T14:03:07.412Z`. Both merge every copy (RAM, flash, stick) without repeats and check every CRC.

How long it is kept (owner 30.11): the copy on the internal flash exists to understand the state after a failure or a power cut, so it keeps only hours - 2 hours by default (glog_flash_hours, 1-48) while the copy on the USB stick works, 24 hours (glog_flash_hours_nostick, 2-72) when there is no working stick copy, because then the flash is the only persistent copy. The week of history lives on the stick: 7 days by default (glog_usb_days, 1-90). Files go whole when their LAST record is older than the window (a file is never cut in the middle, the file being written never goes, nothing goes by age before the clock is synchronised); the size limits stay the upper bound. The wear of the flash depends on how many bytes are written, not on how long they are kept: a short retention does not add writes. The page «Settings» shows the oldest record of every copy (RAM, flash, stick) in the status.

Settings (settings.json of the module, saved like the other settings of the page): glog 1 on (default) / 0 off; glog_flash 1 each record at once within the budget (default) / 2 once a second / 0 no internal flash copy; glog_flash_mb the size of the flash copy (16 MB by default, 1-64); glog_usb_mb the size of the stick copy (1024 MB by default, 16-8192).

The codes: VPN-OWN-530 (005-015-530) the writer of the flash copy started - nothing to do; VPN-OWN-531 (005-015-531) a torn tail after a power cut was skipped - nothing to do; VPN-OWN-532 (005-015-532) the hourly flash budget reached - look in the journal which code repeats many times a second; VPN-OWN-533 (005-015-533) a copy fell behind and missed records - check the medium; VPN-OWN-534 (005-015-534) a flash write failed - free space or make glog_flash_mb smaller; VPN-OWN-535 (005-015-535) the flash writer gave no sign of life and was replaced - if it repeats, the flash answers very slowly.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the state journal - every state of every server, to the millisecond (codes 530-535).
You want to know what the module did and in which state every server, channel and protocol was at a given moment (for example after an outage or a power cut), or you see VPN-OWN-530…535.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-glui"></a>
## Own VPN on the GL admin pages (codes 600-604)

You open GL's own admin page (192.168.8.1 or your router address) while «Own VPN» works, see the note «The VPN works through HomenS.AI «Own VPN»», a GL VPN button opened a dialog, or you see VPN-OWN-600..604.

What you see: on GL's VPN pages (VPN Dashboard, VPN Client: WireGuard / OpenVPN) a note above GL's page says that the VPN of the router works through «Own VPN», shows the state (working, switching on, handing control back to GL, no WAN, the module does not answer) and every channel: protocol, server, country; the button «Open «Own VPN»» opens our page. GL's start page (Internet) shows a small note in the corner. The language follows GL's language (Russian or English). When GL changes its page layout, the note stays (fixed at the bottom of the window); GL's page is never broken.

Why GL's VPN buttons open a dialog: while «Own VPN» controls the VPN, a GL VPN client switched on under the module would change the routes and could cut the internet (before -111 the module switched such a client off again within a minute, VPN-OWN-157, which looked strange). So the power button of a tunnel on VPN Dashboard and Start / Stop of a client config are caught: GL does not change anything, the dialog VPN-OWN-603 offers «Open «Own VPN»» or «Cancel». Other GL settings are not caught. To let GL control the VPN again: on our page press «Return control to GL» (or switch «Own VPN» off) - then the note and the dialog disappear within 15 s and GL's buttons work as usual. Without the note at all: «Settings» - «Show the note in the GL admin pages and catch its VPN buttons» off (on by default; off removes it at once, VPN-OWN-601 why=setting).

How it works and how it goes away: GL's own files are never changed. While the setting «Own VPN» is on, the module puts its file into GL's nginx include directory (/etc/nginx/gl-conf.d/homensai-glui.conf: GL's page is served as it is, with our script added only while the module controls the VPN) and its object homensai_ov into GL's rpc (the state for the note, only behind GL's login). Switching the setting off, removing the package or a firmware upgrade removes both (VPN-OWN-601); the firmware does not keep them anyway. The note holds no keys, passwords or server addresses - only names and countries.

The codes: VPN-OWN-600 (005-015-600) the note is installed - nothing to do; VPN-OWN-601 (005-015-601) the note is removed - nothing to do; VPN-OWN-602 (005-015-602) the note could not be installed (why: layout - GL's layout differs, nginx-test - nginx refused, reload, write, busy) - GL works as usual, only without the note, it is retried at the next start of the module service; VPN-OWN-603 (005-015-603) a GL VPN button was caught - use «Own VPN»; VPN-OWN-604 (005-015-604) the note got no state - log in to GL again or open «Own VPN».

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN on the GL admin pages (codes 600-604).
You open GL's own admin page (192.168.8.1 or your router address) while «Own VPN» works, see the note «The VPN works through HomenS.AI «Own VPN»», a GL VPN button opened a dialog, or you see VPN-OWN-600..604.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-indicators"></a>
## The indicators on Home and the «Status panel»

You want to see at a glance on «Home» which modes and settings are on now and where something needs attention.

Where: on «Home» right under the card «State» (in the view «F-1» - in the left column under it) - the card «Modes and settings». Each chip is a lamp, a name and a value. A green lamp - on, grey - off, amber with an amber edge - attention, red with a red edge - a problem, a dashed edge and «no data» - the router did not report it (a value is never invented). Problems and warnings come first, the others always in the same order. The line above the chips counts the problems, attention, on, off and no data.

Press a chip (mouse, or Enter / Space): the place of that setting opens - «Settings», its section, the row with its «?» explanation open and the link «More in Help». Chips without a row of their own open the code card (GL acceleration - VPN-OWN-049 (005-015-049)), a Help topic (router and firmware) or the code catalogue (error database). The tooltip shows the full value, the code with its numeric code and decoding and where the setting is. The same card full width, with the lamps of every channel (the pair: carrier and reserve; each lane with its server and protocol), the last problem codes with the link into the error database and the last internet loss: the menu item «Status panel» right after «Home» (its lamp shows the worst indicator).

What is shown: «Own VPN»; the bridge (on - the usual mode, off - the maximum protection); the OpenVPN probe without a login (period, calibration ok / failed); the OpenVPN sessions «need N / allowed M» (more than allowed - amber, VPN-OWN-587 (005-015-587)); the OpenVPN session pause (VPN-OWN-586 (005-015-586)); the OpenVPN later round; the lane spare repair; the lanes (how many, how many on OpenVPN, blocked - red); the reserve provider (ready / carries the traffic / does not answer, «reserve as a bridge after N s»); the outage guard (no internet longer than N s, only with the bridge on); GL acceleration (flow offload / HNAT: off - green, on - red); the router and firmware in the verified list; the note in the GL admin; the USB stick (writes, trust A / C, PIN); the state journal; the science shadow; news and updates; Telegram (all messages / only the internet losses / off); the internet losses recorded; the provider autopool; the error database (read / on demand); the block until the GL VPN; the continuous check; the server change by quality; the reboot on a hang.

The chips only show: they save nothing, never start Auto and never accept the terms. The values refresh with the rest of «Home» (the answer of the «Own VPN» module and the product settings).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: The indicators on Home and the «Status panel».
You want to see at a glance on «Home» which modes and settings are on now and where something needs attention.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-flash-wear"></a>
## Router flash wear (codes 536-538)

You want to know how worn the router flash is, the page shows «Router flash wear», or you see VPN-OWN-536, 537 or 538.

Where it is: «Settings › System» has the row «Router flash wear (estimate)» with a gauge: «~1 % (the most worn block) · on average 0.3 %» and, after two days, «+N erases a day». «Home» shows a chip only from 50 %. The numbers come from the UBI erase counters of the router kernel (debugfs, else sysfs), read once an hour, read only; a router without UBI (eMMC) shows no row.

What the percent means: the erase count of a block against the endurance set in «Router flash endurance (estimate)» - 30 000 erase cycles by default, a conservative estimate (the makers of such SPI-NAND chips usually state 60 000-100 000). UBI spreads the wear over all blocks, so the most worn block is the main number and the average shows the whole flash. The stand MT3000 (30.11.2026): the most worn block 297 erases (~1 %), on average 77 (0.3 %).

The codes: VPN-OWN-536 (005-015-536) - 70 % reached, a warning, said and sent to Telegram once; VPN-OWN-537 (005-015-537) - 90 %, critical, once: prepare a replacement router; VPN-OWN-538 (005-015-538) - more bad blocks than before: UBI took replacement blocks from its reserve. The module keeps which level it has said in a tiny file on the flash, written only when it changes.

What wears the flash: every write. The module writes as little as it can: the state journal flushes within a budget, the logs can go to a USB stick («Logs on a USB stick»), the walk memory and the statistics have their own write caps. How long a journal is kept does not add wear. Once a day the readings go into the state journal (a keyframe), so the trend can be read back later.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Router flash wear (codes 536-538).
You want to know how worn the router flash is, the page shows «Router flash wear», or you see VPN-OWN-536, 537 or 538.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-ovpn-account"></a>
## Own VPN: a new OpenVPN account from an .ovpn file (codes 580-584)

You want to add OpenVPN servers of another provider (Proton and others) or of another account on the page «Servers and lines», or you see VPN-OWN-580…584.

How: «Servers and lines» › «Load .ovpn / .zip». A file whose profile (certificate, TLS key, cipher, login) no OpenVPN account of the module has creates a NEW account: the preview marks its servers «new OpenVPN account: <provider>», and the window shows a form - the OpenVPN login and the password (masked). They are the service login and password for the manual setup, not the e-mail and password of the account (NordVPN: «Manual setup»; Proton: the OpenVPN / IKEv2 section; a Proton login may carry a suffix like +b:0 - the field takes any text). A file that carries its own login block needs no form. «Add to the draft», then «Save»: VPN-OWN-580 (005-015-580) says the account was created; its servers are its own list and join no line until you put the account into one.

Secrets: the login and the password go only into the module's secrets store on the router (a 0600 file); they never come back to the page, never go to a log, the status or a command line (the OpenVPN process gets them through its management socket). Each IPv4 of the file with its port and protocol is one server; a name in a remote line is resolved once, at the upload. Without the login or the password the account is not created (VPN-OWN-581, 005-015-581), nothing is written.

The provider profile: the provider is detected from the certificate, the server names and the file name (NordVPN, Proton VPN, Mullvad, another one); «Provider…» next to each OpenVPN profile changes it by hand (VPN-OWN-584, 005-015-584), with the Proton plan (Free / Plus). Each profile shows the login pace that runs now, the mark «measured: …» (NordVPN: 5 logins per 10 min, gap ≥ 60 s - NordVPN OpenVPN, 30.11.2026, -109, MT3000) or «not measured», and «a proposal awaiting the owner's decision»: until the owner decides, every provider runs with the pace of the module settings (6 logins per 10 minutes, at least 120 s between two logins).

Simultaneous sessions: the limit of one account is enforced - Proton Free 1, Proton Plus 10, NordVPN 2 (the owner's default 02.12; NordVPN officially allows 10 devices). A NEW session that would exceed it is not opened: VPN-OWN-583 (005-015-583), the member waits until another member of the account frees its session (checked once a minute); a host change of a running tunnel adds no session. With Proton Free the module never opens a second session of that account. Mullvad switched OpenVPN off on 15.01.2026: its .ovpn is marked VPN-OWN-582 (005-015-582) - use its WireGuard .conf.

OpenVPN sessions per account (owner 01.12, since -111: one, after a second persistent OpenVPN session of the same NordVPN account once made AUTH_FAILED on the stand; owner 02.12: two by default, NordVPN allows up to 10 devices): NordVPN and an unknown provider - 2 sessions, Proton Free 1, Plus 10. The module keeps it for the whole router: the pair's carrier first, then the lanes' carriers, then the spares. A spare OpenVPN member of the pair or of a lane holds no session when the account has none left - it stays down, its liveness comes from the probe without a login, and it logs in only when it must carry (the other session of the account is stopped first; while it waits: VPN-OWN-583). «Servers and lines» shows «OpenVPN sessions: n of m» for each account. The login timings are not changed (at least 120 s between two logins, at most 6 per 10 minutes).

The number of sessions is configurable (owner 01.12): «Servers and lines» › the OpenVPN profile › «Sessions…» sets 1-20 sessions for that account (empty = the provider value); «Settings › Own VPN › OpenVPN» › «Simultaneous OpenVPN sessions by default» (1-20, 2) is for an unknown or new account. Each line carried over OpenVPN of the account needs one session: the profile shows «needed N, allowed M». When N > M the pair carries first, the lower lanes wait (VPN-OWN-583) without internet and the page and Telegram say so once (VPN-OWN-587): raise the limit if the provider plan allows it, or move the line to WireGuard. The module never raises the limit by itself.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: a new OpenVPN account from an .ovpn file (codes 580-584).
You want to add OpenVPN servers of another provider (Proton and others) or of another account on the page «Servers and lines», or you see VPN-OWN-580…584.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-detector-shadow"></a>
## Detector science shadow: the comparison of the methods (codes 640-643)

You want to know which failure detection method would work better on your router, you see the card «Comparison of the methods», or the codes VPN-OWN-640…643.

What it is. «Own VPN» checks every tunnel with probes and declares «the server is dead» by its production rule (N lost probes in a row, 3 by default). The science shadow runs other methods on the very same probes: «3 of 5» (3 of the last 5 probes lost), EWMA (a smoothed loss share), CUSUM on the loss (the same method as in the GL mode with Auto) and CUSUM on the latency (the answers became slower). It also re-runs the production rule itself as a baseline - it must agree 100 %. The shadow only records; it never changes a decision, a probe or a server.

How to read the card (Settings › Own VPN › Journal › «Comparison of the failure detection methods»). Detected - how many production failures the method also caught (of all of them). Lead, s - on average how many seconds the method was earlier (+) or later (−) than the production detector. False alarms - the method said «dead», but the production detector saw no failure within 60 s (the traffic worked). Misses - the production detector declared a failure and the method raised no alarm within 60 s. «24 hours» and «N days» switch the period; «observed» shows how many hours the shadow ran.

How to run a test and a comparison. Nothing has to be started: the shadow is on by default and counts all the time. To compare over a given hour, press «Start the comparison for 1 hour»: the module begins within a second (VPN-OWN-640 (005-015-640)), after the hour the result is on the card («The last comparison») and in the journal (VPN-OWN-641 (005-015-641): per method detected / false alarms / misses and the mean lead). «Stop» ends it earlier. Failures need not be caused: the methods are compared on the real failures. «Export CSV» saves the tables and the events to a file.

Settings (Settings › System): «Detector science shadow» on (default) / off; «Keep the comparison of the methods» 1-30 days (7 by default). The load is small (a few hundred microseconds per tick for 16 tunnels on a computer); when a shadow step takes longer than 30 ms on average, it pauses itself for an hour - VPN-OWN-642 (005-015-642), the production detector is untouched. VPN-OWN-643 (005-015-643) - the statistics file was damaged, the statistics start anew (the VPN is not affected).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Detector science shadow: the comparison of the methods (codes 640-643).
You want to know which failure detection method would work better on your router, you see the card «Comparison of the methods», or the codes VPN-OWN-640…643.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-telegram-mode"></a>
## Own VPN: the mode line in Telegram messages

A Telegram message of the product has the line «Mode: …» and you want to know what it says.

Every Telegram message of the product has the same order of lines: first the line of the code (the code, its numeric code and the plain decoding), then the MODE LINE, then the text. A message with two languages (English, then Russian) has the mode line in each language. The mode line is read from files that already lie on the router; nothing is run and no network check is made when the message is sent. What cannot be read is written as «unknown».

When «Own VPN» is on, the block looks like this: the line «Mode: Own VPN», under it one line per fact with a dot: «• Protocol: WireGuard», «• Server: de901.example-vpn.test (DE, Frankfurt)», «• Internet via VPN: yes», «• Lines: 2», «• Speed: …». «Internet via VPN: yes» means that the device of the pair answered during the last 90 seconds; «no» means it did not. «lines» is the number of lanes of the module. The protocol is WireGuard or OpenVPN.

When GL leads the VPN, the block is «Mode: GL» with the lines «• GL VPN: wgclient2», «• Auto: off», «• Speed: …». If no GL client is up, it says «GL VPN: not up». Auto is not used in this version, so it says «Auto: off».

During a change of the mode the line says so: «Mode: transition — «Own VPN» is being enabled», «Mode: transition — returning to GL» or «Mode: transition — returning to GL, the block holds (waiting for GL's VPN)». If the mode file does not read, the line is «Mode: unknown — the «Own VPN» mode file does not read, the module block stays»: the block of the module keeps the network closed, nothing goes past the VPN.

The advice in a message is for the mode named in the mode line. When the router is in «Own VPN», you do not get advice about the settings of Auto. A message that does not fit the current mode is not lost: it waits and is sent when the mode fits and the reason is still there.

Example: «VPN-OWN-095 (005-015-095) OWN-ACCOUNT-SUSPECT — the last working server is silent (or there is none)», then the block «Mode: Own VPN» with its lines («• Protocol: WireGuard», …, «• Internet via VPN: no», «• Lines: 2»), then the text. A message from a test router starts with «[test]». Setup of Telegram itself is in the topic «Telegram reports do not arrive».

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the mode line in Telegram messages.
A Telegram message of the product has the line «Mode: …» and you want to know what it says.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="telegram-layout"></a>
## Telegram: the message layout (Compact, Lamps and blocks, Timeline)

You want to change how the Telegram messages look, or you want to know what the lamps and the timeline lines mean.

Settings › Telegram notifications has the setting «Message layout». It changes only how a message looks; the facts in it are the same. The default is «Compact». The choice is saved with the other Telegram settings and works from the next message.

«Compact»: the header, then one block per channel («when it came up · how fast»), the line «No internet», the list «Errors» (each with the code, its numeric code, the plain decoding and the count) and, last, the mode line.

«Lamps and blocks»: a lamp for every channel and every code. Green 🟢 — up and verified. Yellow 🟡 — up but degraded (losses or slow), or a warning code. Red 🔴 — down, or an error code. The sections are «Channels» and «Errors»; the footer is «No internet · power».

«Timeline»: lines in time order: the last sign of life, the power back, the codes, every channel up «after …», the internet through the VPN, and the result «Result: no internet …».

The notices of «Own VPN» about a power cut (VPN-OWN-380 (005-015-380)) and about the internet after the boot (VPN-OWN-491 (005-015-491) OWN-BOOT-ONLINE — the internet after the boot is restored) carry this timeline: every channel (when, which one — the protocol, the server, the country), how fast after the power-on (the router boot plus the VPN start), the error codes since the power-on and the last sign of life before the cut. The module writes that sign to the flash every 10 minutes while «Own VPN» runs, so «no internet» is an upper bound, «until …». A value that is not known says «no data» with the reason.

The hourly report in «Own VPN» mode shows the channels of the module (the GL channel lines stay only in the GL mode), the codes of the period, the internet uptime in % of the pair, the outages, and the transitions with their durations.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Telegram: the message layout (Compact, Lamps and blocks, Timeline).
You want to change how the Telegram messages look, or you want to know what the lamps and the timeline lines mean.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="telegram-loss"></a>
## Telegram: only when the internet disappears (VPN-OWN-669..672)

You want silence while everything works and a clear message after every internet loss: how many times, how long, why, what the system did.

Settings › Telegram notifications › «Which messages to send» - five levels (a12-112, owner 02.12.2026): «Only when the internet disappears» - one message per loss, nothing else; «Only errors» - only what needs your action or means the protection failed (all servers silent, the provider reserve down VPN-OWN-566, a failed return or enable, the DNS watchdog did not help VPN-OWN-695, the stick or the router flash, the session limit); «Reliability (brief)» (the default of a new install) - the losses + the errors + the power cuts and automatic returns + the daily, weekly and monthly summary (the reports «every N minutes» stay silent); «Normal» - all of «Reliability» + the provider and protocol switches and returns, the bridge, the DNS restarts (VPN-OWN-694), the mode on / off, all scheduled reports; «Detailed» (everything as before; an updated router without this setting keeps it) - every message, also each tunnel quality or speed signal, the country waits, the server list changes. The choice is saved with the other Telegram settings and works from the next round. Every message keeps its code, numeric code and decoding.

What «Only when the internet disappears» sends: one message after every internet loss that lasted at least the short-drop threshold (Settings › «net_min_s», 10 s by default). While the internet is down nothing can be sent (Telegram goes only through the VPN), so the message comes right after the internet is back. It names: «No. N today (M this week)», the start and end time, the duration, the cause in plain words with its code (VPN-OWN-670 (005-015-670) OWN-NET-BACK), the steps of the system with +mm:ss from the start (server changes with the server name, the protocol switch, the bridge, OpenVPN host attempts, the move to the reserve provider, the hand-over to GL), the final channel (tunnel, server, protocol) or «handed to GL», and how many short drops (shorter than the threshold) happened since the previous message. One message means one loss of the internet of the whole LAN (the pair): a lane that lost its internet at the same time is a section of that message (when it began, how long, why, its steps); a lane loss alone sends no message of its own - it is counted in the next one («Lane losses since the last message»).

Many losses in an hour: the module sends at most the hourly limit of such messages; the episodes over the limit are not lost - the next message carries all of them, one block per episode, under the line «N internet losses within the hour — summary» (VPN-OWN-672).

What stays silent in this mode: the periodic reports (hourly, daily, weekly, monthly) and every other notice (server changes, errors, news, boot notices and so on). Nothing is lost: all of it stays in the journal, on the page «Own VPN» and on the USB stick. What was silent is not sent later when you switch back to «All messages».

What always comes, in every mode, because you asked for it yourself: the one-time PIN reset code (VPN-OWN-627), the question about a new USB stick (VPN-OWN-621) and the answer to your reply, the confirmation of your own PIN and trust-mode changes, the two security alarms (too many wrong PINs, a foreign chat wrote to the bot), the reply to the «Send a test message» button.

Missing or damaged data: a value the module did not keep is shown as «no data», the message is still sent.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Telegram: only when the internet disappears (VPN-OWN-669..672).
You want silence while everything works and a clear message after every internet loss: how many times, how long, why, what the system did.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-usb-trust"></a>
## USB stick: trust, the PIN and Telegram (codes 620-635)

A new stick waits for your decision, you set or forgot the stick PIN, the Telegram bot asks about a stick, or you see a code VPN-OWN-620 … 635.

Why. «Own VPN» writes its logs, its state and the recovery kit to the USB stick you chose. From -111 a new or another stick is not used until you decide: nothing is written to it, it is not checked (fsck) and only its small mark file is read. The very first stick and a stick prepared on this page («Prepare the stick», you typed the word) are taken at once. The page «Settings › USB stick» shows the current stick, the waiting one, the trust mode, the PIN and the sticks the router saw (only the last 4 characters of a serial).

Trust modes. A (recommended, the default): a stick this router trusted before carries its mark HomenSAI/<router>/STICK-ID.json (an id and a digest made with a key that never leaves the router); such a stick is taken again by itself - VPN-OWN-620 (005-015-620). Any other stick waits - VPN-OWN-413 (005-015-413) and VPN-OWN-621 (005-015-621). C: every new or other stick waits, the mark is not used. The mode is changed on the page (with the PIN when one is set) - VPN-OWN-629 (005-015-629).

The PIN. 4 digits; it guards «Use this stick», «Forget the stick», the trust mode, «Prepare the stick» and «Safely remove» («Do not use» needs no PIN: it only lowers the trust). The router keeps only a salted hash of it; the PIN never goes to the stick, the journal or Telegram. Without a PIN these actions are confirmed by the page window only. A wrong PIN - VPN-OWN-624 (005-015-624) with the attempts left; a missing one - VPN-OWN-632 (005-015-632). 5 wrong PINs (page and Telegram together) - a pause of 15 minutes, every next pause twice as long up to 6 hours, VPN-OWN-625 (005-015-625); the pause survives a reboot. Set, changed, removed - VPN-OWN-623 (005-015-623); refused (no Telegram, not 4 digits, too many codes) - VPN-OWN-626 (005-015-626). The PIN checks run strictly one at a time, so many requests sent at the same moment never get more than 5 tries: a request that came while another check was running is neither checked nor counted - VPN-OWN-633 (005-015-633), repeat it in a few seconds.

Telegram. A PIN can be set only with Telegram configured: a forgotten PIN is recovered only there. «Forgot the PIN?» sends a one-time code of 8 characters to your chat (VPN-OWN-627 (005-015-627): 15 minutes, once, burnt after 5 errors, at most 3 an hour and 10 a day); type it on the page with the new PIN. With a PIN set, the bot asks about a waiting stick: REPLY (Reply) to that question message with the PIN to use it or «no» to refuse it, within an hour; only a reply to the question counts - a plain message, an answer to another message or a message sent when no question is open is not used (VPN-OWN-634 (005-015-634)), and a message with a PIN is deleted from the chat in every case; the message with the PIN is deleted from the chat, the answer is applied only to the stick that waits now. Only you are listened to: your own private chat with the bot (the chat id in the Telegram settings) and only messages sent by you in it; a group chat never gives commands (and a PIN cannot be set with a group chat: the reset code would be seen by every member); a message from another chat or another sender is never a command - VPN-OWN-628 (005-015-628). The question window follows the router uptime, not its clock, so a wrong clock before the time sync never opens it to old messages. Telegram goes only through the VPN.

A stick swapped while it works. Before every write the module checks that the stick in use is still the same USB device; another serial - VPN-OWN-622 (005-015-622): nothing more is written to it, the logs go to the router, VPN and the network are not touched, the new stick waits for you. «Safely remove» finishes the writes and unmounts the stick - VPN-OWN-631 (005-015-631). INDEX.html or the mark not written - VPN-OWN-630 (005-015-630), the logs go on.

INDEX.html. The stick carries HomenSAI/INDEX.html: a static page that opens on any computer without the router and without a network - the passport of the router and the stick, what the module keeps in which folder, the recovery steps (hs-recover.sh --check first, never a factory reset) and the section «Recovery with a neural network» with a ready prompt. No secret is kept on the stick in clear: VPN keys, passwords, the Telegram token and the PIN are never written there; the settings copy with secrets is only encrypted with your recovery phrase.

What this does not protect. The router is in your home and under your control: the PIN guards the actions on the router page and in Telegram, not the files on the stick, and not a router in the hands of someone with physical access and time. A 4-digit PIN is a gate with pauses, not an encryption key. The settings backup of GL / LuCI («Backup») holds the secrets of the module in clear - the VPN keys and passwords and the PIN hash (a 4-digit PIN is found from it offline at once): keep that archive like a password, never send it to anyone (Known limitations L-21); restoring a backup also replaces the PIN, so against an administrator of the router the PIN is only a speed bump. Request files of the page that a cut call leaves in the router memory are removed within two minutes - VPN-OWN-635 (005-015-635). Recommendation: set a PIN, keep the mode A, take new versions only from the official release.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: USB stick: trust, the PIN and Telegram (codes 620-635).
A new stick waits for your decision, you set or forgot the stick PIN, the Telegram bot asks about a stick, or you see a code VPN-OWN-620 … 635.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="news-updates"></a>
## News and updates: the news line and the check for a new version

You see the news line under the header, the button «Update to …», or you want to switch the news off.

What it is. Right under the header a thin line shows the project news: «IN PROGRESS» (orange) - a version is being worked on, «READY» (green) - a version is ready, with the button «Update to …», «IMPORTANT» (red) - security or a required action, «INFO» (blue). On a computer the text runs; the mouse over it or the keyboard focus stops it, ❚❚ pauses it, ☰ opens the panel «News and updates» (all news with dates, when and how it was checked, the source, «Check now»), ✕ hides the item in this browser (an «IMPORTANT» item only until the next page open). With «reduce motion» in the system and on a phone the text does not run: one item, ‹ › and a turn every 8 seconds. No news - no line.

Where the news come from. The module on the router (never your browser) reads two small files from the public GitHub of the project HomenSAI (news/news.json and news/latest.json) every 6 hours, when the page is opened after more than 6 hours, and with «Check now» (at most once a minute). Every file is checked strictly: at most 32 KB and 20 items, plain text up to 240 characters (no HTML), links only to github.com/HomenSAI and homensai.github.io; anything else is dropped, a broken file keeps the last good copy. The copy lives in the router memory and goes to the flash at most once a day.

Privacy: only through the VPN. With «Own VPN» the request goes through a live tunnel of the module; in the GL mode - only through a GL VPN client that is up. Without a live VPN nothing is sent at all (VPN-OWN-496 (005-015-496) why=no-vpn), never directly through the provider. The address of GitHub is looked up through the same tunnel. The request carries no router id, no version and no MAC, the program name is a generic one: GitHub sees only the exit address of the VPN.

The update. When a newer version of an allowed channel exists, the line shows «Update to …» and the module says VPN-OWN-497 (005-015-497) OWN-NEWS-UPDATE once per version (Telegram once, with the code and its decoding). The button only opens the window «Update»: the version, the changes, the date, the SHA-256 of the package and the signature state. Nothing is installed by itself. While the packages are not signed with the owner's key, the window warns and opens the link to the release only after «I understand the risks». By default only the stable channel is offered; Settings › System › «Offer updates» adds the alpha (test) versions.

How to switch it off. Settings › System › «News and the update check» - off: no line, no update check, no requests at all. On by default. The journal keeps VPN-OWN-495 (005-015-495) for a good fetch and VPN-OWN-496 with the reason (no-vpn, net, size, format, http) when a fetch failed.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: News and updates: the news line and the check for a new version.
You see the news line under the header, the button «Update to …», or you want to switch the news off.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-power-cut"></a>
## Own VPN: power cut during a transition and what is guaranteed after it

The power was cut (or the router rebooted) while «Own VPN» was being enabled, while control was returned to GL, or while a channel or a server was being changed; or you see VPN-OWN-380 (005-015-380) or VPN-OWN-381 (005-015-381) in the journal.

What the product guarantees after a power cut in ANY transition (enable, return to GL, hold of the block, change of the channel, change of the server): nothing goes to the internet past the VPN, only one mode is active (GL or «Own VPN», never both), and the router comes back to a working state by itself. This was checked by cutting the power in every kind of transition.

Every file of the module is written in the safe order: a temporary file, the data, a flush to the flash, a rename, a flush of the folder. After a cut you read either the old file or the new one, never a half-written one. Leftovers of an unfinished write are removed at the boot: VPN-OWN-381 (005-015-381) — the leftovers of an unfinished write to the flash were removed at the boot. Nothing to do.

The transaction journal: before a transition the module writes its BEGIN to the flash, after it the END. If the begin is there and the end is not, the next boot knows that the power went in the middle: VPN-OWN-380 (005-015-380) — a transition was interrupted by a power cut and the boot handled it. The line names the kind of transition (kind: enable, return-gl, hold, switch, server), the channel or the action (key), the time it began (since) and what the boot did (action).

What the boot does (the field action of VPN-OWN-380): return-gl — a cut during an enable or a return: the return to GL is finished and GL leads the VPN; continue — the mode was «Own VPN»: the module raises its tunnels again from the flash and the server walk goes on from the same place (VPN-OWN-333 (005-015-333) — the walk memory was restored from the flash); none — the mode was off, GL works as before; unknown — the mode file does not read, the block of the module stays; later — found later, not at the boot. The record stays in the journal and in the statistics as «interrupted by a power cut».

The boot guard: at the start of the boot the module closes the network BEFORE the WAN appears, so nothing leaks while the router starts: VPN-OWN-052 (005-015-052) — at the boot the kill switch of the module was set before the WAN appeared (LAN to WAN closed). If the block did not load in nft, it is set with iptables: VPN-OWN-387 (005-015-387) — the boot block did not load in nft and was set with iptables. The block stays until the path is confirmed: your tunnel or the VPN of GL.

The return to GL after a cut: an enable or a return that was cut is rolled back to GL. GL raises its VPN itself. The network waits without internet until the VPN of GL is confirmed (VPN-OWN-229 (005-015-229) — the block of the module is kept until the VPN of GL is confirmed, then VPN-OWN-230 (005-015-230) — the VPN of GL is confirmed). If the power went at an enable BEFORE anything was changed in GL, GL raises its VPN itself: VPN-OWN-386 (005-015-386) — a power cut at the enable before GL was changed.

A failed write of the journal: VPN-OWN-382 (005-015-382) — the transition journal on the flash was not written. The transition goes on as usual, only the record of a cut at that moment may be lost. Free some space on the router (System › Software) and check the flash. If the flash itself became read-only, see the topic «Own VPN: the router flash is read-only (388, 389)».

What to do: wait a few minutes after the router boots; the network may stay without internet until the tunnel or the VPN of GL is confirmed. Do nothing else: the boot has already brought the router to a safe state. If cuts happen often, check the power supply, the extension cord and the socket. The first refused OpenVPN login right after such a boot is also expected (VPN-OWN-378 (005-015-378) — the old session of the provider; see the topic «Own VPN: OpenVPN login refused after the control passes from GL»).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: power cut during a transition and what is guaranteed after it.
The power was cut (or the router rebooted) while «Own VPN» was being enabled, while control was returned to GL, or while a channel or a server was being changed; or you see VPN-OWN-380 (005-015-380) or VPN-OWN-381 (005-015-381) in the journal.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-flash-ro"></a>
## Own VPN: the router flash is read-only (388, 389)

You see VPN-OWN-388 (005-015-388) or VPN-OWN-389 (005-015-389), a banner «the module runs from memory», or «Own VPN» cannot be enabled, returned to GL or saved.

What it means: VPN-OWN-388 (005-015-388) — the router flash is read-only. The filesystem of the router (/overlay) switched to «read only» after an error, usually after a power cut during a write. This is a fault of the router storage, not of the VPN or the provider. You also get a Telegram message «the router flash became read-only».

What the program does: it keeps working from memory and does not restart in a loop. With «Own VPN» on, the Kill Switch and the tunnels stay and the servers are still walked. If the power went during an enable or a return, the block of the module keeps the network closed until the VPN of GL itself answers, then the block is lifted in memory only (VPN-OWN-230 (005-015-230) — the VPN of GL is confirmed, flash=ro). Nothing goes to the internet past the VPN.

Why some actions are refused: VPN-OWN-389 (005-015-389) — the return to GL or the enable was not run because the flash is read-only. The enable of «Own VPN», the return of control to GL and the saving of your settings must write settings of GL and of the module to the flash. A write that stops halfway would leave GL half switched off, so the module refuses it at once. The automatic return is not repeated. The settings you change now live only in memory and are lost at the next reboot.

How to repair the flash: first save the journal and a backup of the settings (the page «Backup»). Do NOT reset the router to factory settings. Flash the same firmware again with the settings kept (sysupgrade with the settings backup, GL.iNet MT3000: firmware 4.11.0). The write of the firmware recreates /overlay, and your settings come back from the backup. Then install the HomenS.AI package again and turn «Own VPN» on. Until the repair do not power the router off without need.

Check after the repair: VPN-OWN-388 does not appear again, the banner is gone, «Own VPN» can be enabled and the settings stay after a reboot. If the code comes back after a repair, the flash itself may be worn: save the journal and pass it to the developer.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the router flash is read-only (388, 389).
You see VPN-OWN-388 (005-015-388) or VPN-OWN-389 (005-015-389), a banner «the module runs from memory», or «Own VPN» cannot be enabled, returned to GL or saved.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-return-hold"></a>
## Own VPN: the return to GL, the hold of the block and a slow GL (460)

You pressed «GL» and the network waits for minutes, or you see VPN-OWN-460 (005-015-460), VPN-OWN-229 (005-015-229) or VPN-OWN-038 (005-015-038).

The return runs in the background and takes up to a few minutes (VPN-OWN-163 (005-015-163) — the button «Give control back to GL» is accepted). GL raises its VPN clients, and your tunnels carry the network meanwhile. The page shows the result in the line «Return of control to GL».

The hold (the setting «Hold the block until the VPN of GL», on by default): after the return the block of the module stays until the VPN of GL is confirmed. VPN-OWN-229 (005-015-229) — the block of the module is kept until the VPN of GL is confirmed. Then VPN-OWN-230 (005-015-230) — the VPN of GL is confirmed, the block is lifted. Until then there is no internet, and nothing goes past the VPN. You cannot go back to «Own VPN» at once (VPN-OWN-324 (005-015-324) — the return to «Own VPN» is not possible now); wait for the VPN of GL or press «Lift the block» (the network then goes as GL is set up).

A slow GL: VPN-OWN-460 (005-015-460) — the return to GL: the VPN of GL comes up slowly. GL needs time to raise its clients (the line says which step was late and how many seconds were waited). Before this version a return with a slow GL was rolled back after 120 seconds: VPN-OWN-038 (005-015-038) — the return to GL is not finished, and VPN-OWN-139 (005-015-139) — the return is not confirmed, and the mode went back to «Own VPN». Now, with the hold on, a slow GL belongs to the hold: the return is finished, the block stays and the module raises the VPN of GL again itself. The return NEVER rolls back into «Own VPN» only because GL is slow.

Real failures still roll back: a refused settings step, a command that failed, or a return WITHOUT the hold (then GL must carry the network before your tunnels go). In that case VPN-OWN-038 and VPN-OWN-139 are shown, your tunnels keep the network, and nothing is lost.

What to do: wait a few minutes; do not press the buttons again. If the VPN of GL does not come up for a long time, open the page VPN in the GL panel and check the client of GL. If the flash is read-only, the return is refused with VPN-OWN-389 (005-015-389) — the return is not run, the flash is read-only (see the topic «Own VPN: the router flash is read-only (388, 389)»). The Telegram message of this time says «Mode: transition — returning to GL, the block holds».

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the return to GL, the hold of the block and a slow GL (460).
You pressed «GL» and the network waits for minutes, or you see VPN-OWN-460 (005-015-460), VPN-OWN-229 (005-015-229) or VPN-OWN-038 (005-015-038).
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-networks"></a>
## Own VPN: every network of the router (guest, IoT, VPN-server clients) and its path (410-412)

A device in the guest Wi-Fi or another network of the router has no internet, or you want to choose how a network goes out: through the VPN, direct, or blocked.

Since version -107 EVERY LAN-side network of GL goes through the VPN, not only the LAN: the guest Wi-Fi, IoT, the clients of the VPN server of the router and every other firewall zone that GL lets out to the internet. The module finds them in the GL settings when the mode is switched on and within one tick after every change in GL. A guest network that you switch on later goes through the VPN at once.

The path of each network is chosen in «Settings › Own VPN › Mode and bridge»: «through the VPN» (default), «direct» or «block». The LAN always goes through the VPN. A network «through the VPN» is protected like the LAN: the same Kill Switch (no live tunnel — no internet), DNS only through the module, IPv6 to the outside closed, and the lanes work for it too.

«Direct» sends the network to the internet past the VPN: no Kill Switch, and your provider sees the address and the DNS. So the page asks you to confirm the warning. Without the confirmation the choice is not saved: VPN-OWN-411 (005-015-411) — «direct» for the network is not saved (no confirmation of the risk). The network stays on its previous path; choose «direct» again and confirm. «Block» lets nothing out of the network.

The line of the journal: VPN-OWN-410 (005-015-410) — the networks of the router and the path of each. It lists which networks go through the VPN (vpn), which are direct (direct) and which are blocked (block). Nothing to do.

If the settings of GL cannot be read: VPN-OWN-412 (005-015-412) — the GL network settings were not read (the file /etc/config/network or /etc/config/firewall). The module keeps the last known list of networks. A network that is not in that list does not go through the VPN and nothing leaves it (the block of the module); the LAN works as before. The module reads the files again every tick and the list updates by itself.

The return to GL removes all rules of these networks and changes nothing in GL. If a device in the guest network had no internet before, check the path of the guest network in the settings first, then the tunnels.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: every network of the router (guest, IoT, VPN-server clients) and its path (410-412).
A device in the guest Wi-Fi or another network of the router has no internet, or you want to choose how a network goes out: through the VPN, direct, or blocked.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-dns-watch"></a>
## Own VPN: DNS watchdog - the router DNS answers the LAN (694-697)

Sites do not open although the VPN works, or the journal / Telegram shows VPN-OWN-694..697.

«DNS watchdog» (Settings › Mode and protection, on by default): every 30 s the module asks the router DNS servers the LAN uses - the router dnsmasq on the LAN address (port 53), each GL dnsmasq instance GL redirects the LAN DNS to (ports like 2153 / 4153; they forward to AdGuard Home when it is on; asked only while the LAN DNS goes through GL, not while it goes through the module own DNS) and the module own DNS (port 5358: in the «Own VPN» mode the LAN DNS goes through it; it answers localhost itself). The only name asked is localhost (answered by the router itself, no internet needed, no query leaves the router). Any DNS reply means the server is alive.

If one of them does not answer 3 checks in a row while the module is otherwise healthy (the WAN is up, a tunnel answers, no internet loss is open, no server walk), the module restarts the DNS: VPN-OWN-694 (005-015-694) - /etc/init.d/dnsmasq restart, in the background (the owner decision of 02.12: normally the module never restarts dnsmasq); the module own DNS is restarted alone (own=stopped), the system dnsmasq is not touched. At most once per 10 minutes and 3 times per hour; then VPN-OWN-696 (005-015-696) - the watchdog pauses until the hour frees. The DNS is NEVER restarted because the internet or a tunnel is down.

VPN-OWN-695 (005-015-695) - the restart did not help (the same server silent 3 more checks; it is not restarted again until it answers once): reboot the router and check AdGuard Home / the GL DNS settings. VPN-OWN-697 (005-015-697) - it answers again after the restart (journal only). The restart, «did not help» and the pause come to Telegram with the code. Switch the watchdog off in the settings if you do not want it.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: DNS watchdog - the router DNS answers the LAN (694-697).
Sites do not open although the VPN works, or the journal / Telegram shows VPN-OWN-694..697.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-golden-rule"></a>
## Own VPN: the order of a failure (golden rule) and when a server is changed

A server of the pair or of a lane failed and you want to know what the module does and in which order, or why a working but slower server is not changed.

The golden rule in one sentence: when the server of a channel fails, the module FIRST tries every live server inside the SAME channel (the same protocol), each one once, and only when no live server is left there does it move to the OTHER protocol. A server known to be dead is skipped, a freshly live one is taken first. The end of the walk inside the channel is VPN-OWN-159 (005-015-159) — the walk of the failed channel is over: every server was tried, none answered.

Server changes in order: VPN-OWN-012 (005-015-012) — the server inside the channel is changed; VPN-OWN-034 (005-015-034) — the channel moves to the tunnel of the other protocol; with the bridge on, VPN-OWN-175 (005-015-175) — the bridge: the LAN goes through the live tunnel of the other protocol while the servers of the failed channel are tried behind it.

IMPORTANT: «Own VPN» changes a server ONLY WHEN IT IS DEAD. It has no change «for a worse server» that the GL Auto has. A server that carries traffic is kept even if it is slower than another one. A probe that did not pass while the tunnel still receives packets is not a reason to change it: VPN-OWN-091 (005-015-091) — the probe did not pass but the received bytes grow: the tunnel is alive. A tunnel is dead only after failed probes in a row (the setting «probes in a row», two by default), or when the router sends and receives nothing for 15 seconds. The liveness judge (since -130): a silent ping through the tunnel is only a suspicion. Then the module weighs the evidence in order: (1) no WAN - nothing is decided about the tunnel; (2) at least three of six dedicated probes (GNOME, Mozilla, Fedora, Cloudflare, Apple, Microsoft) return their expected responses through the tunnel - an active answer; one or two correct responses keep the current carrier until recheck and a reserve still needs an active answer; (3) data arrives through the tunnel that carries the LAN (at least 1 KB in 10 seconds - WireGuard takes no data without a live session) - the tunnel is alive however long the ping is silent; (4) all six sites failed on the network and the receive window is known and below the traffic threshold - the tunnel is dead; (5) otherwise unknown - the verdict waits for the site check at most 30 seconds, then the usual probe rule applies. If the module DNS temporarily cannot answer, the check can reuse a previous positive address for the same tunnel and peer for up to 120 seconds after its TTL. A cached address counts only after a fresh HTTPS response with a valid certificate and the expected response; a failed check of a cached address leaves the result unknown. Records: VPN-OWN-706 (005-015-706) - the tunnel works by the sites: a site answer counts as an answer like a ping (keeps the channel and counts for a way back); VPN-OWN-707 (005-015-707) - all six check sites failed on the network through the tunnel. For OpenVPN the evidence of traffic is the growing byte counter of its process. The «Switch here» button on the WireGuard card is the owner's command (since -130): when the chosen server does not answer or is paused, the module walks the other servers of that channel by the golden rule (fastest first, none paused) while the LAN stays on its carrier, and moves the LAN as soon as one answers - no internet loss. Records: VPN-OWN-708 (005-015-708) - the walk of the command goes on; VPN-OWN-709 (005-015-709) - the command is done; VPN-OWN-710 (005-015-710) - no server answered, the LAN stayed on its channel.

The same holds for the bridge: it starts only when the carrying channel is dead, and the return from the bridge happens when a server of the failed channel answers stably (by default 60 seconds). The order of the servers («the fastest first») only decides in which order the candidates are tried after a failure, not whether a live server is replaced.

When nobody answers (owner 30.11): every member of the pair is dead, the Kill Switch keeps the network offline without a leak - and the module does not wait: it TESTS both protocols continuously, because the internet can come back at any moment. Testing is separate from carrying: the WireGuard servers are checked in the background by a handshake only (a separate temporary interface, no login, no traffic of the network; by default 4 servers at once for 6 seconds, round after round, so 9 servers are all checked within about 18 seconds), and OpenVPN tries its next host at the login pace of the account (never faster than the pace allows; a refusal of the provider is respected). A pause of OpenVPN does not stop the WireGuard testing. The moment any server answers, the module moves to it at once (the carrying channel first, then the other protocol) - usually within a few seconds after the servers come back. Journal: VPN-OWN-540 (005-015-540) — the continuous testing started; VPN-OWN-542 (005-015-542) — a server answered, the move follows (VPN-OWN-012 / VPN-OWN-034); VPN-OWN-541 (005-015-541) — the testing stopped (recovered = the internet is back, wan = no WAN: the testing waits and goes on the moment the WAN is back). The time of the recovery is in VPN-OWN-203 (005-015-203) - the record of the transition, field seconds. The setting test switches it off. Details of the bridge are in the topic «Own VPN: the bridge and what switching it off costs».

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the order of a failure (golden rule) and when a server is changed.
A server of the pair or of a lane failed and you want to know what the module does and in which order, or why a working but slower server is not changed.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-auth-after-gl"></a>
## Own VPN: OpenVPN login refused after the control passes from GL (111)

Right after you turned «Own VPN» on (or went «GL» and «Own VPN» again) the first OpenVPN login is refused (AUTH_FAILED) and you see VPN-OWN-111 (005-015-111), and OpenVPN is silent for 5 minutes.

Why it happens: the OpenVPN client of GL held a session of your account at the provider. When the module takes over, the provider still keeps that session for up to a few minutes (the notice of the exit did not arrive). The first login of the module to the same host, or an account that is at its limit, is refused. This is not a wrong password and not a fault of the module.

What the module does: it does not log in to the hosts where the GL client just worked for 180 seconds: VPN-OWN-360 (005-015-360) — the login to the host of the GL client is postponed. A refusal on such a host in the first 360 seconds is the live session of GL: VPN-OWN-361 (005-015-361) — the refusal on the host of the GL client; the account is NOT paused, the host is postponed and the walk goes on to the next host. Other hosts are taken at once.

If the refusal still comes, the account pause starts: VPN-OWN-111 (005-015-111) — after a refused OpenVPN login new logins of the account wait longer and longer: 5, 10, 20, then 30 minutes (300, 600, 1200, 1800 seconds) after the last refusal. When different hosts refuse, it is VPN-OWN-113 (005-015-113) — logins are limited by the account or by the login rate; the pause is the same. The servers are NOT punished and not excluded, and working tunnels are not touched.

What to do: nothing. During the pause the network is carried by WireGuard (the bridge), so the internet stays. After the pause the module repeats the login by itself. Do not press «Enable» again and do not restart: every new login counts for the provider. If the code repeats for hours, check the login and the password of the service account and how many devices use the account. A power cut gives the same effect, see VPN-OWN-378 (005-015-378) — the first refusal after a boot that interrupted our own session: the same host is tried again after 120 seconds, without the 5-minute pause.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: OpenVPN login refused after the control passes from GL (111).
Right after you turned «Own VPN» on (or went «GL» and «Own VPN» again) the first OpenVPN login is refused (AUTH_FAILED) and you see VPN-OWN-111 (005-015-111), and OpenVPN is silent for 5 minutes.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-ovpn-probe"></a>
## Own VPN: how the check without a login works (OpenVPN, 664-667)

You see VPN-OWN-664…667 in the journal, «probed» in VPN-OWN-203, «probe=alive» in VPN-OWN-542 / 543, or you want to know why the module did not log in to an OpenVPN host.

What it is: to learn whether an OpenVPN host is alive, the module sends it ONE packet - the first packet of a connection, signed with the key of the profile. A live server answers with its own first packet; the module checks the answer with the same key. No login, no password, no account session: for the provider this is not a login and does not count in the limit of logins (6 per 10 minutes) or of devices. The setting «OpenVPN probe without an account login» (on by default) switches it off.

Calibration: silence alone proves nothing (a wrong key of the profile also looks like silence). So the module trusts «the host is silent» only after a host of the same profile once answered. When the session works but the probe of its own host is silent, the probe of that profile is switched off and the old way stays: VPN-OWN-666 (005-015-666). When the helper (python3) cannot start: VPN-OWN-667 (005-015-667) - also the old way. A summary of each batch of probes: VPN-OWN-664 (005-015-664), journal only.

Where it is used. 1) The walk of a failed OpenVPN channel: a host that was silent to a fresh probe is skipped without a login, VPN-OWN-665 (005-015-665); the login is spent on hosts that answer. 2) The outage guard (bridge on, the network dark for «outage_max»): when no WireGuard server answered recently, an OpenVPN host that answered a probe within the last 900 seconds and did not fail after that gets a real login at once (VPN-OWN-543 with probe=alive). A live WireGuard server is always chosen first. 3) When EVERY server of both protocols is dead: instead of blind repeated logins the module checks all OpenVPN hosts in rounds (each host at most once a minute) and logs in only to the first host that answered (VPN-OWN-542 with probe=alive).

What it never changes: an answer of the probe is not «the host works» - only a real login decides (the account, the load, a block of the data can still fail it; such a failure counts as usual). Every real login still respects the pace of the account, the gap between logins, the pause after a refusal and the session limit. A probe is never an attempt: «tried» in VPN-OWN-203 counts only real logins, and the new field «probed» shows how many hosts the probe skipped in the episode - how many logins were saved. The probe never runs without the WAN.

What to do: nothing. If VPN-OWN-666 repeats, the provider may cut single first packets or the profile key does not match the server: the module already works the old way; check the profile (update it from the provider). If VPN-OWN-667 repeats, python3 is missing or broken on the router: reinstall the package.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: how the check without a login works (OpenVPN, 664-667).
You see VPN-OWN-664…667 in the journal, «probed» in VPN-OWN-203, «probe=alive» in VPN-OWN-542 / 543, or you want to know why the module did not log in to an OpenVPN host.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-usb-logs"></a>
## Own VPN: logs on a USB stick (codes 396-409, 426, 427, 429, 436-442, 461-463)

You want the router's internal memory to be written less, you are choosing «Logs on a USB stick» in the wizard or in Settings, or the journal shows VPN-OWN-396…409.

Why: the router's internal flash wears with frequent writes, and a power cut during a write can damage it (then the router's settings become read-only). With a USB stick the event log, the long transition history and the diagnostics are written to the stick; the internal memory keeps only the small important state: the mode, the GL copy, the servers, the settings and the keys. Those are needed at the boot, before any stick is mounted, so they never go to the stick. The transition journal on the internal memory is written as always (the guarantee after a power cut).

The choice (wizard step «Reliability» or «Settings › Own VPN › Mode and bridge»): «off» (the default) - the stick is never used, everything stays on the router as before (no folder on a stick, no extra writes, no warnings). «Auto» - the stick is taken by itself when it is plugged in, mounted, takes writes and has at least 20 MB free; no stick - everything as before. «Stick only» - without a stick the extra history is kept only in RAM (until a reboot) and the statistics copy on the internal memory is updated every 10 minutes.

Which stick: exFAT is recommended (read by Windows, macOS and Linux), one partition (MBR), at least 20 MB free; FAT32, ext4 and NTFS work too, no need to reformat a working stick. The folder HomenSAI/<router name> is created only when the setting allows it and the write test passes; the router name is visible on the stick; NTFS works through FUSE and is slow (VPN-OWN-407). A plain USB 2.0 stick draws less power than an external disk. The stick is not encrypted: it holds in clear text the router name, the server names and addresses and the transition history (never keys, passwords or the account login) - keep it like the router itself. Links and odd files on the stick are never followed: such a stick is refused (VPN-OWN-400 why=unsafe).

How to check: choose «auto» (or «stick only»), plug the stick in; within about 15 seconds the line under the setting says «Logs: USB stick (free N MB)» and the journal shows VPN-OWN-396. On the stick (on a computer) the folder HomenSAI/<router name> holds events.log (+ events.log.1…4, 2 MB each), transitions-history.jsonl (at least the last 1000 transitions), trans-log.json, transitions.json and diag-ctl.json (hourly). «Logs: internal memory» means the stick is not used - the code next to it says why.

When the stick is pulled out or fails: the module goes back to the previous writing at once, VPN keeps working, nothing is lost from the internal memory. Any write error (the stick gone, read-only, an I/O error, no room) leaves the stick within one write; a stick with I/O errors, USB resets or very slow writes is not taken again for 5 minutes, then 20 minutes at most, or until it is plugged in again. A stick is taken again by itself once it is fine.

Two partitions (recommended): the button «Prepare the stick…» under the setting erases the chosen stick and makes a small HSKIT partition (exFAT, 2-4 GB: the recovery kit, readable on any computer) and a large HSDATA partition (ext4: the logs and the 1-second state recording - ext4 keeps a journal and survives a power cut better). Type the word ERASE to confirm (the Russian page takes its Russian word as well); it takes up to a few minutes, VPN keeps working (VPN-OWN-462, then 436 done or 437 failed; 461 = not started: the word, no such stick, a system partition, smaller than 3 GB or bigger than 2 TB, no mkfs.exfat / mkfs.ext4 on the router, or the stick switched off; a request older than 90 s, not the drive shown in the window (size or serial number), the writer process not running, a drive not on the USB bus, an active swap partition or a partition that did not unmount - nothing written). The module writes the partition table itself and makes the kernel read it again. The module recognises the partitions by their labels and writes the logs to HSDATA; the same layout made on a computer works too. Every second the module also writes its state (the same object the page shows) to hour files days/<date>/state-1s/<hour>.jsonl on the stick (see the recording below) (at most 500 MB, the oldest hours go first).

The recovery kit (on HSKIT, folder HomenSAI/<router name>/recovery): two copies A and B with the recovery program hs-recover.sh, its README and a manifest with the sha256 of every file. A new version goes to one copy first and to the other one not earlier than 10 minutes later and only after the first is read back whole, so one copy is always whole; a damaged copy is written again (VPN-OWN-442; both damaged - 427). The package, the firmware and the encrypted settings copy come in the next releases (VPN-OWN-426 says what is missing). The button «Check the recovery kit» runs the program installed with the package in check mode - it changes nothing (VPN-OWN-439 / 440). Over ssh: sh /usr/lib/homensai-ov/recovery/hs-recover.sh --check --kit <the recovery folder>; the copy on the stick says whether it is authentic (auth=installed / signed) and refuses every change when it is not.

The recovery key (button «Recovery key…» under the setting): type a recovery phrase of at least 16 characters twice and write it down on paper. The router keeps only the public key and encrypts with it, without any phrase, the kit copies of the router settings (cfg.tgz.hse, sysupgrade -b) and of the module state (module.tgz.hse): X25519 + AES-256-CBC + HMAC-SHA256 with the router's own OpenSSL, the tag is checked before anything is decrypted. The private key is written only under your phrase - into the kit (key.pem) and to your computer (homensai-recovery-key.pem); the phrase itself is stored nowhere, so without it the encrypted copies cannot be opened. The kit also gets a copy of the installed package (package.ipk) when the package file is still in /tmp. Recovery over ssh: hs-recover.sh --mode package (the package, Auto stays off), --mode config --passfile <file with the phrase> (the module state; the service is stopped, never started by itself), --mode full --passfile <file> (the firmware from the kit plus the settings copy; the firmware is put into the kit from a computer). No openssl on the router = refused (440 why=crypto), a wrong phrase or a damaged copy = refused (440 why=key), nothing changed.

The settings mirror (folder HomenSAI/<router name>/mirror on the stick): copies of the module's own settings files (settings, mode, manual choice, the channel model, the server ranking) for the developer and for a comparison after a failure; mirror/history keeps the last 20 versions of each with the time in the name. Secrets are never copied: every VPN private key, pre-shared key, OpenVPN login and password, NordVPN account, Telegram token and chat id is replaced by *** before the copy leaves the module, the stick writing process checks again, and a copy that still looks secret is not written at all (VPN-OWN-429). The files with secrets themselves (secrets, OpenVPN logins and accounts, the GL backups) are never mirrored.

The 1-second state recording (setting «State recording every second (for debugging)», on by default while the stick is chosen): every second one short JSON line of the module state - the mode, WAN, the channels and their servers, the bridge, the guard, the last code, the load and free memory, with boot (the boot id) and up (seconds since the boot) - goes to days/<YYYY-MM-DD>/state-1s/<HH>.jsonl on the stick (UTC; the HSDATA partition of a prepared stick). A new file every hour; at most 500 MB in all, the oldest hours are removed first. No secrets are in it. The lines are written in batches about every 30 seconds, each batch synced: a power cut loses at most the last ~30-60 seconds. Never written to the internal memory; without a stick there is no recording. Under the setting: «State recording: running (N MB, since HH:MM)».

How it is written: the module itself never touches the stick - it keeps the lines in RAM and hands them to a separate small process that writes to the stick (in batches about every 30 seconds, each file synced). So a slow or hung stick never slows down VPN: when the writing process gives no sign of life for 30 seconds, the module stops using the stick at once (VPN-OWN-405 where=hung) and goes on as before. A power cut can lose at most the last batch on the stick. A stick that failed is not taken again for 5 minutes, then 20 at most (or until it is plugged in again), and the code is said only once. With several sticks plugged in, the stick already in use stays; otherwise a stick with our folder or the label HSLOGS is taken; several unknown sticks - none (VPN-OWN-400 why=many), so a stick with your films never gets our folder. Lines that could not be handed over (the router's RAM full) and internal errors (VPN-OWN-408) are counted. If the stick is chosen but has not worked for 6 hours, one reminder a day comes (VPN-OWN-409, also to Telegram). On the router the module needs nixio (part of the router's web interface); without it no stick is used (VPN-OWN-400 why=tool).

The codes: 396 - the logs go to the stick. 397 - the stick is gone or refuses writes: check it or plug it in again. 398 - too little room: free some room or take another stick. 399 - «stick only» but no stick: plug one in. 400 - the drive is not mounted or has an unsuitable file system: format it as exFAT or FAT32 (one partition, MBR). 401 - mounted read-only (file-system errors, the write-protect switch, a worn stick): check it on a computer, replace it if it repeats. 402 - file-system errors or the stick was not unmounted: check it on a computer or format it again. 403 - I/O errors: the stick is failing, replace it. 404 - the USB port resets the stick (power, contact): plug it in directly, take a stick that draws less, or a powered hub. 405 - the stick writes too slowly: exFAT/ext4 or another stick. 406 - another stick was plugged in: nothing to do. 407 - NTFS through FUSE: better exFAT. 408 - an internal error of the stick part (counted; writing skipped once): if it repeats, send the log line to the developer. 409 - the chosen stick has not worked for hours: plug it in, replace it or switch the setting off. 426 - the recovery kit lacks parts (see missing). 427 - the kit is damaged in both copies. 439 - the recovery program ran (check). 440 - recovery refused, nothing changed (see why). 442 - one kit copy was damaged and is written again. 436 - the stick is prepared (HSKIT + HSDATA). 437 - preparing failed at a step: try again or format on a computer. 461 - preparing did not start (see why). 462 - preparing has started. 463 - the recovery key was created. 429 - a settings copy was not written to the stick because it still looked secret (nothing to do).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: logs on a USB stick (codes 396-409, 426, 427, 429, 436-442, 461-463).
You want the router's internal memory to be written less, you are choosing «Logs on a USB stick» in the wizard or in Settings, or the journal shows VPN-OWN-396…409.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-usb-guide"></a>
## USB stick: what it gives, what it does not, risks and how to choose one

You are deciding whether to plug a USB stick into the router for «Own VPN», or you want to know what exactly it changes and what it can cost.

What the stick gives - a second, independent place for what the module knows about itself: (1) the logs, the long transition history and the 1-second state recording survive a reboot and a power cut instead of living only in RAM, so a failure can be explained afterwards; (2) the recovery kit (two checked copies A and B with the recovery program, the package copy and the encrypted settings copies) helps when the router's own memory is damaged; (3) the settings mirror (cleaned of secrets) with the last 20 versions shows what changed and when. The router's internal flash is written much less, so it wears less.

What the stick does NOT do: it does not make VPN or the internet faster or more available by itself (VPN works the same with and without it); it does not promise «always internet»; it is not needed for VPN at all - pull it out and VPN keeps working; it does not hold the important state (mode, GL copy, servers, keys stay in the router); it does not back up the firmware by itself (a firmware file can be put into the kit from a computer); it does not repair a router on its own - recovery is started by you over ssh and never starts Auto.

Advantages: the router flash lives longer; after a power cut or a strange evening you (or the developer) can see second by second what the module did; the recovery kit is readable on any computer (HSKIT is exFAT); everything is optional and off by default; the module never waits for the stick - a slow or dead stick is simply left (codes 397, 405).

Disadvantages and risks: (1) wear - now the stick wears instead of the router (the recording writes a few MB per hour; a normal stick lasts long, and a stick is cheap to replace, the router flash is not); (2) fake-capacity sticks - a stick that reports more room than it has silently loses data once it fills up: check a new cheap stick on a computer with a capacity tester (for example f3 or H2testw) before use; (3) power - some sticks and especially USB hard drives draw more than the router port gives (code 404): use a plain stick, no long extension; (4) pulling it out while it writes can leave the file system «dirty» (code 402) - see the safe removal in the topic about turning it on; (5) privacy - whoever holds the stick sees the logs, server names and times (no passwords or keys: they are removed or encrypted), so keep the stick like a house key.

Privacy in detail: the mirror and the logs are cleaned before they leave the module (keys, PSKs, OpenVPN logins and passwords, NordVPN account, Telegram token and chat id become ***; a copy that still looks secret is not written - code 429). The settings copies of the recovery kit are encrypted with your recovery key (X25519 + AES-256 + HMAC-SHA256, the router's OpenSSL); the private key is kept only under your phrase, and the phrase is stored nowhere.

How to choose a stick: a known brand from a normal shop, USB 2.0 or 3.0, 8-64 GB (at least 3 GB for «Prepare the stick», up to 2 TB); not a USB hard drive (power); not a card reader with a no-name card. exFAT is recommended for a single partition (readable everywhere); the best layout is the two partitions «Prepare the stick…» makes: HSKIT (exFAT) + HSDATA (ext4, more robust against power cuts). FAT32, ext4 and NTFS work too; NTFS through FUSE is slow (code 407).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: USB stick: what it gives, what it does not, risks and how to choose one.
You are deciding whether to plug a USB stick into the router for «Own VPN», or you want to know what exactly it changes and what it can cost.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-usb-setup"></a>
## USB stick: turning it on, preparing, what is on it, safe removal, reading on a computer, the recovery kit

You want to turn the stick on, prepare it with two partitions, find a file on it, take it out safely, read it on Windows / Linux / macOS or check the recovery kit.

Turning it on: in the wizard step «Reliability» or in Settings › Own VPN › the row «Logs on a USB stick» choose «auto» (the stick when it is plugged in) or «stick only» (spare the router memory; without a stick the extra history stays in RAM). Within about 15 seconds the line under the row says «Logs: USB stick (free N MB)» and the journal shows VPN-OWN-396. The row «State recording every second (for debugging)» is on by default; switch it off if you do not want the 1-second recording.

«Prepare the stick…» step by step: (1) plug the stick in and choose «auto»; (2) under the row press «Prepare the stick…»; (3) choose the device in the list (its size and labels are shown - make sure it is the right stick); (4) read the warning: EVERYTHING on it is erased; (5) type the word ERASE and press «Erase and prepare»; (6) the journal shows 462 (started), after up to a few minutes 436 (done) - the stick now has HSKIT (exFAT, 2-4 GB, the recovery kit) and HSDATA (ext4, the rest: logs, mirror, state recording). VPN works meanwhile. Refused before anything changes: 461 (see why); failed at a step: 437 (try again or format on a computer).

What is on the stick (HSDATA, or the only partition): HomenSAI/<router name>/ with events.log and events.log.1…4 (the event log, 2 MB each), transitions-history.jsonl (+.1), trans-log.json, transitions.json, diag-ctl.json (hourly controller state), mirror/ (settings.json, mode.json, manual.json, model.json, rank.json - cleaned) with mirror/history/<name>-YYYYMMDD-HHMMSS.json (the last 20 versions), days/<YYYY-MM-DD>/state-1s/<HH>.jsonl (one JSON line per second, UTC, every line with boot and up; all hours at most 500 MB).

On HSKIT: HomenSAI/<router name>/recovery/A and recovery/B, each with hs-recover.sh, hs-crypt.sh, README-RECOVERY.txt, KIT.json, hs-recover.sha256, MANIFEST.txt/.json/.sha256, and when they exist pub.pem, key.pem (your private key under the phrase), cfg.tgz.hse and cfg-prev.tgz.hse (router settings, encrypted), module.tgz.hse (module state, encrypted), package.ipk (the package), firmware.tar (only if you put it there from a computer); recovery/logs holds the recovery program logs.

Safe removal: switch «Logs on a USB stick» to «off», wait about 30 seconds (the line under the row says «Logs: internal memory»), then pull the stick. Pulling it out without that does not harm VPN (code 397, the module goes back to the router at once), but a pull in the middle of a write can leave the file system «dirty» (code 402) and lose the last ~30-60 seconds of the recording. Never use the stick in a computer while it is in the router - take it out first.

Reading it on a computer: HSKIT (exFAT) opens by itself on Windows 10/11, macOS and most Linux systems. HSDATA (ext4) opens by itself on Linux; on Windows use WSL (`wsl --mount`, as administrator) or an ext4 reader program; on macOS an ext4 reader program. The .jsonl files are plain text, one JSON object per line - any text editor works; the encrypted .hse files open only with key.pem and your phrase. Never run hs-crypt.sh from the stick as it is: anybody who held the stick could have replaced it, and it gets your phrase. Take the copy installed with the package: `scp root@192.168.8.1:/usr/lib/homensai-ov/recovery/hs-crypt.sh .` (or from the package of the same version on the release page). If you use the stick copy, first compare `sha256sum hs-crypt.sh` with the hs-crypt.sh line of /usr/lib/homensai-ov/recovery/hs-recover.sha256 on the router (or in that package) - a different sum: do not run it and do not type the phrase. Then: `sh hs-crypt.sh dec key.pem cfg.tgz.hse cfg.tgz pass.txt` (Linux / macOS, or WSL on Windows; pass.txt holds the phrase - delete it afterwards).

The format of an encrypted .hse file (for a check by hand or your own program): a text file of lines «HSENC1», «eph <base64 of the X25519 public key, DER>», «iv <32 hex characters>», «mac <64 hex characters>», «--», then the ciphertext in base64 on one line. The shared secret = X25519(your private key, eph); k_enc = SHA-256(shared ‖ "hs-enc-v1"), k_mac = SHA-256(shared ‖ "hs-mac-v1"); the data is AES-256-CBC with k_enc and the iv. The tag = HMAC-SHA256(k_mac, the iv as its 32 hex characters of text ‖ the raw ciphertext bytes) and is checked BEFORE anything is decrypted. hs-crypt.sh exit codes: 4 = the tag does not match (a wrong phrase or a damaged file) -> hs-recover.sh refuses with VPN-OWN-440 why=key; 3 = no openssl -> VPN-OWN-440 why=crypto; nothing is changed in both cases.

Checking the recovery kit: the button «Check the recovery kit» under the row runs the program installed with the package (never a script from the stick) in check mode - it changes nothing and says which copy is whole, its generation and what is missing (codes 439 / 440 / 426 / 427 / 442). The same over ssh:

```text
sh /usr/lib/homensai-ov/recovery/hs-recover.sh --check --kit /tmp/mountd/disk1_part1/HomenSAI/<router name>/recovery
```

What hs-recover.sh does: --mode package --passfile FILE reinstalls the package from the kit (Auto stays off); --mode config --passfile FILE restores the module state from module.tgz.hse (the service is stopped and not started by itself); --mode full --passfile FILE installs the kit firmware with the settings copy (needs firmware.tar). What it refuses (440, nothing changed): another router model, another firmware without --accept-firmware, a kit older than 7 days or of another package without --accept-stale, no whole A/B copy, an unproven program (auth), no openssl (why=crypto), no key or a wrong phrase (why=key), too little RAM. It never erases the internal memory, never resets to factory, never changes the LAN address, never starts Auto. «Recovery key…» creates the key that encrypts the copies (code 463).

The recovery phrase protects the kit (a12-108, owner 29.11). A stick cannot be trusted by itself: anybody who holds it can replace a file (for example package.ipk) and write new checksums. So EVERY change of the router by hs-recover.sh needs your recovery phrase: --passfile FILE, a file with the phrase in RAM (for example /tmp/pass; delete it afterwards). How it works, in plain words: when you create the recovery key, the router turns the phrase once into a check key and keeps that key only in its own memory (/etc/homensai-ov/kit-auth.key) - never on the stick, and the phrase itself nowhere. With that key the module signs the list of kit files (MANIFEST.mac next to MANIFEST.txt). hs-recover.sh turns your phrase into the same key, checks the signature, then copies each file it needs into RAM and checks it against the signed list, and only then changes anything. Without the phrase only the check (--check) runs. Refusals (440, nothing changed): why=unsigned - the kit is not protected by the phrase yet (create the recovery key on this page first; the check says «the kit is not protected by the recovery phrase»), why=phrase - no --passfile, why=kit-auth - a wrong phrase or the list on the stick was changed, why=kit-bad - a file differs from the signed list. A new phrase (a new recovery key) signs the kit again at the next kit look, within an hour; the old phrase then no longer works. Technical: k_auth = PBKDF2-HMAC-SHA256(phrase, an 8-byte salt from the «auth» line of MANIFEST.txt, 200000 iterations), MANIFEST.mac = HMAC-SHA256(k_auth, MANIFEST.txt).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: USB stick: turning it on, preparing, what is on it, safe removal, reading on a computer, the recovery kit.
You want to turn the stick on, prepare it with two partitions, find a file on it, take it out safely, read it on Windows / Linux / macOS or check the recovery kit.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-usb-codes"></a>
## USB stick: every code - cause, what the program does, what to do (396-409, 426, 427, 429, 436, 437, 439, 440, 442, 461-463, 492-494)

The journal, the page or Telegram shows a stick code VPN-OWN-396…409, 426, 427, 429, 436, 437, 439, 440, 442, 461…463 or 492…494.

Each line: the code, its number, the short name, then cause -> what the program does -> what you do. The full text of every code is in the journal and in «Error codes».

VPN-OWN-396 (396, OWN-USB-USED): cause - a working stick was found and chosen -> the program writes the logs, history, copies, mirror and state recording to it -> you: nothing.

VPN-OWN-397 (397, OWN-USB-LOST): cause - the stick is gone or refuses writes -> the program goes back to the router memory at once, VPN keeps working, takes the stick again when it is fine -> you: plug it in again or check it.

VPN-OWN-398 (398, OWN-USB-FULL): cause - too little free room (or it filled up during a write) -> the program writes as before to the router -> you: free some room or use another stick.

VPN-OWN-399 (399, OWN-USB-MISSING): cause - «stick only» but no suitable stick -> the program keeps the extra history only in RAM -> you: plug a stick in or choose «auto».

VPN-OWN-400 (400, OWN-USB-UNSUPPORTED): cause - the drive is not mounted or has an unsuitable file system -> the program does not use it -> you: format it as exFAT or use «Prepare the stick…».

VPN-OWN-401 (401, OWN-USB-READONLY): cause - the stick is mounted read-only (errors, write-protect switch, worn out) -> the program does not write to it -> you: check it on a computer, switch the protection off or replace it.

VPN-OWN-402 (402, OWN-USB-FSERR): cause - file-system errors or a «dirty» file system after a power cut or a pull -> the program checks the stick again and leaves it when it fails -> you: check / repair the file system on a computer.

VPN-OWN-403 (403, OWN-USB-IO): cause - input/output errors: the stick is worn out or broken -> the program stops at once, not taken again for 5, then 20 minutes -> you: replace the stick.

VPN-OWN-404 (404, OWN-USB-POWER): cause - the USB port resets the device (power, contact, cable) -> the program stops writing, takes it again later -> you: use a plain stick without an extension; not a USB hard drive.

VPN-OWN-405 (405, OWN-USB-SLOW): cause - the stick writes too slowly (or the writer process hung) -> the program leaves it so that VPN is never delayed (5 -> 20 min) -> you: use a faster stick; avoid NTFS.

VPN-OWN-406 (406, OWN-USB-CHANGED): cause - another stick is plugged in -> the program goes on in the same folder on the new stick -> you: nothing.

VPN-OWN-407 (407, OWN-USB-NTFS-FUSE): cause - NTFS through FUSE: slow, heavy for the processor -> the program writes in small batches, leaves it if too slow -> you: reformat as exFAT or ext4.

VPN-OWN-408 (408, OWN-USB-INTERNAL): cause - an internal error of the stick part of the module -> the program skips that step, counts it, VPN works -> you: nothing; if it repeats, tell the developer.

VPN-OWN-409 (409, OWN-USB-ABSENT-LONG): cause - the stick is chosen but none has worked for hours -> the program writes to the router only, reminds once a day -> you: plug in / replace the stick or switch the setting off.

VPN-OWN-426 (426, OWN-USB-KIT-OLD): cause - the recovery kit is incomplete or old (missing lists what) -> the program writes what it can, says what is missing -> you: create the recovery key; firmware only from a computer.

VPN-OWN-427 (427, OWN-USB-KIT-BAD): cause - both kit copies A and B are damaged -> the program refuses recovery with this kit, writes it again -> you: if it repeats, replace the stick.

VPN-OWN-413 (413, OWN-USB-UNKNOWN): cause - a stick other than the one the module used before (another serial number, or the same one formatted again; without a serial: another UUID, size or model) -> the program does not write to it and does not check it, the logs go to the router -> you: on the page «Settings» choose «Use this stick» or «Do not use».

VPN-OWN-414 (414, OWN-USB-STICK-SAVED): cause - your choice about the stick (accept, refuse, forget; adopt - a stick taken after «Forget the stick») -> the program uses it from now on -> you: nothing.

VPN-OWN-415 (415, OWN-USB-STICK-REFUSED): cause - the choice was not saved (why: off, none, key, do) -> nothing changed -> you: reload the page and choose again.

VPN-OWN-429 (429, OWN-USB-SECRET-BLOCK): cause - a settings copy still looked secret after the cleaning -> the program does not write that copy; the rest goes on -> you: nothing; if it repeats, tell the developer.

VPN-OWN-431 (431, OWN-USB-FSCK): cause - an exFAT stick with our label (HSLOGS / HSDATA / HSKIT) was not properly unmounted (a power cut) -> before the program takes it, it unmounts it, repairs it with fsck.exfat -p (never interrupted; the logs stay on the router meanwhile), mounts it again and tests the write; why: done (rc 0 / 1 = fine), long (over 5 minutes, it goes on), busy (another program holds it: no check), tool (no fsck.exfat), norepair (the router cannot repair exFAT - GL 4.x only checks: the stick is taken as it is, check it on a computer), nomount (it could not be mounted again: pull the stick out and plug it in again); dirty=1 = the stick stayed marked «not properly unmounted»: used as before, not checked again until a reboot -> you: nothing; with rc 4 or more or dirty=1 check the stick on a computer or prepare it again.

VPN-OWN-436 (436, OWN-USB-FORMAT): cause - the stick is prepared: HSKIT + HSDATA -> the program uses HSDATA for the logs and HSKIT for the kit -> you: nothing.

VPN-OWN-437 (437, OWN-USB-FORMAT-FAIL): cause - preparing failed at a step (step, rc) -> the program stops; the stick may be partly prepared -> you: try again or format it on a computer.

VPN-OWN-439 (439, OWN-USB-RECOVER): cause - the recovery program ran (check or a mode) -> the program reports the result, the copy and the generation -> you: read why.

VPN-OWN-440 (440, OWN-USB-RECOVER-REFUSED): cause - recovery was refused (why: model, firmware, stale, kit-bad, auth, key, crypto, ram, unsigned - not protected by the recovery phrase, phrase - no --passfile, kit-auth - a wrong phrase or a changed kit list …) -> the program changes nothing -> you: fix the reason in why, or add the confirmation it names.

VPN-OWN-442 (442, OWN-USB-COPY-BAD): cause - one kit copy is damaged, the other is whole -> the program uses the whole copy, writes the damaged one again -> you: nothing; if it repeats, replace the stick.

VPN-OWN-461 (461, OWN-USB-PREPARE-REFUSED): cause - preparing did not start (word, dev, system, small, big, tool …) -> the program changes nothing on the stick -> you: fix the reason in why.

VPN-OWN-462 (462, OWN-USB-PREPARE-STARTED): cause - preparing has started -> the program partitions and formats the stick (a few minutes) -> you: wait for 436 or 437.

VPN-OWN-463 (463, OWN-USB-KEY): cause - the recovery key was created -> the program keeps the public key, the private key only under your phrase -> you: write the phrase down on paper; keep the downloaded key.

VPN-OWN-492 (492, OWN-USB-BACK): cause - the stick works again after a loss or a failed write test -> the program writes the logs to it again and says so once (after - how long it was away) -> you: nothing.

VPN-OWN-493 (493, OWN-USB-AUTOSUSPEND): cause - the USB power could put the chosen stick to sleep (autosuspend) -> the watchdog switches the autosuspend of this one device off (power/control=on) and gives the old value back when the stick is left; at most once an hour -> you: nothing; set=failed - use another port or stick.

VPN-OWN-494 (494, OWN-USB-WATCH-LOST): cause - the stick watchdog (a check every 15 s and a write test every 60 s without writes) found the chosen stick lost: gone, offline or failing the test -> the program writes to the router at once, checks the stick again after 15 s, 60 s, then every 5 minutes and takes it back by itself -> you: check the stick, the port and the power (a weak supply or a power bank).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: USB stick: every code - cause, what the program does, what to do (396-409, 426, 427, 429, 436, 437, 439, 440, 442, 461-463, 492-494).
The journal, the page or Telegram shows a stick code VPN-OWN-396…409, 426, 427, 429, 436, 437, 439, 440, 442, 461…463 or 492…494.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-usb-faq"></a>
## USB stick: questions and answers

The stick is full, was pulled out, is slow or not seen; you wonder about exFAT or ext4, or about using the stick in a computer.

The stick is full - what happens? The module stops writing to it (VPN-OWN-398) and writes to the router as before; VPN is not affected. Its own files are bounded (the logs rotate at 10 MB, the history ~1 MB, the state recording at most 500 MB), so usually other files fill the stick: delete them or take a bigger stick.

I pulled the stick out without switching it off. Within one write the module goes back to the router (VPN-OWN-397), VPN keeps working, the last ~30-60 seconds of the recording may be lost and the file system may be marked «dirty» (402 when plugged in again). Plug it in again - it is taken by itself when it is fine.

The power went off and the stick was not unmounted - is it repaired? Yes, when the router has a program that can repair exFAT (exfatprogs) and the stick has our label (HSLOGS, HSDATA or HSKIT; exFAT): when the kernel says «Volume was not properly unmounted», the program unmounts the stick before it uses it, runs fsck.exfat -p, mounts it again the way it was mounted (on GL: its /tmp/mountd/... path) and only then writes to it (VPN-OWN-431). If it cannot be mounted again (431 why=nomount), pull the stick out and plug it in again. The check is never interrupted; meanwhile the logs go to the router and VPN works as usual. Other sticks are never unmounted. The fsck.exfat of GL 4.x only checks and cannot repair: then the stick is not unmounted, it is used as it is (431 why=norepair) - check it on a computer. If the router has no fsck.exfat (431 why=tool) or another program holds the stick (431 why=busy), the stick is used as before - repair it on a computer when you can.

I plugged in another stick - why are the logs not on it? The module remembers the stick it uses (its USB serial number, vendor, model, size, file-system UUID and label) on the router flash. Another stick, or the same one formatted again, is not used until you choose on the page «Settings»: «Use this stick» (it is remembered and used) or «Do not use» (until it is removed or the router restarts: the choice is kept in memory only, after a reboot the stick is asked about again); meanwhile the logs go to the router (VPN-OWN-413). The same stick pulled out and plugged in again is used at once. «Forget the stick» clears the memory; the setting «Warn about a new stick» off takes any stick as before.

The stick is slow. A separate process writes to it, so VPN is never delayed and a slow stick is still used. Only when writes take longer than 25 s (or a write test longer than 10 s) the stick rests for 5, then 20 minutes (VPN-OWN-405); the records of this time wait in RAM and are written afterwards. Cheap and worn sticks and NTFS are the usual reasons: take a better stick or use «Prepare the stick…».

The stick is not seen. Check that the setting is «auto» or «stick only» (with «off» the module never looks); wait 15 seconds; look at the code under the row: 400 - not mounted / unsuitable file system (GPT, HFS+, APFS, no partition table), 401 - read-only, 404 - the port resets it (power). A stick with a router system partition is never used.

exFAT or ext4? exFAT is read by every computer, so the recovery kit lives on exFAT (HSKIT). ext4 has a journal and survives a power cut during a write much better, so the logs and the recording live on ext4 (HSDATA). With one partition choose exFAT; «Prepare the stick…» gives both.

Can I use the stick in a computer while it is in the router? No. A stick is used by one system at a time: take it out of the router first (see safe removal), read it on the computer, then plug it back in.

Does the stick hold my passwords or VPN keys? No. They are removed (***) before anything leaves the module, and a copy that still looks secret is not written (429). The kit settings copies are encrypted with your key; without your phrase they cannot be opened.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: USB stick: questions and answers.
The stick is full, was pulled out, is slow or not seen; you wonder about exFAT or ext4, or about using the stick in a computer.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-usb-lessons"></a>
## USB stick: a short training (6 lessons)

You want to learn the stick step by step: about 10 minutes, then check yourself with the test.

Lesson 1 - why. The router flash wears with writes and can be damaged by a power cut during a write. The stick takes the frequent writes and keeps the logs, the history and the 1-second recording outside the router. VPN does not need the stick: it is an extra layer for evidence and recovery.

Lesson 2 - choosing. A known brand, 8-64 GB, a plain stick (not a USB hard drive), checked for fake capacity on a computer. exFAT for one partition; better: two partitions HSKIT (exFAT) + HSDATA (ext4) by «Prepare the stick…».

Lesson 3 - turning on. Settings › Own VPN › «Logs on a USB stick» = «auto». Wait for «Logs: USB stick (free N MB)» and VPN-OWN-396. The 1-second recording is on by default and shows «State recording: running (N MB, since HH:MM)».

Lesson 4 - what is where. HSDATA: HomenSAI/<router>/ events.log, history, mirror/ (cleaned settings + history), days/<date>/state-1s/<hour>.jsonl. HSKIT: recovery/A and B. No passwords or keys anywhere in clear text.

Lesson 5 - removal and reading. Switch the setting off, wait 30 seconds, pull the stick. Read HSKIT anywhere; HSDATA (ext4) on Linux, or with WSL / an ext4 reader on Windows and macOS. Never use the stick in a computer while it is in the router.

Lesson 6 - recovery. Create «Recovery key…» and write the phrase down on paper. «Check the recovery kit» changes nothing. hs-recover.sh --mode package | config | full is started by you over ssh; it refuses anything doubtful (440) and never starts Auto or erases the router.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: USB stick: a short training (6 lessons).
You want to learn the stick step by step: about 10 minutes, then check yourself with the test.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-usb-test"></a>
## USB stick: test yourself (10 questions)

After the training: check that you know how the stick works.

Answer each question yourself first, then open the topic «USB stick: test answers» below to check.

Question 1. Does VPN stop working when the stick is pulled out?

Question 2. Which partition holds the recovery kit and why that file system?

Question 3. Where are the 1-second state files and how big can they get?

Question 4. How much of the recording can a power cut lose?

Question 5. Are VPN keys or the Telegram token written to the stick?

Question 6. What must you type to prepare a stick, and what happens to its data?

Question 7. How do you take the stick out safely?

Question 8. What does code 405 mean and what does the module do?

Question 9. Can hs-recover.sh start Auto or reset the router to factory?

Question 10. Can you read the stick on a computer while it is still in the router?

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: USB stick: test yourself (10 questions).
After the training: check that you know how the stick works.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-usb-test-answers"></a>
## USB stick: test answers (open after answering)

You answered the 10 questions of «USB stick: test yourself» and want to check.

Answer 1. No. The module goes back to the router memory at once (397); VPN does not depend on the stick.

Answer 2. HSKIT, exFAT: every computer can read it.

Answer 3. days/<YYYY-MM-DD>/state-1s/<HH>.jsonl on HSDATA; at most 500 MB, the oldest hours go first.

Answer 4. About the last 30-60 seconds (it is written in batches about every 30 seconds).

Answer 5. No: they become *** in the mirror; a copy that still looks secret is not written (429); kit copies are encrypted.

Answer 6. The word ERASE (in Russian also its Russian equivalent); everything on the stick is erased.

Answer 7. Switch «Logs on a USB stick» off, wait about 30 seconds, then pull it.

Answer 8. The stick writes too slowly; the module leaves it for 5, then 20 minutes so that VPN is never delayed.

Answer 9. No, never. It refuses doubtful cases with 440 and changes nothing then.

Answer 10. No: take it out of the router first.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: USB stick: test answers (open after answering).
You answered the 10 questions of «USB stick: test yourself» and want to check.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-firmware-upgrade"></a>
## Own VPN: the router firmware upgrade (465-469, 480)

You want to upgrade the GL firmware of the router, you have just upgraded it, or the page shows a red bar with VPN-OWN-466 (005-015-466): the firmware is not verified for this version.

What a firmware upgrade does. A GL firmware upgrade (the GL page «Upgrade» or the command sysupgrade) replaces the whole system of the router. With «Keep settings» ON the GL settings (/etc/config) and the settings of «Own VPN» (/etc/homensai-ov) stay, but EVERY installed package is removed - HomenS.AI too. Without «Keep settings» the router comes back like new: the GL settings, the module settings and the package are all gone.

Before the upgrade - what you do: keep «Keep settings» ON. It is best to give control back to GL yourself first («Give control back to GL» on the page) and wait until the mode is off. If you use the USB stick kit, check it (hs-recover.sh --check) so a fresh package is on the stick. Nothing else is required.

Before the upgrade - what happens by itself: when «Own VPN» is on, right before the flash the module gives VPN control back to GL - VPN-OWN-467 (005-015-467): before the firmware upgrade control went back to GL. The GL VPN settings, its Kill Switch and the autostart of its clients are written to the flash before the flash, so the new firmware boots with the VPN of GL. The network never goes to the internet directly past the VPN.

If that return could not finish (a power cut, it took too long, or the upgrade was started from a settings backup): VPN-OWN-468 (005-015-468): the return before the upgrade did not finish. Then at the first boot of the new firmware the kept service of the module gives the GL VPN settings back from the kept copy - VPN-OWN-234 (005-015-234): GL settings returned from the copy - and keeps the network without internet until the VPN of GL answers - VPN-OWN-262 (005-015-262): the block waits for the GL VPN. If no copy reads, the network stays without internet - VPN-OWN-235 (005-015-235): the block of the module stays. To lift that block yourself (the network then goes as GL is set up): over ssh `/etc/init.d/homensai-ov hold_release`.

After the upgrade: install HomenS.AI again - from the computer kit as usual, or from the USB stick: `sh /tmp/mountd/disk1_part1/HomenSAI/<router name>/recovery/A/hs-recover.sh --mode package`. The kit installs the package only when its compatibility list has the new firmware; otherwise it refuses with VPN-OWN-466 (005-015-466). The module takes its settings from /etc/homensai-ov by itself (kept by the upgrade); without them, the stick copy is restored with your recovery phrase (--mode config). «Own VPN» stays off until you turn it on. When the module program is gone and the mode is off, its kept service removes itself: VPN-OWN-469 (005-015-469): the kept service removed itself.

The compatibility check: at every boot, at the install and at the enable the module compares the router board, the GL firmware version and the GL VPN client script with its list. The same firmware: VPN-OWN-480 (005-015-480): the firmware is compatible. A new firmware that is in the list: VPN-OWN-465 (005-015-465): the firmware changed and is compatible - everything works as usual. A firmware that is NOT in the list: VPN-OWN-466 (005-015-466): the firmware is not verified - a red bar on top of every page, «Own VPN» stays off, the enable is refused, GL keeps VPN with its own Kill Switch. This check cannot be switched off.

What to do with VPN-OWN-466: wait for and install a HomenS.AI version whose list has this firmware, or go back to the previous GL firmware with «Keep settings» on. Then press «Check again» in the red bar (or install the package again).

What cannot be guaranteed: an upgrade WITHOUT «Keep settings» (a factory state) - the module and its settings are gone, the router works like a new GL router: until you set up the VPN in GL again its internet goes directly. A power cut during the flash itself is a matter of the GL firmware (its loader), not of the module.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the router firmware upgrade (465-469, 480).
You want to upgrade the GL firmware of the router, you have just upgraded it, or the page shows a red bar with VPN-OWN-466 (005-015-466): the firmware is not verified for this version.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-quality-speed"></a>
## Own VPN: the tunnel quality, the speed check and the Telegram limit (520-526)

The journal or Telegram shows VPN-OWN-520..526, the page «Settings» has the rows of the quality thresholds, the speed check or «Telegram notices per hour», or you want to know how the module tells «bad but alive» from «dead».

Dead stays dead: a server fails when its tunnel misses «Failures in a row before a server fails» probes in a row (2 by default), exactly as before. Then the golden rule: every live server of the protocol once, then the other protocol; with the bridge on the LAN goes through the other protocol meanwhile; never direct internet. The settings below never make this path slower.

Bad but alive (quality, like mwan3 / pfSense): over the window of the last 20 probes the module counts the loss and the mean latency. From 40 % loss or 1000 ms it says VPN-OWN-520 (005-015-520): the tunnel quality is bad but it is alive; only at 10 % and 500 ms or less VPN-OWN-521 (005-015-521): the quality is good again. The recover threshold is always below the fail threshold (the gap): a tunnel at 20-30 % loss does not flap between the two. A verdict needs «Probes in the window before a quality verdict» (10).

«Change the server on bad quality» (off by default): when it is on and the carrying WireGuard tunnel stays bad longer than «Bad quality lasts» (60 s), this counts as ONE server failure: VPN-OWN-522 (005-015-522), the golden-rule walk as for a dead server. Once per bad episode. Why off by default: a bad network on the WAN side makes every server look bad - with the setting on the module would walk servers for nothing; the reports stay on.

«Probe targets that must answer» (1 by default): how many of the probe addresses (1.1.1.1 and 9.9.9.9) must answer for a probe to pass. 1 = one is enough, as before.

The speed check (like VPN-Failover curlrate): every «Speed check period» (900 s) the module downloads a small HTTPS file (about 256 KB, «Size cap of the speed check») through ONE carrying WireGuard tunnel - bound to that tunnel device, never through the WAN, never all tunnels at once, in the background (the tick never waits). Below «Tunnel speed check: threshold» (64 KB/s) twice in a row on the same server, 30 s apart: the tunnel answers the ping but the traffic does not pass - VPN-OWN-523 (005-015-523), one server failure, the golden-rule walk. 0 KB/s = the check is off. The test address is the setting tput_url, by default https://speed.cloudflare.com/__down (Cloudflare): Cloudflare sees the exit IP of the VPN server, never your home IP. Its name is resolved through the same tunnel (DNS over HTTPS to dns.google, 8.8.8.8, inside the tunnel), never by the router DNS: your provider sees neither the check nor its name. A failed name lookup, connection or TLS (curl 6, 7, 35, 60) is VPN-OWN-524 «unknown», never a server failure.

No false failure: when the check address is to blame (no name, an HTTP error, a tiny answer, no curl) the check says VPN-OWN-524 (005-015-524) at most once an hour and nothing else; when the tunnel carried your own traffic at the threshold speed during the check (it is busy, not broken) - nothing. The address is the module setting tput_url (HTTPS only).

The guard against flapping: quality and speed signals change the server at most «Quality and speed failure signals per hour» (2) times per hour; the next ones are only reported: VPN-OWN-525 (005-015-525), at most once an hour. 0 = these signals never change the server. A failure by missed probes is never limited by this.

The lane safety net (like pbr strict_enforcement): every lane table keeps a blackhole default route under its tunnel route all the time, besides the Kill Switch of the firewall. While the lane tunnel is down the lane traffic finds only that blackhole: it never falls through to the main table and the WAN. After the tunnel comes back its route goes over the kept blackhole; a missing blackhole is restored by the next tick (VPN-OWN-213).

Telegram: the journal keeps EVERY event, Telegram gets at most ««Own VPN» Telegram notices per hour» (6) messages per hour. The extra ones and a repeat of the same kind within its hour are folded; once the hour since the first folded one is over, ONE summary comes: VPN-OWN-526 (005-015-526) with every code (code + numeric code + decoding) and its count. Never held by the limit: all servers dead / the Kill Switch holds, a stop of a safety rule (no leak), the flash read-only or damaged, an incompatible firmware or its upgrade, the daemon crash loop, the returns to GL and their failures.

Not covered yet: the speed check and the quality switch act on WireGuard carriers; an OpenVPN carrier gets the quality reports only (its executor walks its own hosts).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the tunnel quality, the speed check and the Telegram limit (520-526).
The journal or Telegram shows VPN-OWN-520..526, the page «Settings» has the rows of the quality thresholds, the speed check or «Telegram notices per hour», or you want to know how the module tells «bad but alive» from «dead».
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="own-reserve-provider"></a>
## Own VPN: the reserve provider (NordVPN -> Proton and back, codes 560-577)

You added a second VPN (for example Proton) and want it to carry the network when the whole main provider does not work, or you see the codes VPN-OWN-560…577.

How to add Proton and make it the reserve: «Settings › Own VPN › Servers and lines» › «Load files» - load its WireGuard .conf (Proton account › Downloads › WireGuard configuration; for OpenVPN also the .ovpn with the Proton OpenVPN login and password), press «Save». Then in the block «Reserve provider» of the same page press «Make it the reserve» next to Proton and «Save» again (VPN-OWN-572, 005-015-572). «Remove the reserve» there takes it away. The main provider itself, or an account sharing its servers, is refused (VPN-OWN-576, 005-015-576); a provider without a switched-on server of its own is refused (VPN-OWN-571, 005-015-571). The block shows the state: not chosen / ready / keeping WireGuard up / carries the network.

The order of a failure is the golden rule on three levels. First every live server of its protocol once, then the other protocol of the same provider (with the bridge the network goes through the live other protocol), and only when ALL live servers of BOTH protocols of the MAIN provider were tried does the network move to the RESERVE provider: VPN-OWN-561 (005-015-561) - the main provider is exhausted, then VPN-OWN-560 (005-015-560) - the network moved to the reserve provider. Inside the reserve the same rule: its WireGuard first, then its OpenVPN.

The reserve is kept up without your traffic, so the move is instant (one route replace; the kill switch stays). Proton Free has one connection: the kept-up reserve takes it - do not connect this Proton account from a phone or a computer, or the reserve is refused (VPN-OWN-569, 005-015-569). For the same reason the OpenVPN of the reserve comes up only after its WireGuard was taken down (VPN-OWN-568, 005-015-568), and there is no bridge between the protocols inside the reserve.

While the reserve carries, the main provider is tested all the time (WireGuard by its handshake, OpenVPN by logins at the provider's pace). When a server of the main provider answers steadily for 120 seconds (the setting «Back to the main provider after stable answers»), the network returns by itself: VPN-OWN-563 (005-015-563), a Telegram message. If the main one fails again within the first 2 minutes, the network goes back to the reserve at once and the next window is twice as long (VPN-OWN-564, 005-015-564).

If neither provider works, the network waits without internet - never direct (VPN-OWN-566, 005-015-566); both are tested all the time, the first to answer takes the network (the main one when both answered).

The bridge and the reserve: the bridge works inside the main provider as before. The OpenVPN walk goes at the provider's login pace, so with a full outage of the main provider the network can be without internet for minutes (the estimate is next to the setting). «Reserve as a bridge on a long outage» (owner decision 30.11: on) lets the reserve carry the network after 180 s without internet while the walk of the main provider goes on (VPN-OWN-562, 005-015-562); a live server of the main provider found - the network goes back at once.

«Hold the country»: the reserve is used only when its server is in the held country (VPN-OWN-573, 005-015-573). Lanes do not use the reserve by default; it is switched on for each lane separately (the lane window: «Use the reserve provider»; VPN-OWN-574 / 575). You switched the reserve off while it carried the network - it is released at once, the network is on the main provider or waits for it (VPN-OWN-570, 005-015-570).

The login pace of each provider is its own and shown with the mark «measured / official / not measured». A refusal of one provider never delays the logins of the other. After a power cut the module remembers that the network was on the reserve and that the main one was exhausted (VPN-OWN-577, 005-015-577), but it checks the main one first: alive - it carries the network.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Own VPN: the reserve provider (NordVPN -> Proton and back, codes 560-577).
You added a second VPN (for example Proton) and want it to carry the network when the whole main provider does not work, or you see the codes VPN-OWN-560…577.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="experimental-settings"></a>
## Experimental settings: our method or the scientific one

You want to choose between our rule and a scientific method and see whether it is worth it: what the simulator predicted and what the router measured.

Each method has two arms: "ours" (the simple engineering rule) and "scientific" (the method from a study). The simulator predicted a gain; the router measures it. Only a method that wins on the router moves to the normal settings; a method that loses is documented and removed from normal operation. Simulator numbers are predictions, not measurements.

Where: the page Experiment (menu «Experiment» in the Simple view, tab «Experiment» in the Console view; Settings -> For experts links to it), section Experimental settings. Each method shows two choices, ours and scientific, and next to them what the simulator predicted and what the router measured (n, date, interval). Saving goes through the same router checks as every other setting: settings of the Auto loop are saved only with Auto off (the router refuses with CONFIG-STOP-AUTO-FIRST and nothing is written; stop Auto yourself, then save), saving never starts Auto and never accepts the terms. A linked on-router experiment shows its state and how many hours it needs.

Badges: experimental - you may choose; proven - moved to the normal settings; rejected - shown greyed with the reason, no choice. "Agrees" means the router numbers fall inside the simulator interval (point +-20 % without one) and show the same direction. Simulator numbers are predictions, not measurements.

Channel failure detector — experimental. Method: Simple rule: three failures in a row — science: Classical failure detection: a counter of consecutive failures (a plain threshold rule, no model). A channel is declared down when probes fail a fixed number of times in a row (product default 3, setting recovery_failures). No probabilistic model, just counting. What it changes: failure_model: HMM model (standard) → Failures in a row (the previous rule) (detector-consecutive) · When Auto decides that the primary has failed: after N failed checks in a row, or by a hidden Markov model (HMM) that estimates the probability that the outage is not short. · Traffic on the reserve after a blackout starts: simulation ours 20.1 s n=300 · median, P95 21.7, scientific 24.7 s n=300 · median, P95 25.8; router (mt3000-alpha8-2026-11-07) ours —, scientific 24 s [23–33, min–max] n=3 · median of 23, 24, 33 s (COMMITTED) — agrees · Unneeded switch on a 20 s blackout: simulation ours 100 % n=300, scientific 0.3 % [0–1.9, Wilson 95 %] n=300 — router measurement pending · Registered daily cost J (downtime + switch penalties): simulation ours 197.5 J/day n=60, scientific 244.8 J/day n=60 · +23.9 %; without the two sustained-loss scenarios HMM is 1.5-2.5 % cheaper; break-even 0.57-0.90 such episodes a year — router measurement pending · False leaves on a healthy line: simulation ours 0 /channel-day, scientific 0 /channel-day; router (trace-replay-night-2026-11-06) ours 0 /channel-day [0–3.6, Poisson 95 %] n=2 · 0 leaves in 20 channel-hours, scientific 0 /channel-day [0–3.6, Poisson 95 %] n=2 · 0 leaves in 20 channel-hours — agrees · HMM is the product default but marked experimental: in the simulator it costs more only because of two assumed scenarios of sustained 20-30 % loss; the decision needs router traces.

Primary stability before the return — experimental. Method: Return to primary after 30 s of calm — science: Control theory: hysteresis (a dwell time that stops a system chattering between states). After a failure the product returns to the primary channel only when it has been stably healthy for the given time. What it changes: recovery_primary_stable: 120 s (GA / annealing) → 30 s (alpha7 rule) (primary-stable-30) · How many seconds the primary must stay healthy before Auto returns to it. · Switches in a flapping line (60 s up / 120 s down x10): simulation ours 7.97 switches n=10, scientific 1 switches n=10 — router measurement pending · Seconds on the reserve per day: simulation ours 120 s/day n=10, scientific 209 s/day n=10 — router measurement pending · Return started after the cut ended: simulation ours not simulated with this definition, scientific —; router (mt3000-alpha8-2026-11-07) ours 51 s [50–51, min–max] n=3, scientific — — not comparable · 120 s was chosen by a genetic-algorithm / annealing study (03.11.2026); the router baseline ran with 30 s.

Fast return when the reserve itself fails — experimental. Method: Short return hold after the reserve itself fails — science: Control theory: hysteresis (a hold that keeps the system from bouncing between states), as for primary_stable; the 10 s value was chosen by an offline optimisation study (genetic algorithm and simulated annealing, 03.11.2026). When the reserve that carries the traffic fails itself, holding on to it makes no sense: the product takes the primary back after this shorter stability instead of the full primary_stable. What it changes: recovery_rescue_stable: 10 s (GA / annealing) → 0 (full primary stability) (rescue-stable) · When the reserve that carries the traffic fails, Auto returns to the primary after this shorter stability (0 = the full primary stability). · Downtime when the reserve fails for 450 s or more: simulation ours 275.8 s n=10, scientific 163.9 s n=10 — router measurement pending · Study fitness (lower is better): simulation ours 154.2 n=10, scientific 151.5 [150.5–152.5, ±SD] n=10 · better in 10 of 10 seed sets — router measurement pending · Needed together with 120 s primary stability; chosen by the same study.

When the primary is healthy again — experimental. Method: Stay on the reserve after a failover — science: Protection-switching practice in telecom: non-revertive instead of revertive mode. No separate scientific model. Instead of returning to the primary when it is healthy, the product stays on the reserve and goes back only if the reserve itself fails (then the primary is taken back after 10 s of stability, rescue_stable). What it changes: recovery_return_policy: Return to the primary (healthy_primary) → Stay on the working reserve (hold_reserve) (return-hold-reserve) · Return to the primary automatically, or stay on the working reserve until you switch back yourself. · Switches per day: simulation ours —, scientific — — router measurement pending · No study compared the two policies; only router measurements can show the difference.

Damping of a flapping primary — experimental. Method: Flap damping with a half-life — science: Network protocols: route flap damping with an exponentially decaying penalty (RFC 2439, 1998); the decay works like radioactive decay. Each departure adds a penalty of 1000 that halves every half-life (1800 s). Once the penalty exceeds 1500, the return to the primary is postponed until it falls below 500 (at most 600 s). What it changes: recovery_flap_model: Doubling, 2 per 60 min (double) → RFC 2439 half-life (halflife) (flap-halflife) · How Auto holds back returns to a primary that keeps failing: doubling the hold after each failure, or the RFC 2439 route-flap half-life. · Study cost (lower is better): simulation ours 1422 n=3, scientific 1441 n=3 · no difference (noise 17-20); with the old weight 724 vs 675 — router measurement pending · The damping study ended CRITERIA_FAIL; whether the product's "double" is exactly the tested variant was not verified.

Pause after a failed supervisor pass — experimental. Method: Fixed 5 s retry delay — science: Network theory: retry backoff strategies; ours is Fibonacci with full jitter against a fixed pause. After a failed pass the supervisor waits before retrying. By default after the n-th failure in a row the pause is random between 0 and a cap of 2, 2, 4, 6, 10, 15 s (doubled Fibonacci numbers, cap 15 s, full jitter); fixed mode always waits exactly 5 s. What it changes: retry_backoff: Fibonacci 2-15 s with jitter → Fixed 5 s (retry-fixed) · A fixed 5 s pause, or Fibonacci pauses 2-15 s with jitter. · Herd of 30 clients: time until all are through: simulation ours 68 s n=30000, scientific 37 s n=30000 · fixed 5 s with jitter: 36 s, so the gain is the jitter — router measurement pending · The registered study never computed a context (memory failures, owner pause); the outcome is UNKNOWN, not a failure.

Spread of the checks in time — experimental. Method: Probe spread switched off — science: Scheduling theory: spreading tasks over time to avoid load peaks. The product uses a uniform offset i x min(T/K, 3 s) and an absolute time grid; the golden-ratio layout was studied but not shipped. By default, when calm, the channel measurements of one pass start with an offset (two channels, T = 10 s: 3 s), the primary is measured last, and passes follow an absolute grid so lateness does not add up. Switching it off restores the old behaviour: both at once, scheduling from the end of a pass. What it changes: probe_spread: Even spread on a grid (on) → All at once (off) (probe-spread-off) · All checks of a pass at once, or evenly spread on an absolute time grid. · Peak of simultaneous check processes: simulation ours 11 processes, scientific 6 processes [5–7, min–max] · 5-7 — router measurement pending · Mean time from a drop to switch permission: simulation ours 30.9 s, scientific 27.9 s · worst case +0.0 s — router measurement pending · The product uses even spacing; golden-ratio phases were rejected (see below).

Rarer checks of the idle reserve (square-root law) — experimental. Method: Rarer reserve probing (square-root law) — science: Reliability theory and optimisation: how often to check an object whose failure is not visible by itself. With a fixed total number of checks, minimising losses (Lagrange multipliers) gives a check rate proportional to the square root of (its failure rate x cost per second of its downtime) - hence the "square-root law". This is a result of the project study, not a named theorem; it shares only the name with the square-root staffing rule of queueing theory. The product has no formula: it only justifies probing a rarely failing reserve less often. While the primary carries traffic and all is clean, the idle reserve is measured every second pass instead of every pass (10 s): the requested interval is cut to valid_for - T = 30 - 10 = 20 s so the reserve evidence never goes stale. On any failure, suspicion or dense check the reserve is measured in the very next pass. What it changes: reserve_probe_interval: Every pass (off) → Every 60 s (at a 10 s check interval the router caps it at 20 s) (reserve-sqrt) · Check the idle reserve every pass, or at its own longer interval. · Check processes per hour: simulation ours 720 /h, scientific 540 /h · -25 %; worst added failover delay 0.0 s — router measurement pending · The gain depends on the unmeasured cost of a reserve failure that is noticed late.

Heartbeat "2 of 3 targets" — experimental. Method: Heartbeat quorum 2 of 3 — science: Reliability theory: k-out-of-n voting (a binomial false-alarm estimate); the quorum idea itself comes from distributed systems. Caveat: all three targets share one tunnel, so there are effectively 1.2-1.9 independent witnesses, not 3. The fast detector sends an echo once a second. With the quorum each beat goes to three targets and counts as lost only if 2 or 3 of them do not answer; a target that stays silent while the tunnel works is replaced by the next one from the pool. What it changes: heartbeat_quorum: One target per beat (off) → 2 of 3 targets (on) (heartbeat-quorum) · The fast heartbeat asks one target per beat, or 3 targets and counts a beat lost when fewer than two answer. · False suspicions per day at 1 % loss: simulation ours 6.3 /day, scientific 0 /day — router measurement pending · Mean detection delay at 30 % tunnel loss: simulation ours 14.5 s, scientific 26.9 s — router measurement pending · Far fewer false alarms, but slower at 30 % loss; not better on every measure.

Parallel re-check before the switch — experimental. Method: Parallel recheck before the switch — science: No separate science: an engineering concurrency technique - an independent step starts together with others to shorten the critical path (the longest chain of steps). It is not parallel redundancy from reliability theory: there is one check, not several. Right before the switch commits the product looks at the primary once more: it may have recovered (then the switch is cancelled). Normally this short live probe (about 1 s) runs after the switch preparation. In parallel mode it starts at the decision, runs alongside the preparation, and its answer is taken right before the commit. What it changes: parallel_recheck: After the preparation (off) → In parallel with the preparation (on) (parallel-recheck) · Re-check the primary (has it recovered?) in parallel with the switch preparation instead of after it. · Change of the time to transfer, 40 s drop (vs off): simulation ours 0 s, scientific −1 s [−1–−1, 95 % CI] — router measurement pending · Extra switches per day (vs off): simulation ours 0 /day, scientific 0.15 /day [0.02–0.28, 95 % CI] — router measurement pending · Off until measured on the router (owner 05.11.2026).

Fast segment of the master slider (-0.1 ... -0.2) — experimental. Method: Fast segment: leave after 2 failed probes in a row — science: Detection theory: an "OR" threshold rule on top of the probabilistic model (early trigger). An "OR" rule is added to the model: if the last 2 full probes of the channel (DNS + HTTPS) failed in a row, the product leaves without waiting for the model probability. Dense probe every 4 s. The return and the reserve verdict stay on the model. What it changes: slider_fast: Closed (off) → Open (on), position -0.2 (fast-segment) · Opens two positions faster than 0 (leave after 3 or 2 failures in a row). Turning it on does not move the slider: you choose the position yourself. · Downtime per day (t = 0 vs t = -0.2): simulation ours 215 s/day [206.4–223.6, 95 % CI] n=12, scientific 152.8 s/day [146.4–159.2, 95 % CI] n=12 · -29 %; at -0.1: 176.7 (-18 %) — router measurement pending · Extra switches per day: simulation ours 0.54 /day [0.3–0.78, 95 % CI] n=12, scientific 0.63 /day [0.35–0.91, 95 % CI] n=12 — router measurement pending · Almost all of the gain comes from assumed hour-long 20-30 % loss episodes; without them -0.3 to -3.3 s a day.

Turbo positions (-0.3 ... -0.7) — experimental. Method: Turbo: minimum downtime — science: Detection theory: the extreme end of the speed vs false-alarm trade-off. The fastest end of the slider, only with the owner consent. At t = -0.5 a heartbeat verdict is added to the model and the "2 failed probes in a row" rule: 5 lost echoes in a row while the reserve answers; dense probe every 3 s, theta 0.5, short blackout 2 s. What it changes: slider_turbo: Locked (off) → Unlocked, position -0.3 (turbo) · A heartbeat verdict after 8 down to 3 lost beats: leaves even earlier, at the price of extra switches. · Downtime per day (t = 0 vs t = -0.3): simulation ours 215 s/day [206.4–223.6, 95 % CI] n=12, scientific 148.3 s/day [141.1–155.5, 95 % CI] n=12 · at -0.7: 135.1 — router measurement pending · Extra switches per day: simulation ours 0.54 /day [0.3–0.78, 95 % CI] n=12, scientific 1.33 /day [0.81–1.85, 95 % CI] n=12 · at -0.7: 4.65; the consent allows up to ~8 — router measurement pending · Changed only in Auto-adaptation after you type the consent words; never from this list.

Network advisor mode — experimental. Method: Network advisor in advice mode — science: Decision theory: decision support (gives a recommendation, the human decides). At night the advisor replays the network journal at different slider positions and finds the best by golden-section search. The advisor watches the network and proposes settings but applies nothing itself. What it changes: advisor_mode: Advice → Auto (advisor-advice) · Advice: the recommendation is shown and you apply it. Auto: the advisor moves the slider itself (at most 0.1 at a time, once per 20 h, never during an outage). · Saving on a synthetic week with 22-28 s blackouts x12 a day: simulation ours the same advice, applied by you, scientific 20.6 % · slider to 0.40: -55.5 s/day downtime — router measurement pending · Auto becomes the default only after a 7-day check of the advisor on the MT3000.

CUSUM trigger of the dense check episode — experimental. Method: CUSUM loss trigger — science: Statistical quality control: CUSUM (E. S. Page, 1954); here the loss variant - a sum of log-likelihood ratios over each heartbeat echo. Each heartbeat beat adds evidence: a lost echo adds, an answered one subtracts a little (never below 0). When the sum passes the threshold the detector only starts a dense check of the channel; it never switches. Catches moderate persistent loss (from about 15 %) that does not produce "2 in a row". What it changes: cusum_trigger: Off → CUSUM on (cusum-trigger) · A cumulative-sum test on the check results starts the dense checks earlier when loss creeps up. · Mean time to the decision at 30 % loss (RMST): simulation ours 629 s n=300, scientific 252 s n=300 · -377 +/- 82 s — router measurement pending · Decisions per day in noisy hours: simulation ours 1.38 /day n=7, scientific 1.57 /day n=8 · 8 vs 7 decisions in 122 h — router measurement pending · Off: the pre-registered noisy-hour rule failed (1.38 -> 1.57 decisions a day).

Kalman watch of the response time (CHANNEL-CONGESTED) — experimental. Method: RTT watch (Kalman filter) — science: Estimation theory: the Kalman filter (R. E. Kalman, 1960), here a level + trend model of log round-trip time. The filter smooths the heartbeat round-trip time and gives a soft "channel congested" signal (CHANNEL-CONGESTED) when delay is clearly above normal. Not a suspicion and not a switch. What it changes: rtt_watch: Off → Kalman watch on (rtt-watch) · A soft signal when the response time of a channel rises steadily; it never switches by itself. · Detection of a 3x response rise over 2 minutes: simulation ours no signal, scientific 52 s · median, detected in 100 % of runs; 0 false a day — router measurement pending · Off pending router data: the simulated RTT is an assumption.

How the best server is picked — experimental. Method: Best-server pick by Bayes — science: Bayesian statistics: each server keeps a distribution of its possible speed and availability, old data fade (half-life 1 h); plus the multi-armed bandit idea (UCB) - sometimes measure little-known servers. A channel has several servers. The Bayesian model accumulates data and changes server only when the probability "another is faster" is at least 0.95. What it changes: server_pick_model: Simple, the 20 % rule → Bayesian (server-pick-bayes) · The 20 % rule, or a Bayesian upper-confidence rule. Applies only when "Pick the best server" is on. · Useless server changes per day, 2 equal servers: simulation ours 41.94 /day n=40, scientific 0.59 /day n=40 — router measurement pending · Time to find a server 10 % better: simulation ours 13 min n=40, scientific 251 min n=40 — router measurement pending · Bayes makes far fewer useless changes but finds a better server much more slowly.

Connection reset after a switch (flow_reset) — experimental. Method: Flow reset after a switch — science: Not a separate science but networking practice: Linux connection tracking (conntrack) and NAT. No scientific model is claimed. After a verified switch, connection-tracking (conntrack) entries still NATed to the former tunnel are deleted; applications get a refusal at once and reconnect. Router management, incoming connections and the new tunnel are untouched. What it changes: flow_reset: Reset after the switch (on) → Keep old connections (off) (flow-reset) · After a switch the router drops the old connection-tracking entries so that apps reconnect at once. · Application downtime per 15 s outage: simulation ours 54.8 s, scientific 23.6 s · estimate, range 15-25 s — router measurement pending · On; changed only in /etc/config/homensai_vpn (option flow_reset '0').

Golden-ratio phases of the checks — rejected, removed. Method: Check phases by the golden ratio — science: Number theory and scheduling: the golden-ratio sequence (steps of 0.618 of the period) spreads points evenly for any number of tasks (a low-discrepancy sequence). The checks of one pass would start at golden-ratio offsets instead of equal offsets. The study found it worse than even spacing, so the product keeps even spacing. What it changes: Even spacing (product) → Golden-ratio phases (golden-phases) · Spacing the checks of a pass by the golden ratio instead of evenly. · Relative peak load, K = 2, no drift: simulation ours 1, scientific 1.44 — not comparable · Rejected: worse than even spacing in 21 of 36 cells (e.g. K = 2: peak 1.44 vs 1.00). The product keeps even spacing.

Fibonacci pauses for returns to a flapping primary — rejected, removed. Method: Fibonacci pauses for returns to a flapping primary — science: Combinatorics: Fibonacci numbers as growth steps of a pause (each step about 1.618 times the previous one, softer than doubling). The hold before returning to a primary that keeps failing would grow by Fibonacci steps instead of doubling. The study found it more costly, so the product keeps doubling. What it changes: Doubling (product) → Fibonacci steps (flap-fibonacci) · Growing the hold before a return by Fibonacci steps instead of doubling. · Study cost (lower is better): simulation ours 1333 n=3, scientific 1470 n=3 — not comparable · Rejected: cost 1470 vs 1333 (+10 %), worse in 7 of 8 combinations.

Other scientific methods of the product (no choice in this section): Hidden Markov model, fast preset — science: Probability theory: a hidden Markov model (L. Baum et al., 1960s) over a burst-loss channel model (Gilbert-Elliott channel). The product only updates the probabilities after each probe (filtering); there is no Baum-Welch training, the parameters come from the study. The product keeps probabilities of six channel states (healthy, light loss, heavy loss, short blackout, long outage, dead DNS) and leaves when the probability "the failure lasts at least 20 s more" reaches the threshold theta. The fast preset: a lower threshold and a shorter assumed short blackout. What it changes: failure_model: hmm (theta 0.8, mean short-blackout duration 4 s) -> hmm-fast (theta 0.7, 3 s). (detector-hmm-fast) · Master slider t = 0 — science: Multi-objective optimisation: a Pareto front (compromises that cannot be improved on two indicators at once) reduced to one slider; the speed vs false-alarm trade-off of detection theory. One slider sets the detector thresholds and return dwell times together. t = 0 is the fast end without the fast segment. What it changes: Owner values (theta 0.8, short blackout 4 s, return threshold P(G) 0.90, primary_stable 120, rescue_stable 10; not a slider point, by metrics nearest t about 0.8) -> t = 0: theta 0.6, 3 s, P(G) 0.80, primary_stable 120, rescue_stable 5. (slider-zero) · Master slider t = 1 (reliable) — science: Multi-objective optimisation: Pareto front, the cautious end of the slider (speed vs false-alarm trade-off). The same slider at its cautious end: rides out a failure longer and waits much longer before returning to the primary. What it changes: Owner values (theta 0.8, 4 s, P(G) 0.90, primary_stable 120, rescue_stable 10) -> t = 1: theta 0.6, short blackout 8 s, P(G) 0.99, primary_stable 300, rescue_stable 20. (slider-reliable) · Lua 1 s fast detector — science: Failure detection: heartbeat with frequent polling. A light process in the Lua monitor sends an echo through each Auto channel once a second. 2 lost beats in a row make the channel a suspect: dense full checks start, and Auto decides the switch by its own rules. The heartbeat itself never switches (except in turbo). What it changes: lua_fast_detect: on by default (since 2.0.0-alpha24); no page switch, only the UCI option turns it off. (lua-fast-detect)

On-router experiments (page Experiment, the scientific methods of the catalogue): each method compares itself with your settings on live traffic, with the same measures, the 4 states (better / worse / same / not tested) and the time needed from the power calculation. Start and Stop (with a confirmation that keeps the partial data) as usual, optional Telegram summary. A method that no product setting switches, or one that needs your own typed consent first, is shown greyed with the reason and its code and cannot be started from the page; the program never types a consent for you.

Fast HMM detector (HMM-fast) — shadow (no risk, nothing switched); primary measure: Detection delay; written through: nothing: shadow

Classic: N failures in a row — shadow (no risk, nothing switched); primary measure: False alarms per day; written through: nothing: shadow

Model OR 2 failures in a row — shadow (no risk, nothing switched); primary measure: Detection delay; written through: nothing: shadow

Rarer reserve checks (60 s) — alternating periods ours / method with a washout; primary measure: Probe load per hour; written through: Settings -> For experts -> Detector and sensors (setup_detector)

Heartbeat "2 of 3 targets" — alternating periods ours / method with a washout; primary measure: Unnecessary departures per day; written through: Settings -> For experts -> Detector and sensors (setup_detector)

Re-check next to the preparation — alternating periods ours / method with a washout; primary measure: Unnecessary departures per day; written through: Settings -> For experts -> Detector and sensors (setup_detector)

Retry pause: fixed 5 s — alternating periods ours / method with a washout; primary measure: Time on the reserve; written through: Settings -> For experts -> Detector and sensors (setup_detector)

Return pause: half-life (RFC 2439) — alternating periods ours / method with a washout; primary measure: Departures to the reserve per day; written through: the recovery settings (setup_recovery; Auto is stopped for the change and started again only if it was on)

Return to the primary after 30 s of calm — alternating periods ours / method with a washout; primary measure: Time to return; written through: the recovery settings (setup_recovery; Auto is stopped for the change and started again only if it was on)

Stay on the reserve after a failover — alternating periods ours / method with a washout; primary measure: Time on the reserve; written through: the recovery settings (setup_recovery; Auto is stopped for the change and started again only if it was on); when your setting already equals the method, it is compared against recovery_return_policy=healthy_primary (the result reads the other way round)

Probe spread switched off — alternating periods ours / method with a washout; primary measure: Probe load per hour; written through: Settings -> For experts -> Detector and sensors (setup_detector)

Master slider t = 0 — alternating periods ours / method with a washout; primary measure: Detection delay; written through: the master slider position (the advisor's safety rules; your exact values come back)

Master slider t = 1 (reliable) — alternating periods ours / method with a washout; primary measure: Unnecessary departures per day; written through: the master slider position (the advisor's safety rules; your exact values come back)

Best-server pick by Bayes — alternating periods ours / method with a washout; primary measure: Probe load per hour; written through: Settings -> Best-server pick (setup_response)

CUSUM loss trigger — alternating periods ours / method with a washout; primary measure: Detection delay; written through: Settings -> For experts -> Detector and sensors (setup_detector)

RTT watch (Kalman filter) — alternating periods ours / method with a washout; primary measure: Probe load per hour; written through: Settings -> For experts -> Detector and sensors (setup_detector); when your setting already equals the method, it is compared against rtt_watch=false (the result reads the other way round)

Flow reset after a switch — Not available: flow reset has no page switch (on by default, only the UCI option flow_reset 0 turns it off). The experiment changes only settings the page saves through its validated path, so this method cannot be compared this way. EXPERIMENT-NOT-SWITCHABLE

Lua 1 s fast detector — Not available: the Lua fast detector has no page switch (on by default, only the UCI option lua_fast_detect 0 turns it off; the monitor re-reads it). The experiment changes only settings the page saves through its validated path. EXPERIMENT-NOT-SWITCHABLE

Turbo: minimum downtime — alternating periods ours / method with a washout; primary measure: Detection delay; written through: the master slider position (the advisor's safety rules; your exact values come back). Turn turbo on yourself first: Settings → Auto-adaptation → "Unlock turbo", typing the consent. The program never types the consent for you; after that the experiment can start. EXPERIMENT-TURBO-ACK-OWNER

`advisor-advice` (advisor_mode=advice) — Removed from the experiments: there is nothing to compare with while the mode «auto» is closed; to come back after the 7-day check of the advisor. The advisor mode itself is unchanged.

Full tables with sources: docs/EXPERIMENTS.en.md.

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Experimental settings: our method or the scientific one.
You want to choose between our rule and a scientific method and see whether it is worth it: what the simulator predicted and what the router measured.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="provider-servers-vanish"></a>
## Why a VPN provider’s servers disappear and how the module handles it

You saw «VPN connected, but no internet», or you want to know why the module keeps its own up-to-date list of provider servers.

What happens at the provider. Big providers (NordVPN is the example we checked) regularly upgrade and retire servers. NordVPN says it upgrades its servers network-wide, that every upgraded server gets a NEW IP address, and that manually saved configuration files stop working because of it. It also moves to fewer but more powerful servers, on its own hardware, running from memory only. A retired server disappears from the provider’s name system (DNS) and from its public list. Other providers do the same (Proton publishes the replacements of removed servers).

Why every server has its own key. In WireGuard each NordVPN server has its own public key (live check 01.12: 282 different keys for 282 servers of one country). A city address such as «berlin.de.wg.nordhold.net» is a pool: each time it answers with a different server of the city. A saved tunnel that holds the key of one server and the address of the pool gets a handshake only when the pool happens to return exactly that server.

Why «Connected», but no internet. When the server of the saved tunnel is retired, the pool never returns it again: there is no handshake and no traffic. The GL client still shows «Connected» (it only knows that the tunnel is switched on), and the kill switch correctly forbids going around the VPN. The result: «VPN is on, internet is gone» until the tunnel is replaced by a working server. This really happened on a router in December 2026: the tunnel held the key of a server that had been retired.

What the module does by itself. (1) A server is known by its NAME (for example «de1273.nordvpn.com»); the address and the key are taken from the provider’s list by that name. A city pool is never written down together with a fixed key: the module resolves the pool to an address, finds the server with that address in the list and takes THAT server’s key (VPN-OWN-679). (2) If the name no longer resolves and the server is not in the list, the module recognises «the server was retired by the provider» (VPN-OWN-681, not «temporarily dead»), takes it out of the walk and, when possible, replaces it with a server of the same city. (3) If the address of a server changed, the new one is taken from the list. (4) Servers of the GL list that have no key are completed the same way (VPN-OWN-682 and VPN-OWN-683 explain when it is not possible). (5) A provider auto-pool (in this build; checked on a router in the night acceptance): for the cities and protocols in use the module keeps a ready list of servers (by default up to 10 per city and protocol; settings autopool, autopool_max, autopool_every), refreshes it on schedule and at once when a server dies, checks that the servers are alive and replaces the dead ones (codes 684, 685, 686; address change 692, key change 690). Every live OpenVPN server of the pool gets a login by the golden rule, so the walk is longer; the limit is configurable. (6) Every request to the provider’s list and DNS goes only through a VPN tunnel, never directly: with no live tunnel nothing is asked (VPN-OWN-680) and the traffic is not released.

What you see. Each such event has a code VPN-OWN-NNN, a numeric code 005-015-NNN and a plain explanation: 678 (servers wait for the check), 679 (proven servers joined the module copy), 680 (the check did not run: no live tunnel), 681 (a server was retired by the provider and replaced), 682 and 683 (a server without a key is not completed, and why). The codes are in «Help › Error codes», in the page journal and in Telegram. The indicator of the pair shows a working tunnel or the wait without internet. When internet is lost, the page and Telegram say so with the code. You do not need to do anything: the module keeps the list up to date itself; the only manual step, if a server is not completed, is described in the code text.

Sources (public). NordVPN: https://nordvpn.com/blog/nordvpn-server-upgrade/ · https://techradar.com/vpn/vpn-services/nordvpn-starts-a-network-wide-server-overhaul-most-users-wont-notice-a-thing · fewer but more powerful servers: https://www.techradar.com/vpn/vpn-services/vpn-server-count-doesnt-matter-nordvpn-throws-a-challenge-to-the-vpn-industry · own hardware: https://nordvpn.com/blog/nordvpn-colocated-servers/ · memory-only servers: https://nordvpn.com/ja/blog/ram-based-servers/ · Proton: https://protonvpn.com/support/protonvpn-server-removed . See also: «How «Own VPN» works: the whole guide with diagrams».

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Why a VPN provider’s servers disappear and how the module handles it.
You saw «VPN connected, but no internet», or you want to know why the module keeps its own up-to-date list of provider servers.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="project-problems"></a>
## What problems the project solves

You want to know in plain words what the module does for you and what it does not do yet.

«Connected», but no internet. GL shows a tunnel as connected when it is only switched on; a dead server is not noticed. The module checks real traffic (handshake, a probe through the tunnel, a check of the internet from the router) and changes the server itself. You do not sit without internet waiting for someone to notice.

No walk through servers. In GL’s own VPN client we found no automatic walk through the servers of a provider. The module walks all live servers of one protocol one by one (the golden rule), then the other protocol. A single dead server is no longer a reason to go to the router page.

WireGuard and OpenVPN are not switched between each other. When the whole protocol is blocked or down, the module moves to the other one (WireGuard ↔ OpenVPN) by the same rule. The network works where one protocol alone would not.

Internet disappears during a switch. The bridge (on by default): while the servers of one protocol are walked, the network goes through a live tunnel of the other protocol; the pause is seconds. The outage guard limits the wait without internet to 180 s when some server answered recently. Bridge off is the strict mode: the page shows the expected wait beforehand.

Traffic leaks past the VPN. Never directly: during a switch, at boot, after a power cut and when no server answers, the block (kill switch) holds the network. Requests of the module itself (provider lists, DNS, Telegram, news) also go only through a VPN tunnel.

The provider retires servers and changes addresses. See the topic «Why a VPN provider’s servers disappear». The module notices a retired server (code 681), takes the address and the key from the provider, replaces the server by itself. A provider auto-pool keeps a reserve of live NordVPN servers for the cities and protocols in use (by default up to 10 per city and protocol; settings autopool, autopool_max, autopool_every), refreshes it on schedule and at once when a server dies, only through the tunnel (codes 684 refreshed, 685 failed, 686 off; address change 692, key change 690). In this build; checked on a router in the night acceptance.

A city pool together with another server’s key breaks the tunnel. Each WireGuard server has its own key, a city pool answers with different servers. The module never writes a pool with a fixed key: it takes the key of the very server the pool returned (codes 678–680, 683).

Providers limit OpenVPN logins. A measured login pace (not guessed), a liveness check of a host without a login, one session per account by default (1–20 in the settings). Dead hosts do not spend logins. The numbers hold for the measured combination only (see «Known limitations»).

A whole provider is unreachable. The reserve provider (for example NordVPN → Proton) takes the network when every live server of both protocols of the main provider was tried, and the network returns by itself after stable answers. Proton was not measured, so its limits are not guaranteed.

One tunnel for everything. Lanes: chosen devices and sites go through their own countries and servers, each lane with its own reserve; the page counts account sessions «needed N / allowed M».

A power cut or reboot. After the start the block comes up before the network, the mode goes on, the module remembers which servers failed. Power-cut acceptance with every physical scenario is a separate item (not done).

Errors that cannot be understood. Every message has a code VPN-OWN-NNN, a numeric code and a plain explanation; an error database with search that works without internet; Help with diagrams; indicators of every mode on the main page.

Telegram. Notices with a code and its decoding. A mode «Only when the internet is lost»: a message about the loss (code 669), about the return (670), a daily summary (671), a fold at the hourly limit (672). In this build; checked on a router in the night acceptance.

What happened last night. Optional logs on a USB stick (many days, with a recovery kit). A record of every internet loss on the stick with its cause (codes 669–676: loss and return, a daily summary, kernel and system-log lines, the previous boot, a short drop; DNS through the tunnel 687/688; hardware acceleration state 689). Nothing is recorded while GL holds the control (-112). In this build; checked on a router in the night acceptance.

Flash memory of the router wears out. The state journal is written in measured portions with an hourly budget; a flash wear indicator warns at 70 % and 90 % (codes 536, 537).

GL silently overrides the module. On the GL admin pages a note «VPN runs through HomenS.AI Own VPN» is shown and GL’s own VPN buttons are caught (can be switched off); the module’s own state is not changed behind your back.

Servers must be entered by hand. Import of servers from GL and of .ovpn / .conf files of any provider, with a provider limit profile marked «measured / official / not measured».

The guest network. The guest and the other networks of the router go through the VPN by default; any network can be left «direct» only by your own choice.

Hardware acceleration can skip the VPN. If flow offloading (HNAT, Shortcut-FE) is on, the gate of the mode does not let it start (code 049), because such traffic can bypass the rules.

Unknown hardware and firmware. The mode works only on verified models and firmware and checks them at every enable and start (codes 044, 466); if in doubt, control goes back to GL.

Unsafe install and upgrade. Releases are signed (checksum, signature, key fingerprints in the README); an install guide with rollback; a safe return to GL before a firmware upgrade.

Is our decision better than the alternatives?. A science «shadow» compares the module’s failure detection with alternative methods and records measurements; it changes nothing in the network.

Honesty and limits. Honestly: «GL does not have this» means that we did not find it in GL’s own VPN client on firmware 4.11.0; it may be solved piecemeal elsewhere. Where it was not measured, we say so. Not verified or not done: IPv6 through the tunnel, the GL-MT6000 in continuous mode, an external LAN client, a 24-hour run of this package, every physical power-cut scenario, Proton and Mullvad limits. See also: «Why a VPN provider’s servers disappear and how the module handles it».

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: What problems the project solves.
You want to know in plain words what the module does for you and what it does not do yet.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="not-supported"></a>
## Plain OpenWrt and other models

00-prerequisites.sh prints PLAIN-OPENWRT-MONITOR-ONLY, NOT-SUPPORTED (FIRMWARE-NOT-OPENWRT, PLAIN-OPENWRT-NOT-SUPPORTED, MONITOR-ONLY-DEPLOYMENT), VPN-PACKAGES-MISSING, NO-VPN-CHANNELS or ONE-VPN-CHANNEL, or the page shows «OpenWrt · board · monitoring only».

What: GL.iNet firmware on the GL-MT3000 (monitoring and continuous Auto) and the GL-MT6000 (monitoring); since 2.1.0-alpha12 also plain OpenWrt 21.02 to 24.10 on any board, for monitoring only. Not supported: no OpenWrt at all, apk-based OpenWrt 25.x, GL.iNet firmware on other models without the monitor-only switch.

Plain OpenWrt: the channels are the netifd WireGuard interfaces and the OpenVPN client instances (each OpenVPN instance needs a netifd interface on its tun device: PLAIN-OVPN-NO-INTERFACE); the package sets monitor-only mode itself after the installation; Up / Down / Bring up go through netifd and the openvpn init script, without any GL.iNet lock. Auto is not offered (verified only with GL.iNet 4.11.0), the speed test needs a GL tunnel mark.

Channel buttons (R14, plain OpenWrt only): Settings → System and diagnostics → «OpenWrt channels: up / down» lists the WireGuard and OpenVPN channels of this router with their state and three buttons each: Up, Down and Bring up (down and straight back up). Every press asks for a confirmation and then answers done or a PLAIN-CHANNEL-* code (for example BUSY: another press is running; DISABLED: enable the channel in LuCI first; COMMAND-FAILED: netifd or the OpenVPN init script refused). A lost answer is told as unknown, never as success: reload the page and look at the state. On GL.iNet firmware the button does not exist: the GL.iNet panel controls its channels.

What to do: no WireGuard and no OpenVPN (VPN-PACKAGES-MISSING): run the FIX line or install-all.sh with --install-router-packages (your consent). Fewer than two channels (NO-VPN-CHANNELS / ONE-VPN-CHANNEL): after the installation use "Add a VPN channel" (a provider .conf or .ovpn). On a NOT-SUPPORTED system install nothing; never pre-create /etc/config/homensai_vpn (opkg then keeps it and the program runs without its defaults).

### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Plain OpenWrt and other models.
00-prerequisites.sh prints PLAIN-OPENWRT-MONITOR-ONLY, NOT-SUPPORTED (FIRMWARE-NOT-OPENWRT, PLAIN-OPENWRT-NOT-SUPPORTED, MONITOR-ONLY-DEPLOYMENT), VPN-PACKAGES-MISSING, NO-VPN-CHANNELS or ONE-VPN-CHANNEL, or the page shows «OpenWrt · board · monitoring only».
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```

<a id="terms"></a>
## Terms of use (experimental software)

What you accepted on the first screen. The full text is DISCLAIMER.md in the project repository.



The current versioned operational terms are reproduced below. Their early test description is historical; current hardware/mode qualification is determined by Router readiness and the current guide. Removing the package still requires normal lifecycle/recovery checks.
# Experimental software: operational terms and licensing

[Русский](../DISCLAIMER.ru.md)

**HomenS.AI Auto VPN is experimental software.** Read this before installation or use. A versioned acknowledgement is shown at first run; automatic switching cannot start until the current terms are accepted. These operational terms supplement, and do not replace, the [software LICENSE](../LICENSE).

1. **Experimental and device-specific.** This software is under development, and testing/qualification applies only to the exact configurations documented in the current test and readiness guides. Do not assume that every GL-MT6000, GL-MT3000, firmware revision, or operating mode is qualified.
2. **Possible network interruption.** VPN switching may disconnect calls, downloads, devices or sessions. A bug or unexpected state may require manual recovery. Maintain an independent way to reach the router and internet; check your encrypted backup and recovery procedure before upgrading.
3. **Changes to router settings.** The application can reorder existing VPN routing rules and temporarily adjust firewall rules. It is not GL.iNet firmware. Stop Auto and follow documented recovery/lifecycle steps before upgrading or uninstalling; removal may be refused while a transaction is active.
4. **License and payment.** The current source distribution is governed, where applicable, by the **HomenSAI Personal & Commercial Source License v1.0**. Unmodified personal non-commercial use is free; use by or for any business or organization requires a separate **paid written license**. Code changes, redistribution, resale and integration need the rightsholder's **prior written consent**. Keep the developer notice **Serhii Khomenko — https://homensai.com**. See [LICENSE](../LICENSE), [LICENSING.md](../LICENSING.md), and [commercial licensing](../COMMERCIAL-LICENSING.md). Copies released earlier under their original licence terms keep those terms (see LICENSING.md).
5. **No warranty and limitations.** The software is supplied "AS IS" to the maximum extent permitted by applicable law. Use it at your own risk; the license contains the applicable liability limitations and non-excludable exceptions.
6. **User responsibility.** You are responsible for your network, VPN accounts, VPN provider rules, and applicable laws. Never rely on this experimental system where network interruption could threaten life, health or physical safety.
7. **Optional reports.** Telegram reporting, if enabled, sends summaries through Telegram servers with a bot token stored locally. Nothing is sent through Telegram unless you configure this feature.
8. **No guaranteed support.** Support, maintenance, uninterrupted operation and compatibility are not promised. Future releases and operational terms may change; updated terms may require another acknowledgement.

These operational terms do not replace third-party licenses or statutory rights. They are not legal advice.

## How acknowledgement works

On first use, the LuCI screen presents these operational terms and two confirmations. The version/time are stored on the router. Until accepted, Auto switching is refused (`TERMS-NOT-ACCEPTED`). A changed terms version requires acknowledgement again.

Acceptance here does **not** grant Commercial Use, modification or redistribution rights; obtain a separate agreement with the rightsholder first where applicable. If you disagree, do not start Auto, and use the normal documented safe uninstall procedure.

Operational terms version: **2**. License text version: **1.0**.



### Diagnostic prompt

```text
Diagnose this HomenS.AI Auto VPN problem on the specific router I identify: Terms of use (experimental software).
What you accepted on the first screen. The full text is DISCLAIMER.md in the project repository.
Ask only for missing symptoms, target address, operating system and secure tool access. Start read-only: verify actual board/firmware, installed/running version, current monitor/Auto/pair state and fresh evidence relevant to this section. Compare expected behavior with observations and narrow the cause step by step. Use terminal/browser tools yourself when available; otherwise state what you cannot execute and ask for one useful observation at a time.
Do not request secrets in chat or print full configs. This is diagnosis only: no network/firmware/package/settings changes, Auto Start/Stop, fault tests, messages or terms acceptance without a separate repair instruction. Do not bypass refusals. Report facts, hypotheses, exact error codes, checked/unchecked areas and the smallest supported fix; preserve the stopping point.
https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/CURRENT-STATUS.md
```
