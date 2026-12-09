<!-- doc-role: current-generated-training -->
# Interactive learning guide

[Help topics](BUILTIN-HELP.en.md) · [Current state](CURRENT-STATUS.md)

Open Help immediately after Settings, then Start or continue training. Lesson and question buttons allow direct navigation. Each question has an explanation before its choices. Check an answer to grade it; unchecked choices receive no credit. The result lists all questions, checked count, current score, first-attempt successes and total checks. Review missed questions retains correct answers and repeats only incorrect/unanswered questions. Scores do not certify router readiness or start Auto.

## 1. What this system is

The application monitors existing OpenVPN/WireGuard clients. Primary and reserve are roles, not protocol names. Configure servers and keys in the stock GL.iNet VPN app.
On the prepared supported MT3000, explicit Auto Start can start the saved pair and select its traffic policy. It recovers after confirmed failure; primary return follows the saved policy and operator preference.
Why this project has so much mathematics, physics and biology. These experiments exist because the author, Serhii Khomenko, has always loved these sciences, even though they never came easily to him. That is why every idea is tested honestly: compared with the previous method in the simulator and on the router, and only what is really better is kept.
New in the 2.1.0-alpha9 line: Auto no longer leaves the primary on every hiccup (a probability model decides, not three failed checks in a row; experimental: chosen in simulation, not validated on hardware); an advisor can suggest, once a night, how fast to react through one slider (modes Advice, Auto, Manual; Advice is the default); Auto tells a router without internet (WAN-DOWN) from a failed tunnel; a changed VPN-server key is reported and accepted only by you; the first-run wizard can be skipped. All of this is tested on a PC and not yet verified on the router.

Example: primary fails repeatedly → healthy reserve is confirmed → its route is selected. Return follows policy.

Only a saved, validated pair is managed; no credentials are created.

## 2. Before you start: two ways to connect

Prepare two ways to reach the router: a laptop connected by a LAN cable, and a device on the same router’s Wi-Fi (preferably a separate phone). Verify both reach the intended device before the first tests.
The cable is the reliable path for tests: it does not depend on Wi-Fi. Wi-Fi shows what your family devices will really experience. A second local path can help if the first fails, but does not guarantee access if the router itself is unavailable. Two adapters with the same subnet can reach different routers; do not send credentials until the management path is verified.
Also keep mobile data on your phone: it works even when the router VPN is broken.

Example: laptop on the cable runs the check; the phone on Wi-Fi opens a site to confirm that Wi-Fi users have internet too.

Never test only from one device that you cannot afford to lose.

## 3. First start

On the first visit the first-run wizard opens: Router → Channels → Behaviour → Terms and start. The current terms are shown at its last step (or when you first turn Auto on) until you accept them yourself on this router; training can be opened at any time.
Monitoring runs independently of Auto. «Check now» is next to the Auto switch on Home (Console: Channels tab); the Monitoring service lamp is in Settings → System and diagnostics (Console: System tab). A fresh monitor report is not proof that a client has internet.

A green monitoring lamp means fresh observations; Auto is still turned on separately with its switch.

Grey means waiting for the router, red means a proven failure: open Help ("? Help" in the Simple view; Console: System tab).

## 4. Setup

Wizard step 2 «Channels», later Settings → Channels: primary and reserve (Console: Channels → Change the channel pair): choose two different configured clients. Each choice represents the profile already assigned to that client; two servers of one client are not two independent channels.
To change a VPN server or protocol binding, use the stock VPN page and refresh Auto VPN. Saving the pair changes application metadata; it does not import keys or change server credentials.
How fast to switch, Router load and the optional Telegram reports are wizard step 3 «Behaviour»; speed test parameters are in Settings → Speed test: parameters. Review in step 4 «Terms and start»; Save without starting never starts Auto.

Example: M (main) = Germany · WireGuard; R (reserve) = Netherlands · OpenVPN.

The bot token is a secret. Never post it or send it to anyone.

## 5. Step 1: check the VPNs, Step 2: turn on Auto

On Home (Console: Channels tab) press “Check now”. It tests right away which connected VPNs give internet. Fix problems first.
Step 2: use the readiness list for your actual mode. Prepared-MT3000 router-probed IPv4 Auto checks the two channels on the router; a LAN helper is optional for additional client-path proof. A separate client-confirmed trial requires its own helper. Turn Auto on only when your mode is ready.
What is the LAN helper? A small PowerShell 7 script (plain text, you can read it) that runs on your Windows computer, not on the router. Install PowerShell 7 once, put the two downloaded files in one folder and start the launcher, then choose mode 1 (check only) first:
The Auto switch says whether Auto is on or off. The chip «Traffic here» marks the channel carrying your traffic, «Standing by» the other one. A green channel lamp means the channel works, not independent proof of Internet for every client; yellow means a check or a switch; red means it does not respond; grey means no fresh data. Inspect fresh channel checks for availability.
To choose a route manually, press Switch here on the Primary or Reserve card (Home, or the Channels tab of the Console) when the button is available, then wait for confirmed selection. A queued request is not completion; the status shows the switch until the router confirms it. Manual selection never turns Auto off: Auto keeps watching the chosen channel and moves traffic to the other one if it fails.
Use the Auto switch to request startup or shutdown. Wait for the actual final state. Turning Auto off does not stop monitoring; managed shutdown may restore the original routing/interface settings. If a working reserve is retained, press Switch here on the Primary card when the primary works; a retained reserve that itself fails (proven by a fresh check) is rescued to a healthy primary by Auto after a short stability wait.

Example: “2 of 2 VPNs work” confirms router observations for both paths; it does not certify every LAN client.

Do not turn Auto on when you cannot afford a short interruption (a call, a download).

## 6. Reading the two views

Simple view: Home starts with the status and the Auto switch, then the two channel cards with «Switch here», Events and reasons, Last 24 hours and Tests; Settings holds everything needed rarely. Console view: the status strip with the Auto switch stays on top, and the tabs Channels, Auto, Servers, Log and System show the same readings in more detail. Switch views with ☰ / ▦ next to the language button. A queued command remains pending until the router confirms it.
The channel cards show primary first and reserve second with protocol, server and country where observed and the response (ping by default, or the three-site HTTPS mean); the 6-hour response chart is under Last 24 hours on Home and on the Channels tab of the Console. The Servers tab lists the servers of each channel with their ping (measured while Pick the best server is on). History is kept within the configured 1–7 days. A lower-delay server shown there does not switch the channel by itself.
Events and reasons on Home shows the latest 5 or 20 rows with the filters All, Switches, Problems and My actions; tap a row to read «why». The Log tab of the Console shows 20 rows and the live log; in the Simple view the live log is in Settings → System and diagnostics. Network checks keep their configured cadence. Settings → History and memory selects 1–2000 live log entries and 1–7 days of detail. Your own actions are marked «(you)»; missing historical outcomes are explained, not invented.

One outage may contain many failed checks. The failure chart counts the episode once.

Speed tests are optional and use traffic: Home → Tests → Speed test (Console: Servers tab); parameters in Settings → Speed test: parameters.

## 7. If the internet is gone

Keep access to the router by cable or Wi-Fi and inspect the selected channel, current measurements and the recorded reason. Open Help → “I have no internet”.
Switch manually only when the requested channel is confirmed ready and its action is available. Working on reserve alone is not a reason to force a return to a failed primary. Manual selection never turns Auto off: Auto keeps watching the channel you chose and moves traffic to the other one if it fails.
Use emergency commands only for the documented recovery situation. Start with read-only show; removing the owned guard is a recovery action, not a general internet fix.

Reserve works and primary is failing: keep the working route and diagnose the primary.

Reading with `show` is always safe; run the other commands only when you need to.

## 8. Safety rules

This is experimental software: it can interrupt your internet. You use it at your own risk and keep another way to reach the router.
Never share the router password, the Telegram token, VPN files or backups with anyone, including chats and support. After tests, change the router password if you typed it anywhere.
With Auto off, monitoring still probes and saves statistics; it does not automatically select another route. Training is not readiness certification.

Example: a person asks in a chat for your token “to help”. Do not send it.

You can come back to this training at any time: Settings → Reference → Help and training (Console: System tab → Help, codes, training).

## 9. Own VPN: the module runs the tunnels

The card Own VPN on the home page shows the state (Off / On / Switching) and who runs VPN now: GL (the default) or the HomenS.AI module. The button only opens the window of the mode. The mode is turned on only by the owner himself, after reading the warning and confirming it; it is never turned on for you.
While it is on, the module is the only owner of the tunnels and follows the SAME settings as the product: the return policy (by default keep the working channel), the order of the walk through the servers, servers of the own channel first, the character of lanes. It keeps no copies with other defaults.
When a server fails, the module first tries the other servers of the SAME channel; a failed server counts as tried for 30 minutes and goes to the end of the queue (a WireGuard server is also blocked for 30 minutes; a failed OpenVPN host is held 180 s, setting ovpn_fail_hold). Only when no live server is left does it move to the other protocol or channel, and it returns to the primary only if the policy says so.

Example: a server of the primary channel falls silent. Own VPN takes the next server of the same channel; if every server of the channel is dead, the pair moves to the reserve channel.

Turn it off in the same window with Give control back to GL: everything returns to GL at once. The mode is off by default.

## 10. Order of servers when one fails

When the server of the working channel fails, Auto first tries the OTHER servers of the same channel; the other protocol is used only when no server of the channel is left. The setting «Order of servers when one fails» (server_order; Settings, group Detector) decides which server comes next.
«Fastest» (the default): the next LIVE server with the lowest delay. «By the GL list»: the server AFTER the failed one in the GL list (No.1, No.2, No.3 ...), wrapping round at the end; the delay never changes this order.
The setting works the same in the pair (primary and reserve) and in the lanes. A server that is known dead or was just rejected is skipped; an unchecked one is probed first. The setting only changes the order: the rule «all servers of the channel first» stays.

Example: servers No.1, No.2, No.3 of the channel, No.2 fails. «Fastest»: Auto takes the live one with the lowest delay (say No.1 or No.3); «by the GL list»: it takes No.3, and after No.3 it wraps round to No.1.

Change it while Auto is stopped. If you do not need a fixed order, leave «Fastest».

## Questions and answer explanations

### 1. What does the system do when Auto is OFF?

With Auto off, the monitor still checks VPNs and records observations. It does not automatically choose another route.

- [x] Only watches and shows the state of your VPNs
- [ ] Switches to the reserve VPN by itself
- [ ] Creates new VPN profiles

### 2. Which ways to connect should you prepare for the first tests? (several answers)

Keep a verified cable path and a second way to reach the intended router, plus mobile Internet for recovery. Two equal private IPs can identify different routers.

- [x] A laptop on a LAN cable
- [x] A device on Wi-Fi
- [ ] Only one device that you cannot lose
- [x] Mobile data on the phone

### 3. What is the right order to start working?

Read and accept the terms yourself, follow the explanation/setup, choose an existing pair and inspect fresh readiness before explicitly starting Auto.

- [x] Accept the terms, check the VPNs, read and confirm the «Own VPN» warning yourself, then enable «Own VPN» with the mode switch
- [ ] Enable «Own VPN» first, read the warning later
- [ ] Skip the terms and switch on at once

### 4. What must pass before Auto can be started?

Readiness is mode-specific. Prepared router-probed Auto and a separate client-confirmed LAN trial require different evidence.

- [x] The readiness checks for the selected mode; the helper is mandatory only for a client-confirmed trial
- [ ] A speed test
- [ ] A Telegram message

### 5. What does the status Works via the reserve confirm?

The green status Works via the reserve means there is internet and the reserve route carries traffic; there is no spare channel until the primary is back. It does not by itself prove the primary is broken; its card shows its own checks.

- [x] The reserve route is selected; primary health is checked separately
- [ ] Everything is on the primary
- [ ] Auto is off

### 6. Which of these is a secret that you never send to anyone? (several answers)

Passwords, bot tokens, VPN keys and complete backups are secrets. Server country is a display label, not an authentication secret.

- [x] The Telegram bot token
- [x] The router password
- [ ] The country of a VPN server

### 7. The internet is gone. What do you do first?

First inspect the router and fresh checks, then use the Help topic I have no internet. Reflashing and deleting profiles are not first diagnostic steps.

- [x] Open the router page, inspect fresh checks and follow the Help topic I have no internet
- [ ] Flash the router firmware
- [ ] Delete all VPN profiles

### 8. Which command only reads the state and is always safe?

The show command reads the state. Stop-auto can change managed routing during recovery; remove-guard changes the owned traffic block.

- [x] homensai-vpn-emergency show
- [ ] homensai-vpn-emergency stop-auto
- [ ] homensai-vpn-emergency remove-guard

### 9. Can you select a channel while Auto is on?

Available manual controls can choose a verified channel while continuous Auto stays on. A queued command is not yet confirmed traffic selection.

- [x] Yes, when the manual control is available and the target passes its checks; Auto continues observing
- [ ] Always stop Auto before any channel selection
- [ ] Channel selection deletes VPN profiles

### 10. Does a successful channel check prove that traffic switched?

A successful check is an observation of a channel. Route changes have their own requested, pending and confirmed events.

- [x] No. A check and a confirmed route change are separate events
- [ ] Yes, every successful check is a switch
- [ ] A successful check means Auto was enabled by the operator

### 11. Does the VPN protocol decide which channel is primary?

Primary and reserve are roles, not protocol names. The application uses an existing pair and does not invent or import VPN credentials.

- [x] No. Primary and reserve are saved roles of the selected pair; configure server credentials in the stock VPN app
- [ ] WireGuard must always be primary
- [ ] OpenVPN must always be primary
