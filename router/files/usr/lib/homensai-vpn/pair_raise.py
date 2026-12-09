# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-63 (stand finding F3, 19.11.2026): after a reboot with Auto STOPPED the pair tunnels carry network.<if>.auto='0' (the product's
autostart preparation) and stay down; the owner's Start then ended in RESERVE-NOT-CONNECTED and the user could not start Auto.

The OWNER'S Start (request_source 'manual', pair mode) now brings the two pair tunnels up itself before the request is queued: for each
interface of the selected pair that exists in uci with disabled '0' (the operator did not disable it) and that netifd reports STOPPED
(up false, not pending): `ifup <interface>` (netifd does the work, stop-fenced by the control revision, never `ifup -w`), then a short bounded
wait (WAIT_SECONDS, inside the rpcd 30 s budget) until netifd says up; what is still connecting is awaited by the session start itself. The result is logged: START-PAIR-TUNNELS-RAISED. Never for a non-owner Start (boot resume,
programmatic, test), never for an interface outside the pair, never for a disabled one, never raises. Lua twin: the owner's Start in
control_request.lua hands over to agent.py (fallback) while a pair tunnel is down (deps.pair_tunnels_down); this module does the work.
"""
import json
import re
import subprocess
import time

WAIT_SECONDS=12  # review D1: the whole Start stays inside the rpcd call timeout (30 s, auto_control a12-44); the session start waits for the rest
POLL_SECONDS=2
CODE='START-PAIR-TUNNELS-RAISED'
_NAME=re.compile(r'(?:wgclient|ovpnclient)[1-9][0-9]{0,3}\Z')


def pair_tunnels(settings):
    """The two interfaces of the selected pair (sorted), or []."""
    try:
        from pair_interfaces import roles
        names=sorted(set(roles(settings).values()))
        return [n for n in names if _NAME.match(n)]
    except Exception:return []  # noqa: BLE001


def _run(argv,seconds=8):
    result=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=seconds,check=True)
    return result.stdout[:262144].decode('utf8','replace')


class Net:
    """netifd / uci; tests inject a fake with the same methods."""
    def disabled(self,name):
        """'0' / '1' / None (the option is absent) / False (no such interface or unreadable)."""
        try:
            _run(['uci','-q','get','network.'+name],5)
        except Exception:return False  # noqa: BLE001
        try:return _run(['uci','-q','get','network.%s.disabled'%name],5).strip()
        except subprocess.CalledProcessError:return None  # option absent
        except Exception:return False  # noqa: BLE001
    def state(self,name):
        """'up' / 'down' (stopped, not pending) / 'pending' / None (unknown)."""
        try:
            data=json.loads(_run(['ubus','-t','3','call','network.interface.'+name,'status'],5))
        except Exception:return None  # noqa: BLE001
        if not isinstance(data,dict):return None
        if data.get('up') is True:return 'up'
        if data.get('pending'):return 'pending'
        return 'down' if data.get('up') is False else None
    def ifup(self,name,revision):
        import native_switch as n
        n.forward_dispatch(['ifup',name],revision,timeout=5)


def _log(text):
    try:
        import pair_auto as p
        p.carry_log(text)
    except Exception:pass  # noqa: BLE001


def raise_pair_tunnels(settings,source,revision,net=None,clock=time.monotonic,sleep=time.sleep):
    """Returns {'raised':[...], 'up':[...]}; empty for a non-owner Start. Never raises."""
    result={'raised':[],'up':[]}
    try:
        if source!='manual':return result
        net=net or Net()
        names=pair_tunnels(settings)
        for name in names:
            if net.disabled(name) not in (None,'0'):continue
            if net.state(name)!='down':continue
            try:net.ifup(name,revision)
            except Exception as error:  # noqa: BLE001
                _log('%s: ifup %s failed %s'%(CODE,name,getattr(error,'code',error)));continue
            result['raised'].append(name)
        if not result['raised']:return result
        end=clock()+WAIT_SECONDS
        while True:
            result['up']=[n for n in result['raised'] if net.state(n)=='up']
            if len(result['up'])==len(result['raised']) or clock()>=end:break
            sleep(POLL_SECONDS)
        _log('%s: the owner Start brought up %s through netifd; up now: %s%s'%(
            CODE,','.join(result['raised']),','.join(result['up']) or 'none yet',
            '' if len(result['up'])==len(result['raised']) else ' (the session start waits for the rest)'))
    except Exception:pass  # noqa: BLE001
    return result
