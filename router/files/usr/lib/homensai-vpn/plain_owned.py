# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
'''Plain Linux/OpenWrt mode, R31 (owner 09.11.2026): the program owns the lanes - their routing, kill switch, DNS and the
server ladder. This module: the gate, the owned probe binding, the server list from the plain channels, the ladder decision
(Auto of a lane) and the argv of one ladder move. Pure; Lua twin lua/plain_owned.lua (shared cases plain_owned_cases.json).

Two platform modes: GL mode (auto-built ladders from GL tunnels, lanes.py) is unchanged and never reaches this module;
plain mode is OFF by default (setting plain_owned) and refused on GL.iNet firmware.
DEVELOPED, VERIFIED ONLY IN EMULATION; NOT TESTED ON A REAL ROUTER; TESTED ON A CUSTOMER'S REQUEST.

Ladder rules (pick): the lane order is protocol 1 servers then protocol 2 servers (the owner's order, latency never
reorders). The owner's Stop wins: a stopped Auto holds (nothing is switched; the kill switch stays, no WAN). A current
server down for DOWN_PASSES[character] passes moves to the first server that answered in the last pass; with none the lane
waits on its blackhole (the tunnel route goes with the tunnel, the KS drops the rest: never the WAN). A 'normal'/'fast' lane
returns to a higher server that answered UP_PASSES passes in a row; a 'stable' lane never returns by itself.
'''
import plain_lanes as PL

LABEL_EN="Developed, verified only in emulation; not tested on a real router; tested on a customer's request."
LABEL_RU='Разработано, проверено только в эмуляции, на реальном роутере не проверено; проверяется по запросу клиента.'
OFF='PLAIN-OWNED-OFF'
GL_FIRMWARE='PLAIN-OWNED-GL-FIRMWARE'
PLATFORM='PLAIN-OWNED-PLATFORM-UNKNOWN'
IN_LANE='PLAIN-SERVER-IN-LANE'
DOWN_PASSES={'stable':3,'normal':2,'fast':1}
UP_PASSES={'normal':3,'fast':1}
STATES=('up','down','unknown')


def gate(platform,settings):
    '''None when the owned mode may run: plain OpenWrt AND the owner turned it on (setting plain_owned, off by default).'''
    if platform=='gl':return GL_FIRMWARE
    if platform!='plain-openwrt':return PLATFORM
    if type(settings) is not dict or settings.get('plain_owned') is not True:return OFF
    return None


def owned_binding(device,answers,ifindex,k):
    '''The probe binding of an owned channel k: every `ip -j route get <target> mark <chan mark>` answer leaves through
    the channel device (answers = the device names). mark > 0, so Auto may accept it; None when it does not hold.'''
    mark=PL.chan_mark(k)
    if mark is None or not PL.is_ifname(device) or type(ifindex) is not int or ifindex<1:return None
    if type(answers) is not list or not answers:return None
    for a in answers:
        if a!=device:return None
    return {'kind':'plain-owned','device':device,'mark':mark,'table':PL.chan_table(k),'ifindex':ifindex}


def binding_accepted(binding):
    '''mark > 0, or a verified plain-owned binding (channel mark, its table, an interface index); a plain mark-0 binding
    without an owned table stays refused (monitoring only, as before).'''
    if type(binding) is not dict:return False
    mark=binding.get('mark')
    if binding.get('kind')!='plain-owned':return type(mark) is int and mark>0
    if not PL.chan_mark_ok(mark):return False
    k=PL.chan_field(mark)
    index=binding.get('ifindex')
    return binding.get('table')==PL.chan_table(k) and type(index) is int and index>0


def server_in_lane(lanes,server_id):
    '''Removing a channel that a lane still lists is refused: {code PLAIN-SERVER-IN-LANE, lane} or None.'''
    for lane in (lanes if type(lanes) is list else []):
        chain=lane.get('chain') if type(lane) is dict else None
        for key in ('p1','p2'):
            part=chain.get(key) if type(chain) is dict else None
            if type(part) is dict and type(part.get('servers')) is list and server_id in part['servers']:
                return {'code':IN_LANE,'lane':lane.get('lane_id')}
    return None


def servers_from_rows(rows,network):
    '''The servers a lane may use: the enabled plain channels (plain_openwrt.channels rows) with a netifd interface.
    WireGuard: device = interface; OpenVPN: the device of its netifd interface (network sections, 'device' option).
    {row id: {protocol, iface, device, name}} - never a key, endpoint or address.'''
    dev={}
    for s in (network if type(network) is list else []):
        if type(s) is dict and s.get('.type')=='interface' and type(s.get('.name')) is str and type(s.get('device')) is str:
            dev[s['.name']]=s['device']
    out={}
    for r in (rows if type(rows) is list else []):
        if type(r) is not dict or type(r.get('id')) is not str or r.get('administrative_state')=='disabled':continue
        iface=r.get('interface')
        if not PL.is_ifname(iface):continue
        if r.get('protocol')=='wireguard':d=iface
        elif r.get('protocol')=='openvpn':d=dev.get(iface)
        else:continue
        if not PL.is_ifname(d):continue
        name=r.get('name') if type(r.get('name')) is str else iface
        out[r['id']]={'protocol':r['protocol'],'iface':iface,'device':d,'name':name[:64]}
        if r['protocol']=='openvpn' and PL.is_ifname(r.get('section')):out[r['id']]['instance']=r['section']
    return out


DOWN=('VPN-001','VPN-003','DNS-001','VPN-MTU','PROFILE-INACTIVE')


def health(rows):
    '''{row id: up | down | unknown} from the monitor's check rows of this pass: no code = up; a down code (the same as
    accounting.track_activity, plus an inactive channel) = down; anything else (not checked, a check limit) = unknown.'''
    out={}
    for r in (rows if type(rows) is list else []):
        if type(r) is not dict or type(r.get('id')) is not str:continue
        c=r.get('code')
        out[r['id']]='up' if c is None or c=='' or c is False else 'down' if c in DOWN else 'unknown'
    return out


def ladder(p):
    '''Server ids of a built lane in ladder order (protocol 1 first), without repeats.'''
    out=[]
    for row in p['chain']:
        for sid in row['servers']:
            if sid not in out:out.append(sid)
    return out


def observe(memory,health,ids):
    '''Streaks per server after one pass: {sid: {up, down}}; 'unknown' keeps the streaks (no evidence either way).'''
    memory=memory if type(memory) is dict else {}
    out={}
    for sid in ids:
        old=memory.get(sid) if type(memory.get(sid)) is dict else {}
        up=old.get('up') if type(old.get('up')) is int else 0
        down=old.get('down') if type(old.get('down')) is int else 0
        st=health.get(sid) if type(health) is dict else None
        if st=='up':up,down=up+1,0
        elif st=='down':up,down=0,down+1
        out[sid]={'up':up,'down':down}
    return out


def pick(p,health,memory,current,stopped):
    '''-> (decision, memory). decision: {action: hold|stay|switch|wait, reason, to, from}.'''
    ids=ladder(p)
    mem=observe(memory,health,ids)
    cur=current if current in ids else None
    def dec(action,reason,to=None):return {'action':action,'reason':reason,'to':to,'from':cur}
    if stopped is True:return dec('hold','stopped'),mem
    alive=[sid for sid in ids if mem[sid]['up']>=1]
    if cur is None:
        if alive:return dec('switch','start',alive[0]),mem
        return dec('wait','no-server'),mem
    if mem[cur]['down']>=DOWN_PASSES[p['character']]:
        for sid in alive:
            if sid!=cur:return dec('switch','failover',sid),mem
        return dec('wait','all-down'),mem
    need=UP_PASSES.get(p['character'])
    if need is not None and mem[cur]['down']==0:
        for sid in ids:
            if sid==cur:break
            if mem[sid]['up']>=need:return dec('switch','return',sid),mem
    return dec('stay','ok'),mem


def move_steps(p,server,v6):
    '''argv of one ladder move of lane p to `server`: bring the channel up, then (after the executor's probe through the
    channel mark proved it) the runtime route of the lane table and its persistent uci route. The blackhole of the lane
    table stays underneath, so between the steps the lane has the old tunnel or the blackhole, never the WAN.'''
    dev=PL.server_dev(server);iface=PL.server_iface(server)
    if dev is None or iface is None:return None
    if server.get('protocol')=='wireguard':up=[['ubus','call','network.interface.'+iface,'up']]
    elif server.get('protocol')=='openvpn' and PL.is_ifname(server.get('instance')):up=[['/etc/init.d/openvpn','start',server['instance']]]
    elif server.get('protocol')=='openvpn':up=[['ubus','call','network.interface.'+iface,'up']]
    else:return None
    t=str(p['table']);route=[['ip','-4','route','replace','default','dev',dev,'table',t,'metric',str(PL.RT_METRIC)]]
    if v6 is True:route.append(['ip','-6','route','replace','default','dev',dev,'table',t,'metric',str(PL.RT_METRIC)])
    else:route.append(['ip','-6','route','del','default','table',t,'metric',str(PL.RT_METRIC)])
    return {'up':up,'route':route,'persist':PL.default_steps(p,iface,v6 is True)}
