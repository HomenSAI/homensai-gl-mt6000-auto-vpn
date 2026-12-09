# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Whitelisted own-configuration setup. VPN keys/routes are never edited."""
import hashlib
import json
import os
import re
import subprocess
import unicodedata
from uci_result import failure_code
from agent import inventory
from auto_control import control_lock


CONFIG='/etc/config/homensai_vpn'


def harden_config(path=None):
    """The UCI file holds the Telegram token: keep it root-only (0600) after every confirmed write."""
    try:os.chmod(path or CONFIG,0o600)
    except OSError:pass


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('SETUP-RANGE')
    return str(value)


def label(value):
    # No control, format (bidi/zero-width), line/paragraph separator, surrogate or unassigned characters, and not only blanks.
    if (not isinstance(value,str) or not 1 <= len(value) <= 64 or not value.strip()
            or any(unicodedata.category(c) in ('Cc','Cf','Cs','Co','Cn','Zl','Zp') for c in value)):
        raise ValueError('SETUP-NAME')
    return value


def system_payload(arguments, profiles, existing=None):
    if set(arguments) != {'source','target','interval','duration','session_loss','servers'}:
        raise ValueError('SETUP-FIELDS')
    ids={p['id'] for p in profiles}
    if not isinstance(arguments['source'],str) or not isinstance(arguments['target'],str) or arguments['source'] not in ids or arguments['target'] not in ids or arguments['source']==arguments['target']:
        raise ValueError('SETUP-PROFILES')
    if type(arguments['session_loss']) is not bool:
        raise ValueError('SETUP-FIELDS')
    rows=server_rows(arguments['servers'],profiles)
    enabled={row['profile'] for row in rows if row['enabled']=='1'}
    if arguments['source'] not in enabled or arguments['target'] not in enabled:raise ValueError('SETUP-PRIMARY-RESERVE-DISABLED')
    from vendor_observation import current_bindings, tunnel_identity
    by_id={profile['id']:profile for profile in profiles}
    bindings=current_bindings(profiles)
    existing=existing if isinstance(existing,dict) else {}
    def anchor(side):
        identifier=arguments[side];bound=tunnel_identity(by_id[identifier])
        if bound in bindings and bindings[bound]['id']==identifier:return bound
        previous=existing.get('plan_'+side+'_tunnel')
        # Keep an explicitly saved channel through a vendor's member change,
        # only while that exact tunnel still has a known configured member.
        if existing.get('plan_'+side)==identifier and isinstance(previous,str) and previous in bindings:return previous
        return ''
    source_anchor=anchor('source');target_anchor=anchor('target')
    if source_anchor and source_anchor==target_anchor:raise ValueError('SETUP-SAME-TUNNEL')
    return {'main':{'plan_source':arguments['source'],'plan_target':arguments['target'],
                    'plan_source_tunnel':source_anchor,'plan_target_tunnel':target_anchor,
                    'interval':integer(arguments['interval'],10,300),'native_duration':integer(arguments['duration'],1,240),
                    'native_session_loss':'1' if arguments['session_loss'] else '0','setup_complete':'1'},'servers':rows}


def server_rows(servers, profiles):
    """Validate own metadata independently of whether a usable pair exists yet."""
    if not isinstance(servers,list) or len(servers)>400:raise ValueError('SETUP-FIELDS')
    ids={p['id'] for p in profiles}
    rows=[];seen=set()
    for row in servers:
        if not isinstance(row,dict) or set(row) != {'profile','name','channel','priority','enabled'}:
            raise ValueError('SETUP-SERVER')
        if not isinstance(row['profile'],str) or row['profile'] not in ids or row['profile'] in seen or type(row['enabled']) is not bool:
            raise ValueError('SETUP-PROFILES')
        seen.add(row['profile'])
        rows.append({'section':'srv_'+hashlib.sha256(row['profile'].encode()).hexdigest()[:16],
                     'profile':row['profile'],'name':label(row['name']),'channel':label(row['channel']),
                     'priority':integer(row['priority'],1,1000),'enabled':'1' if row['enabled'] else '0'})
    return rows


def telegram_destination(value):
    """Forgiving and still safe (owner 05.11.2026): spaces around a pasted ID go, and the answer of @userinfobot, «Id: 123456789»
    (or its whole text), gives its digits. The exact check of telegram_payload still decides what is saved. The page: tgChatClean."""
    if not isinstance(value,str):return value
    text=value.strip();found=re.search(r'(?:^|\s)id\s*[:=]?\s*(-?[0-9]{1,20})[ \t]*(?:\r?\n|$)',text,re.I)
    return found.group(1) if found else text


def chat_is_bot(chat):
    """a12-112: True for a bot's @username (Telegram: every bot username ends with «bot»). The page: tgChatIsBot."""
    return isinstance(chat,str) and re.fullmatch(r'@[A-Za-z][A-Za-z0-9_]{1,31}',chat) is not None and chat.lower().endswith('bot')


def destination_kept(sent):
    """Review F-14 (06.11.2026): the page sends the reader's mask of the stored destination back when the owner
    leaves it as it is. Only the mask of the destination stored right now keeps it; anything else is a format error."""
    from agent import masked_destination
    from telegram_report import option
    if not isinstance(sent,str) or not sent:return False
    try:stored=option('telegram_chat')
    except (OSError,ValueError,subprocess.SubprocessError):stored=''
    return bool(stored) and masked_destination(stored)==sent


def telegram_payload(arguments):
    from agent import TELEGRAM_MASK
    if not {'token','chat','enabled','interval'}<=set(arguments) or set(arguments)-{'token','chat','enabled','interval','schedule','hour','weekly','monthly','items','layout','what'} or type(arguments['enabled']) is not bool:
        raise ValueError('TELEGRAM-SETUP-FIELDS')
    token=arguments['token'];chat=telegram_destination(arguments['chat'])
    if not isinstance(token,str) or (token and not re.fullmatch(r'[0-9]{6,15}:[A-Za-z0-9_-]{30,100}',token)):
        raise ValueError('TELEGRAM-TOKEN-FORMAT')
    # The reader's mask (inventory telegram_destination) means "keep the stored destination": no telegram_chat is
    # written, and save() checks under the lock that it is the mask of the destination stored right now.
    keep=isinstance(chat,str) and TELEGRAM_MASK in chat
    # Private/group/channel numeric IDs or a public channel username.
    if not keep and (not isinstance(chat,str) or not re.fullmatch(r'(?:-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})',chat)):
        raise ValueError('TELEGRAM-DESTINATION-FORMAT')
    # a12-112 (owner 02.12.2026: the bot's own @username was accepted -> Telegram 403 TELEGRAM-PERMISSION): a Telegram bot username always
    # ends with «bot»; a bot is never the recipient - the owner's chat id is (the page says so before the save: tgChatIsBot)
    if not keep and chat_is_bot(chat):raise ValueError('TELEGRAM-DESTINATION-FORMAT')
    main={'telegram_enabled':'1' if arguments['enabled'] else '0',
          'telegram_interval':integer(arguments['interval'],5,10080)}
    if not keep:main['telegram_chat']=chat
    if 'schedule' in arguments:
        if arguments['schedule'] not in ('interval','daily'):raise ValueError('TELEGRAM-SCHEDULE')
        main['telegram_schedule']=arguments['schedule']
    if 'hour' in arguments:main['telegram_hour']=integer(arguments['hour'],0,23)
    for flag in ('weekly','monthly'):
        if flag in arguments:
            if type(arguments[flag]) is not bool:raise ValueError('TELEGRAM-SCHEDULE')
            main['telegram_'+flag]='1' if arguments[flag] else '0'
    if 'items' in arguments:
        from telegram_items import encode
        main['telegram_items']=encode(arguments['items'])
    if 'layout' in arguments:
        if arguments['layout'] not in ('compact','lamps','timeline'):raise ValueError('TELEGRAM-SETUP-FIELDS')
        main['telegram_layout']=arguments['layout']
    if 'what' in arguments:  # a12-111 rc2: what Telegram sends - all (default) | loss (only when the internet disappears); a12-112: five levels
        if arguments['what'] not in ('all','normal','reliability','errors','loss'):raise ValueError('TELEGRAM-SETUP-FIELDS')
        main['telegram_what']=arguments['what']
    if token:main['telegram_token']=token
    return {'main':main,'servers':[]}


def speed_payload(arguments):
    fields={'enabled','auto_new','budget_mib','duration','streams','daily_mib','busy_mbps'}
    if set(arguments)!=fields or type(arguments['enabled']) is not bool or type(arguments['auto_new']) is not bool:
        raise ValueError('SPEED-CONFIG-FIELDS')
    main={'speed_enabled':'1' if arguments['enabled'] else '0','speed_auto_new':'1' if arguments['auto_new'] else '0'}
    for key,low,high in (('budget_mib',1,32),('duration',2,15),('streams',1,4),('daily_mib',1,1024),('busy_mbps',1,1000)):
        main['speed_'+key]=integer(arguments[key],low,high)
    if arguments['budget_mib']>arguments['daily_mib']:raise ValueError('SPEED-DAILY-LIMIT')
    return {'main':main,'servers':[]}


def probe_payload(arguments):
    from probe_policy import LEVELS
    if not isinstance(arguments,dict) or set(arguments)!={'level','boost'} or type(arguments['boost']) is not bool:
        raise ValueError('PROBE-SETTINGS-FIELDS')
    if type(arguments['level']) is not int or arguments['level'] not in LEVELS:raise ValueError('PROBE-SETTINGS-RANGE')
    interval,measure=LEVELS[arguments['level']]
    from probe_policy import FORCED_BOOST_LEVELS
    boost=arguments['boost'] or arguments['level'] in FORCED_BOOST_LEVELS
    return {'main':{'probe_level':str(arguments['level']),'probe_boost':'1' if boost else '0',
                    'interval':str(interval),'measure_interval':str(measure)},'servers':[]}


def response_payload(arguments):
    from probe_policy import RESPONSE_METRICS
    from probe_policy import PING_INTERVAL_MIN,PING_INTERVAL_MAX,PING_INTERVAL_STEP
    from server_pick import MODELS as PICK_MODELS
    if (not isinstance(arguments,dict) or 'metric' not in arguments or not set(arguments)<={'metric','compare','fast_switch','ping_interval','server_pick','server_pick_model','boot_mode','lanes','lanes_auto','lanes_character','server_country_lookup','wg_endpoint_fix','fw_zone_restore','lane_server_repair','lanes_rebind','net_freeze_reboot','switch_nowait','dead_server_after','server_auth_fails','account_sessions_other','account_sessions_limit','provider_check'}
            or not isinstance(arguments['metric'],str) or arguments['metric'] not in RESPONSE_METRICS
            or any(key in arguments and type(arguments[key]) is not bool for key in ('compare','fast_switch','server_pick','lanes','server_country_lookup','wg_endpoint_fix','fw_zone_restore','lane_server_repair','lanes_rebind','net_freeze_reboot','switch_nowait'))
            or 'lanes_auto' in arguments and not (isinstance(arguments['lanes_auto'],str) and re.fullmatch(r'(?:[0-9]{1,9}(?: [0-9]{1,9}){0,7})?',arguments['lanes_auto']))
            or 'lanes_character' in arguments and not (isinstance(arguments['lanes_character'],str) and re.fullmatch(r'(?:[0-9]{1,9}:(?:stable|normal|fast)(?: [0-9]{1,9}:(?:stable|normal|fast)){0,7})?',arguments['lanes_character']))
            or 'server_pick_model' in arguments and (not isinstance(arguments['server_pick_model'],str) or arguments['server_pick_model'] not in PICK_MODELS)
            or 'boot_mode' in arguments and arguments['boot_mode'] not in ('fast','same')):
        raise ValueError('RESPONSE-METRIC-INVALID')
    # Owner ping cadence: whole seconds 10..300 in steps of 10 (probe_policy.ping_interval reads it back).
    if 'ping_interval' in arguments and (type(arguments['ping_interval']) is not int
            or not PING_INTERVAL_MIN<=arguments['ping_interval']<=PING_INTERVAL_MAX or arguments['ping_interval']%PING_INTERVAL_STEP):
        raise ValueError('PING-INTERVAL-INVALID')
    main={'response_metric':arguments['metric']}
    if 'compare' in arguments:main['response_compare']='1' if arguments['compare'] else '0'
    # Owner switch for the fast channel change (fast_policy); default on, off means every switch uses the GL rebuild.
    if 'fast_switch' in arguments:main['fast_switch']='1' if arguments['fast_switch'] else '0'
    if 'ping_interval' in arguments:main['ping_interval']=str(arguments['ping_interval'])
    # Owner switch of the best-server pick inside a channel (server_pick.py, 2.1.0); absent or '0' = off.
    if 'server_pick' in arguments:main['server_pick']='1' if arguments['server_pick'] else '0'
    # How the pick decides (server_pick.MODELS, option server_pick_model): 'simple' (default) or 'bayes' (expert setting).
    if 'server_pick_model' in arguments:main['server_pick_model']=arguments['server_pick_model']
    # a12-8: after a power cut 'fast' (the first channel at once, default) or 'same' (pair_auto.boot_fast_carry)
    if 'boot_mode' in arguments:main['boot_mode']=arguments['boot_mode']
    # Lanes (docs/architecture/LANES-GL-2026-11-09.ru.md): the expert opt-in (default off), the extra lanes Auto may manage
    # beside the pair (step 4: up to 8 lane ids = GL tunnel_ids, space separated; '' = none) and their characters
    # ('<id>:stable|normal|fast ...'; absent = normal). Read back by inventory.lua (settings.lanes, lanes_auto, lanes_character).
    if 'lanes' in arguments:main['lanes']='1' if arguments['lanes'] else '0'
    if 'lanes_auto' in arguments:main['lanes_auto']=arguments['lanes_auto']
    if 'lanes_character' in arguments:main['lanes_character']=arguments['lanes_character']
    # a12-65 (owner 21.11.2026, lane_dispatch.decide_repair): replace a dead server inside a lane: absent or '1' = on.
    if 'lane_server_repair' in arguments:main['lane_server_repair']='1' if arguments['lane_server_repair'] else '0'
    # Registry lookup of server countries (server_place.py, option server_country_lookup): absent or '1' = on.
    if 'server_country_lookup' in arguments:main['server_country_lookup']='1' if arguments['server_country_lookup'] else '0'
    # a12-59 (wg_endpoint_fix.py): auto-correct pool end_points of GL's WireGuard peers to their server's name: absent or '1' = on.
    if 'wg_endpoint_fix' in arguments:main['wg_endpoint_fix']='1' if arguments['wg_endpoint_fix'] else '0'
    # a12-63 (fw_zone_restore.py): recreate a lost GL firewall zone of a pair tunnel: ONLY '1' = allowed, absent / '0' = report only (DEFAULT OFF).
    if 'fw_zone_restore' in arguments:main['fw_zone_restore']='1' if arguments['fw_zone_restore'] else '0'
    # a12-65 F1 (lane_identity.py): re-bind a lane GL renumbered by its rule: absent or '1' = on.
    if 'lanes_rebind' in arguments:main['lanes_rebind']='1' if arguments['lanes_rebind'] else '0'
    # a12-66 (server_health.py): failures in a row that make a server «dead» on the page and in Telegram: 1..10 (default 3).
    if 'dead_server_after' in arguments:
        if type(arguments['dead_server_after']) is not int or not 1<=arguments['dead_server_after']<=10:raise ValueError('RESPONSE-METRIC-INVALID')
        main['dead_server_after']=str(arguments['dead_server_after'])
    # a12-70 (server_pick.auth_k): AUTH_FAILED in a row before an OpenVPN server is excluded for 30 min: 1..10 (default 3).
    if 'server_auth_fails' in arguments:
        if type(arguments['server_auth_fails']) is not int or not 1<=arguments['server_auth_fails']<=10:raise ValueError('RESPONSE-METRIC-INVALID')
        main['server_auth_fails']=str(arguments['server_auth_fails'])
    # a12-70 (server_pick.with_budget): the account session budget - other devices 0..50 (default 2: owner 28.11, a12-98 AR-07), limit 1..50 (default 10).
    for key,low in (('account_sessions_other',0),('account_sessions_limit',1)):
        if key in arguments:
            if type(arguments[key]) is not int or not low<=arguments[key]<=50:raise ValueError('RESPONSE-METRIC-INVALID')
            main[key]=str(arguments[key])
    # a12-70 (ext_detect, «Проверка провайдера»): how often the active provider check runs - one of PROVIDER_CHECK, DEFAULT 'manual'.
    if 'provider_check' in arguments:
        if arguments['provider_check'] not in PROVIDER_CHECK:raise ValueError('RESPONSE-METRIC-INVALID')
        main['provider_check']=arguments['provider_check']
    if 'switch_nowait' in arguments:main['switch_nowait']='1' if arguments['switch_nowait'] else '0'  # a12-66: pair switch without waiting for GL (default on)
    # a12-65 F7 (net_freeze.py): reboot on a network freeze: ONLY '1' = on, absent / '0' = off (DEFAULT OFF, owner not asked yet).
    if 'net_freeze_reboot' in arguments:main['net_freeze_reboot']='1' if arguments['net_freeze_reboot'] else '0'
    return {'main':main,'servers':[]}


# The expert group "Detector and sensors" of the page (2.1.0-alpha9). Any subset of these options, at least one; the
# defaults are the ones of inventory.lua (nothing here changes a default: writing "1" for an option that is on unless
# "0" is the same as leaving it out). DETECTOR_STOP: the options of the Auto loop (read by the supervisor, native_policy.lua /
# probe_policy), changed only with Auto off like the rules (configuration_guard, CONFIG-STOP-AUTO-FIRST); the sensors of
# the monitor are read again at its next pass. The flap damping is written by setup_recovery (recovery_settings.FLAP_FIELDS).
# cusum_trigger, rtt_watch: the CUSUM trigger and the Kalman RTT watch (cusum.py; read by the monitor, no Auto stop), switchable
# from the page section «Экспериментальные настройки» (owner rule 07.11.2026; router/experiments/methods.json).
# dataplane_verdict, dataplane_quiet (a12-70, channel_model.plane_failed; the internal design notes): the data-plane verdict of
# Auto, default off; read by the supervisor and the monitor, so changed only with Auto off (DETECTOR_STOP).
# dataplane_check_timeout (1..3 s, 3 = old wait; monitor only, next pass) and dataplane_prepare (default on; Auto, so DETECTOR_STOP):
# A70-DETECT §10, both act only with dataplane_verdict on.
# gap_starve (10..120 s, default 30: the waiting blockers of a COMMITTED decision, F8) and dataplane_target_series (2..10, default 2: the unanswered
# echoes of the reserve in a row the traffic verdict needs, F7), both read by the supervisor: DETECTOR_STOP.
# owner 23.11.2026: server_first_wait default 25 s; server_first_fresh_s (120..900 s, default 300: a candidate with a success this young is changed to
# without a probe; DETECTOR_STOP) and the background check of the candidates server_warm (default ON, needs server_pick) every server_warm_every
# (60..1800 s, default 240; the monitor only, read again at its next pass: no Auto stop).
# owner 23.11 (2nd decision): server_first_wait is the limit of ONE attempt (25 s); server_first_total (10..600 s, 0 = none = default) a protective
# limit of the whole walk through the servers of a channel (DETECTOR_STOP).
# server_first (default ON) and server_first_wait (5..30 s, default 25) (a12-71, LOGIC-71): the order of a failure - the failed server of the
# carrying channel is changed inside the channel first, the pair switches after the limit; read by the supervisor: DETECTOR_STOP.
PROVIDER_CHECK=('manual','week','day','6h','1h','inf')  # a12-70: the setting provider_check (ext_detect), DEFAULT 'manual'
DETECTOR_BOOL=('probe_spread','parallel_recheck','auto_event_wake','wan_sensor','wg_events','stall_sensor','stall_veto','heartbeat_quorum','probe_target_log','cusum_trigger','rtt_watch','dataplane_verdict','dataplane_prepare','server_first','server_warm')
DETECTOR_ENUM={'retry_backoff':('fibonacci','fixed'),'server_key_pin':('warn','enforce','off'),'server_order':('fastest','list')}  # server_order (owner 23.11.2026): the order of the walk when a server fails, DEFAULT fastest
DETECTOR_INT={'reserve_probe_interval':(20,120,0),'wan_recover_grace':(0,120,None),'dataplane_quiet':(2,20,None),'dataplane_check_timeout':(1,3,None),'server_first_wait':(5,30,None),'server_first_fresh_s':(120,900,None),'server_first_total':(10,600,0),'server_warm_every':(60,1800,None),'gap_starve':(10,120,None),'dataplane_target_series':(2,10,None)}  # (low, high, extra allowed value)
DETECTOR_STOP=('server_order','retry_backoff','parallel_recheck','auto_event_wake','dataplane_verdict','dataplane_quiet','dataplane_prepare','server_first','server_first_wait','server_first_fresh_s','server_first_total','gap_starve','dataplane_target_series')


LANE_FIELDS={'lane_id','purpose','character','free_route','check_url','priority','confirm_stable'}
LANE_CHARACTERS=('stable','normal','fast')


def lanes_payload(arguments,character_text=''):
    """setup_lanes (a12-18, wizard «Архитектура полос»): the settings of ONE lane - section homensai_vpn.lane_<id> (type lane):
    purpose (<= 40 printable chars), free_route 0 «по правилам» / 1 «любая страна» / 2 «любой туннель» (only stored: the routing of
    levels 1 and 2 is a later version), check_url ('' or http(s)://..., <= 200, no spaces) and priority 0..9 (the dispatcher queue);
    the character goes into main.lanes_character (the one existing list). A «Stable» lane gets free_route > 0 only with
    confirm_stable true (owner 12.11.2026: «банк может заблокировать вход из другой страны»). Enabling Auto for a lane is NOT here."""
    if not isinstance(arguments,dict) or not set(arguments)<=LANE_FIELDS or 'lane_id' not in arguments:raise ValueError('LANE-SETTINGS-INVALID')
    lane=arguments['lane_id']
    if type(lane) is not int or not 1<=lane<=999999999:raise ValueError('LANE-SETTINGS-INVALID')
    purpose=arguments.get('purpose','')
    if not isinstance(purpose,str) or len(purpose)>40 or any(ord(c)<32 or ord(c)==127 for c in purpose):raise ValueError('LANE-SETTINGS-INVALID')
    free=arguments.get('free_route',0)
    if type(free) is not int or free not in (0,1,2):raise ValueError('LANE-SETTINGS-INVALID')
    url=arguments.get('check_url','')
    if not isinstance(url,str) or len(url)>200 or url and not re.fullmatch(r'https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[!-~]*)?',url):raise ValueError('LANE-CHECK-URL-INVALID')
    priority=arguments.get('priority',5)
    if type(priority) is not int or not 0<=priority<=9:raise ValueError('LANE-SETTINGS-INVALID')
    character=arguments.get('character')
    if character is not None and character not in LANE_CHARACTERS:raise ValueError('LANE-SETTINGS-INVALID')
    words=[w for w in (character_text or '').split(' ') if w]
    current=next((w.split(':',1)[1] for w in words if w.split(':',1)[0]==str(lane)),'normal')
    if (character or current)=='stable' and free>0 and arguments.get('confirm_stable') is not True:raise ValueError('LANE-FREE-ROUTE-STABLE-CONFIRM')
    main={}
    if character is not None:
        words=[w for w in words if w.split(':',1)[0]!=str(lane)]
        if character!='normal':words.append('%d:%s'%(lane,character))
        if len(words)>8:raise ValueError('LANE-SETTINGS-INVALID')
        main['lanes_character']=' '.join(words)
    return {'main':main,'servers':[],'lanes':[{'id':str(lane),'purpose':purpose,'free_route':str(free),'check_url':url,'priority':str(priority)}]}


def detector_payload(arguments):
    if not isinstance(arguments,dict) or not arguments or not set(arguments)<=set(DETECTOR_BOOL)|set(DETECTOR_ENUM)|set(DETECTOR_INT):
        raise ValueError('SETUP-FIELDS')
    main={}
    for key,value in arguments.items():
        if key in DETECTOR_BOOL:
            if type(value) is not bool:raise ValueError('SETUP-RANGE')
            main[key]='1' if value else '0'
        elif key in DETECTOR_ENUM:
            if value not in DETECTOR_ENUM[key]:raise ValueError('SETUP-RANGE')
            main[key]=value
        else:
            low,high,extra=DETECTOR_INT[key]
            if type(value) is not int or not (low<=value<=high or value==extra):raise ValueError('SETUP-RANGE')
            main[key]=str(value)
    return {'main':main,'servers':[]}


def monitor_payload(arguments, probe_max=32):
    # O7 (settings audit 16.11.2026): 17..32 is a legal stored value (inventory and the monitor read up to 32); a card that
    # sends the stored value back must not be refused or lowered. The page field offers 1..16 for new values.
    required={'interval','checkpoint','probe_limit','planning_enabled'}
    if not required<=set(arguments) or set(arguments)-required-{'live_log_limit','history_days'} or type(arguments['planning_enabled']) is not bool:raise ValueError('MONITOR-PREFERENCES-FIELDS')
    main={'interval':integer(arguments['interval'],10,300),'checkpoint':integer(arguments['checkpoint'],300,3600),
          'probe_limit':integer(arguments['probe_limit'],1,probe_max),'plan_enabled':'1' if arguments['planning_enabled'] else '0'}
    for key,high in (('live_log_limit',2000),('history_days',7)):
        if key in arguments:main[key]=integer(arguments[key],1,high)
    return {'main':main,'servers':[]}


def onboarding_payload(arguments, profiles, existing=None):
    """One explicit, complete app-owned preference transaction; no runtime actions."""
    # O8 (settings audit 16.11.2026): the wizard's probe level is part of the same transaction (optional 'probe' = setup_probe
    # fields); before, the page sent it as a second call after the wizard and a power cut in between lost it.
    if (not isinstance(arguments,dict) or not {'system','monitor','recovery','speed','telegram','appearance'}<=set(arguments)
            or set(arguments)-{'system','monitor','recovery','speed','telegram','appearance','probe'}
            or any(not isinstance(value,dict) for value in arguments.values())):
        raise ValueError('ONBOARDING-FIELDS')
    system=arguments['system']
    if (set(system)!={'defer_pair','source','target','duration','session_loss','servers'}
            or type(system['defer_pair']) is not bool or type(system['session_loss']) is not bool):
        raise ValueError('ONBOARDING-SYSTEM-FIELDS')
    # Inventory and the running monitor already support legacy values up to 32.
    main=monitor_payload(arguments['monitor'],probe_max=32)['main']
    if system['defer_pair']:
        if system['source']!='' or system['target']!='' or arguments['monitor']['planning_enabled']:
            raise ValueError('ONBOARDING-PAIR-DEFERRED')
        rows=server_rows(system['servers'],profiles)
        main.update(native_duration=integer(system['duration'],1,240),
                    native_session_loss='1' if system['session_loss'] else '0')
    else:
        paired=system_payload({key:value for key,value in system.items() if key!='defer_pair'} |
                              {'interval':arguments['monitor']['interval']},profiles,existing)
        main.update(paired['main']);rows=paired['servers']
    from recovery_settings import payload as recovery_payload
    # Onboarding owns the check interval in its monitoring section only.
    # Do not let a second copy override the value shown in its review.
    if 'interval' in arguments['recovery']:raise ValueError('ONBOARDING-FIELDS')
    for payload in (recovery_payload(arguments['recovery']),speed_payload(arguments['speed'])):
        main.update(payload['main'])
    appearance=arguments['appearance']
    if (not {'language','design','theme'} <= set(appearance) or set(appearance)-{'language','design','theme','router_model'} or appearance['language'] not in ('en','ru')
            or appearance['design'] not in ('a','b','c') or appearance['theme'] not in ('system','light','dark')):
        raise ValueError('ONBOARDING-APPEARANCE')
    main.update({'appearance_'+key:appearance[key] for key in ('language','design','theme')})
    if 'router_model' in appearance:
        from device_profile import validate
        detected = (existing or {}).get('detected_router_model', 'unknown')
        main['router_model'] = validate(appearance['router_model'], detected)
    telegram=arguments['telegram']
    if type(telegram.get('configure')) is not bool:raise ValueError('ONBOARDING-TELEGRAM-FIELDS')
    if telegram['configure']:
        if set(telegram)-{'layout','what'}!={'configure','token','chat','enabled','interval','schedule','hour','weekly','monthly','items'}:
            raise ValueError('ONBOARDING-TELEGRAM-FIELDS')
        fields={key:value for key,value in telegram.items() if key!='configure'}
        # An optional, disabled destination may be left empty. Never invent one,
        # clear a stored secret, or allow a new token with no destination.
        empty_destination=fields['enabled'] is False and telegram_destination(fields['chat'])=='' and fields['token']==''
        if empty_destination:fields['chat']='0'
        main.update(telegram_payload(fields)['main'])
        if empty_destination:main['telegram_chat']=''
    elif set(telegram)!={'configure'}:raise ValueError('ONBOARDING-TELEGRAM-FIELDS')
    if 'probe' in arguments:
        # the level's interval wins over the monitoring section's, exactly as the former second call did
        main.update(probe_payload(arguments['probe'])['main'])
    main.update(onboarding_version='1',onboarding_complete='1',
                onboarding_pair_deferred='1' if system['defer_pair'] else '0')
    payload={'main':main,'servers':rows}
    if len(json.dumps(payload,ensure_ascii=True).encode())>65536:raise ValueError('ONBOARDING-TOO-LARGE')
    return payload


def save_onboarding(arguments):
    # Profile identity and controller/recovery guards are checked in the same
    # lock as the single writer. Nothing here accepts terms or starts Auto.
    with control_lock():
        current=inventory()
        from configuration_guard import blocked
        try:reason=blocked(current.get('settings',{}))
        except (OSError,ValueError,TypeError,AttributeError):reason='CONFIG-RECOVERY-UNVERIFIED'
        if reason:return {'saved':False,'code':reason}
        payload=onboarding_payload(arguments,current['profiles'],current.get('settings'))
        if 'probe' in arguments:
            # the guards of setup_probe (save(..., 'probe')) for the wizard's level
            from speed_pause import public as pause_status
            if pause_status().get('active'):return {'saved':False,'code':'SPEED-BUSY'}
            from native_switch import journal_read, Refused
            try:phase=journal_read().get('phase')
            except Refused:return {'saved':False,'code':'CONFIG-RECOVERY-UNVERIFIED'}
            if phase in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING'):return {'saved':False,'code':'PROBE-SETTINGS-BUSY'}
        if 'router_model' in payload['main']:
            from device_profile import detect, validate
            validate(payload['main']['router_model'], detect())
        telegram=arguments['telegram']
        if telegram['configure'] and 'telegram_chat' not in payload['main'] and not destination_kept(telegram_destination(telegram['chat'])):
            return {'saved':False,'code':'TELEGRAM-DESTINATION-FORMAT'}
        if telegram['configure'] and telegram['enabled'] and not telegram['token']:
            from telegram_report import option
            try:existing=option('telegram_token')
            except (OSError,ValueError,subprocess.SubprocessError):existing=''
            if not isinstance(existing,str) or not re.fullmatch(r'[0-9]{6,15}:[A-Za-z0-9_-]{30,100}',existing):
                return {'saved':False,'code':'TELEGRAM-TOKEN-REQUIRED'}
        from rpc_throttle import allow
        if not allow('setup:onboarding',2):return {'saved':False,'code':'RPC-RATE-LIMIT'}
        try:
            result=subprocess.run(['/usr/bin/lua','/usr/lib/homensai-vpn/setup_save.lua'],
                input=json.dumps(payload,ensure_ascii=True).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10)
        except (OSError,subprocess.SubprocessError):
            return {'saved':False,'code':'SETUP-SAVE-UNCONFIRMED'}
        if result.returncode or result.stdout.strip()!=b'OK':
            return {'saved':False,'code':failure_code(result,'SETUP-SAVE-UNCONFIRMED')}
    harden_config()
    return {'saved':True,'onboarding_complete':True,'onboarding_version':1,
            'mode':'monitor','requires_lan_certification':True}


def skip_onboarding(arguments):
    """The wizard's exit (owner 04.11.2026): only marks the first run as done, with the settings as they are, so it needs
    no Auto stop and works with Auto running or stopped. It writes nothing else: no terms, no Auto, no pair."""
    if arguments:raise ValueError('RPC-UNEXPECTED-ARGS')
    with control_lock():
        from rpc_throttle import allow
        if not allow('setup:onboarding',2):return {'saved':False,'code':'RPC-RATE-LIMIT'}
        payload={'main':{'onboarding_version':'1','onboarding_complete':'1'},'servers':[]}
        try:
            result=subprocess.run(['/usr/bin/lua','/usr/lib/homensai-vpn/setup_save.lua'],
                input=json.dumps(payload,ensure_ascii=True).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10)
        except (OSError,subprocess.SubprocessError):
            return {'saved':False,'code':'SETUP-SAVE-UNCONFIRMED'}
        if result.returncode or result.stdout.strip()!=b'OK':
            return {'saved':False,'code':failure_code(result,'SETUP-SAVE-UNCONFIRMED')}
    return {'saved':True,'onboarding_complete':True,'onboarding_version':1}


def save(arguments, kind):
    if kind=='onboarding':return save_onboarding(arguments)
    if kind=='onboarding_skip':return skip_onboarding(arguments)
    if kind=='system':payload=None  # derive profile/channel anchors from a fresh snapshot inside the lock
    elif kind=='telegram':payload=telegram_payload(arguments)
    elif kind=='speed':payload=speed_payload(arguments)
    elif kind=='monitor':payload=monitor_payload(arguments)
    elif kind=='probe':payload=probe_payload(arguments)
    elif kind=='response':payload=response_payload(arguments)
    elif kind=='detector':payload=detector_payload(arguments)
    elif kind=='lanes':payload=None  # needs the stored lanes_character: built inside the lock
    elif kind=='terms':
        from agent import TERMS_VERSION
        import time
        # Only the exact current terms version can be accepted; the time is the router's, never the caller's.
        if set(arguments)!={'version'} or arguments['version']!=TERMS_VERSION:raise ValueError('TERMS-VERSION')
        payload={'main':{'terms_version':TERMS_VERSION,'terms_time':str(int(time.time()))},'servers':[]}
    elif kind=='forget':
        if arguments:raise ValueError('SETUP-FIELDS')
        # Deleting the stored token also turns reports off, so nothing keeps failing without it.
        payload={'main':{'telegram_enabled':'0'},'servers':[],'delete':['telegram_token']}
    elif kind=='recovery':
        from recovery_settings import payload as recovery_payload
        payload=recovery_payload(arguments)
    elif kind=='appearance':
        # O2 (settings audit 16.11.2026): the page language switch also sets the language of the Telegram reports
        # (option appearance_language, read by telegram_report.py / lua/telegram.lua). No Auto stop: nothing of Auto changes.
        if not isinstance(arguments,dict) or set(arguments)!={'language'} or arguments['language'] not in ('en','ru'):
            raise ValueError('SETUP-FIELDS')
        payload={'main':{'appearance_language':arguments['language']},'servers':[]}
    elif kind=='stats':
        from stats_mode import payload as stats_payload
        payload=stats_payload(arguments)
    else:raise ValueError('SETUP-KIND')
    with control_lock():
        if kind=='lanes':payload=lanes_payload(arguments,inventory().get('settings',{}).get('lanes_character') or '')
        if kind=='system':
            current=inventory()
            payload=system_payload(arguments,current['profiles'],current.get('settings'))
        if kind=='probe':
            # Cadence is not part of the Auto session fingerprint: every decision recomputes
            # its windows from the current interval. Only an active switch or speed test waits.
            from speed_pause import public as pause_status
            if pause_status().get('active'):return {'saved':False,'code':'SPEED-BUSY'}
            from native_switch import journal_read, Refused
            try:phase=journal_read().get('phase')
            except Refused:return {'saved':False,'code':'CONFIG-RECOVERY-UNVERIFIED'}
            if phase in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING'):return {'saved':False,'code':'PROBE-SETTINGS-BUSY'}
        if kind in ('recovery','monitor') or (kind=='detector' and set(arguments)&set(DETECTOR_STOP)):
            from configuration_guard import blocked
            reason=blocked(inventory().get('settings',{}))
            if reason:return {'saved':False,'code':reason}
        if kind=='telegram' and 'telegram_chat' not in payload['main'] and not destination_kept(telegram_destination(arguments['chat'])):
            return {'saved':False,'code':'TELEGRAM-DESTINATION-FORMAT'}
        if kind=='telegram' and not arguments['token']:
            from telegram_report import option
            if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',option('telegram_token')):
                return {'saved':False,'code':'TELEGRAM-TOKEN-REQUIRED'}
        if kind=='system':
            from agent import RUNTIME, read_json
            if read_json(RUNTIME/'native-status.json',{}).get('state') in ('OBSERVING','ARMED','APPLYING','WAIT-CLIENT','COMMITTED'):
                return {'saved':False,'code':'SETUP-STOP-FIRST'}
            from native_switch import journal_read, Refused
            try:phase=journal_read().get('phase')
            except Refused:return {'saved':False,'code':'CONFIG-RECOVERY-UNVERIFIED'}
            if phase in ('ARMED','APPLYING','WAIT-CLIENT','COMMITTED','HELD-ON-RESERVE','RESTORING'):
                return {'saved':False,'code':'SETUP-STOP-FIRST'}
            # Review F-13 (06.11.2026): the pair and plan settings also pass the common recovery guard, inside the
            # same control lock: a queued native_start (intent on), a RELEASE-PENDING journal, a closed guard or a
            # pair session that is not terminal refuse the write like every other guarded setting.
            from configuration_guard import blocked
            reason=blocked(current.get('settings',{}))
            if reason:return {'saved':False,'code':reason}
        from rpc_throttle import allow
        if not allow('setup:'+kind,2):return {'saved':False,'code':'RPC-RATE-LIMIT'}
        # A hung or killed writer may or may not have committed: say so instead of failing without an answer.
        try:
            result=subprocess.run(['/usr/bin/lua','/usr/lib/homensai-vpn/setup_save.lua'],
                input=json.dumps(payload,ensure_ascii=True).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10)
        except (OSError,subprocess.SubprocessError):
            return {'saved':False,'code':'SETUP-SAVE-UNCONFIRMED'}
        if result.returncode or result.stdout.strip()!=b'OK':
            return {'saved':False,'code':failure_code(result,'SETUP-SAVE-FAILED')}
    harden_config()
    if kind=='speed' and not arguments['enabled']:
        from speed_test import cancel
        try:cancel()
        except (OSError,ValueError):return {'saved':True,'code':'SPEED-CANCEL-UNVERIFIED','cancel_requested':False}
    return {'saved':True,'mode':'monitor','requires_lan_certification':True}


# O8 (settings audit 16.11.2026, owner decision): a settings card is saved by ONE call - all or nothing. setup_batch
# {parts:[{method,args},...]} builds every part with the validation of its own method (same codes), merges them into one
# payload (a key two parts set to different values: SETUP-FIELDS), passes the guards of every part under one control
# lock and writes ONE setup_save.lua transaction (one uci commit + the S-01 flush). The single methods stay as they are.
# Lua twin: lua/setup.lua save_batch (parts of setup_probe/setup_response/setup_stats only; anything else -> agent.py).
BATCH_METHODS={'setup_probe':'probe','setup_response':'response','setup_stats':'stats','setup_monitor':'monitor',
               'setup_recovery':'recovery','setup_detector':'detector','setup_system':'system','setup_lanes':'lanes'}
BATCH_MAX=12


def batch_parts(arguments):
    """[(kind, args)] in the page's order; every method once, setup_lanes (one lane each) up to BATCH_MAX times."""
    if (not isinstance(arguments,dict) or set(arguments)!={'parts'} or not isinstance(arguments['parts'],list)
            or not 1<=len(arguments['parts'])<=BATCH_MAX):
        raise ValueError('SETUP-FIELDS')
    parts=[];seen=set()
    for part in arguments['parts']:
        if (not isinstance(part,dict) or set(part)!={'method','args'} or not isinstance(part['method'],str)
                or part['method'] not in BATCH_METHODS or not isinstance(part['args'],dict)):
            raise ValueError('SETUP-FIELDS')
        kind=BATCH_METHODS[part['method']]
        if kind!='lanes' and kind in seen:raise ValueError('SETUP-FIELDS')
        seen.add(kind);parts.append((kind,part['args']))
    return parts


def batch_merge(main, add):
    for key,value in add.items():
        if key in main and main[key]!=value:raise ValueError('SETUP-FIELDS')
        main[key]=value


def save_batch(arguments):
    parts=batch_parts(arguments)
    kinds={kind for kind,_ in parts}
    early={}
    for index,(kind,args) in enumerate(parts):
        # the parts that need no router snapshot are checked before the lock, like save()
        if kind=='probe':early[index]=probe_payload(args)
        elif kind=='response':early[index]=response_payload(args)
        elif kind=='monitor':early[index]=monitor_payload(args)
        elif kind=='detector':early[index]=detector_payload(args)
        elif kind=='recovery':
            from recovery_settings import payload as recovery_payload
            early[index]=recovery_payload(args)
        elif kind=='stats':
            from stats_mode import payload as stats_payload
            early[index]=stats_payload(args)
    with control_lock():
        current=inventory() if kinds&{'system','lanes','recovery','monitor','detector'} else {}
        settings=current.get('settings',{}) if isinstance(current,dict) else {}
        main={};servers=[];lanes=[]
        for index,(kind,args) in enumerate(parts):
            if kind=='lanes':continue
            payload=early[index] if index in early else system_payload(args,current['profiles'],settings)
            batch_merge(main,payload['main'])
            if payload.get('servers'):servers=payload['servers']
        for kind,args in parts:
            if kind!='lanes':continue
            # one lane after another: each sees the character list the previous ones produced
            payload=lanes_payload(args,main.get('lanes_character',settings.get('lanes_character') or ''))
            main.update(payload['main']);lanes+=payload['lanes']
        if 'probe' in kinds:
            from speed_pause import public as pause_status
            if pause_status().get('active'):return {'saved':False,'code':'SPEED-BUSY'}
        if kinds&{'probe','system'}:
            from native_switch import journal_read, Refused
            try:phase=journal_read().get('phase')
            except Refused:return {'saved':False,'code':'CONFIG-RECOVERY-UNVERIFIED'}
            if 'probe' in kinds and phase in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING'):return {'saved':False,'code':'PROBE-SETTINGS-BUSY'}
            if 'system' in kinds and phase in ('ARMED','APPLYING','WAIT-CLIENT','COMMITTED','HELD-ON-RESERVE','RESTORING'):
                return {'saved':False,'code':'SETUP-STOP-FIRST'}
        if 'system' in kinds:
            from agent import RUNTIME, read_json
            if read_json(RUNTIME/'native-status.json',{}).get('state') in ('OBSERVING','ARMED','APPLYING','WAIT-CLIENT','COMMITTED'):
                return {'saved':False,'code':'SETUP-STOP-FIRST'}
        if kinds&{'recovery','monitor','system'} or any(kind=='detector' and set(args)&set(DETECTOR_STOP) for kind,args in parts):
            from configuration_guard import blocked
            reason=blocked(settings)
            if reason:return {'saved':False,'code':reason}
        from rpc_throttle import allow
        if not allow('setup:batch',2):return {'saved':False,'code':'RPC-RATE-LIMIT'}
        payload={'main':main,'servers':servers}
        if lanes:payload['lanes']=lanes
        try:
            result=subprocess.run(['/usr/bin/lua','/usr/lib/homensai-vpn/setup_save.lua'],
                input=json.dumps(payload,ensure_ascii=True).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10)
        except (OSError,subprocess.SubprocessError):
            return {'saved':False,'code':'SETUP-SAVE-UNCONFIRMED'}
        if result.returncode or result.stdout.strip()!=b'OK':
            return {'saved':False,'code':failure_code(result,'SETUP-SAVE-FAILED')}
    harden_config()
    return {'saved':True,'mode':'monitor','requires_lan_certification':True}


def self_test():
    """Exercise the installed raw UCI writer against a synthetic temp config only."""
    import os
    from pathlib import Path
    import tempfile
    from rpc_throttle import allow
    if not allow('setup_check',2):return {'passed':False,'scope':'isolated-synthetic-UCI-config','code':'RPC-RATE-LIMIT'}
    with tempfile.TemporaryDirectory(prefix='homensai-setup-test-',dir='/tmp') as directory:
        root=Path(directory);(root/'config').mkdir();(root/'delta').mkdir()
        path=root/'config/homensai_vpn';path.write_text("config main 'main'\n option enabled '1'\n")
        payload={'main':{'interval':'30','setup_complete':'1'},'servers':[
            {'section':'srv_example','profile':'openvpn:1_1','name':'Example','channel':'Main','priority':'1','enabled':'1'}]}
        environment=dict(os.environ,HOMENSAI_SETUP_TEST_ROOT=directory)
        result=subprocess.run(['/usr/bin/lua','/usr/lib/homensai-vpn/setup_save.lua'],input=json.dumps(payload).encode(),
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10,env=environment)
        text=path.read_text()
        passed=result.returncode==0 and result.stdout.strip()==b'OK' and 'srv_example' in text and 'openvpn:1_1' in text
        return {'passed':passed,'scope':'isolated-synthetic-UCI-config','code':'SETUP-CHECK-OK' if passed else 'SETUP-CHECK-FAILED'}
