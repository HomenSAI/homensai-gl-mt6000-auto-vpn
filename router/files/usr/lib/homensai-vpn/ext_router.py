# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины», group E: the router itself (a12-70, owner 22.11.2026; contract the internal design notes).
Lua twin: lua/ext_router.lua (shared cases router/tests/ext2_cases.json). Only REPORTS, never switches.

  E1 ROUTER-UNEXPLAINED-REBOOTS  boots of kind crash / unknown / hang / watchdog (ext_inputs.boot {id, t, kind}, boot_cause) and
                                 NET-FREEZE-CANARY-REBOOTED (VPN-SYS-075, the hang canary) in status.events: >= 2 in 7 days;
                                 power cuts, owner reboots and upgrades are never counted;
  E2 ROUTER-MEMORY-FOREIGN       little free memory (ext_inputs.mem_avail_kb < LOW_PCT % of mem_total_kb or < LOW_KB) for
                                 MEM_SAMPLES passes in a row while OUR processes stay normal (ext_inputs.ours_rss_kb <=
                                 OURS_NORMAL_KB). Our own growth (the monitor leak of 22.11) is OUR bug and is never reported
                                 here; without ours_rss_kb nothing is reported (ours cannot be excluded);
  E3 ROUTER-FLASH-FULL           little free flash on the overlay (ext_inputs.overlay_free_kb / overlay_total_kb, else
                                 status.stats_mode.capacity.flash_free) unless OUR files (ext_inputs.ours_flash_kb) take at least
                                 half of the used space;
  E4 ROUTER-OVERHEAT             the hottest thermal zone (ext_inputs.thermal_mc, millidegrees) >= HOT_MC in >= HOT_SAMPLES
                                 passes of HOT_WINDOW s; no sensor = nothing.
State: fixed-size rings only."""
import ext2_lib as L

GROUP='E';NAME='router'
BOOT_WINDOW=7*86400;BOOT_MAX=16;UNEXPLAINED=('crash','unknown','hang','watchdog');CANARY_CODE='NET-FREEZE-CANARY-REBOOTED'
LOW_PCT=10;LOW_KB=20480;CRIT_PCT=5;OURS_NORMAL_KB=40960;MEM_SAMPLES=3;MEM_SPAN=1800;MEM_MAX=6
FLASH_CRIT_KB=1024;FLASH_LOW_KB=4096;FLASH_CRIT_PCT=5;FLASH_LOW_PCT=10;FLASH_FRESH=3600
HOT_MC=95000;HOT_CRIT_MC=105000;HOT_SAMPLES=3;HOT_WINDOW=600;HOT_MAX=12
REBOOTS='ROUTER-UNEXPLAINED-REBOOTS';MEMORY='ROUTER-MEMORY-FOREIGN';FLASH='ROUTER-FLASH-FULL';HEAT='ROUTER-OVERHEAT'
PATTERNS=(REBOOTS,MEMORY,FLASH,HEAT)
CODES=L.make_codes({
    REBOOTS:('080','Вероятно, роутер зависает или перезагружается сам','The router likely hangs or reboots by itself'),
    MEMORY:('081','Вероятно, память роутера занята другими программами','The router memory is likely taken by other programs'),
    FLASH:('082','Флеш-память роутера почти заполнена','The router flash is nearly full'),
    HEAT:('083','Вероятно, роутер перегревается','The router likely overheats'),
})
TEXTS={
    REBOOTS:('Роутер перезагрузился без понятной причины {reboots} раз за {days} дней (из них зависаний сети: {hangs}). Отключения питания и ваши перезагрузки не считаются. Вероятно, это зависание ядра или драйвера прошивки (известное зависание ускорителя сети MediaTek).',
             'The router rebooted without a clear reason {reboots} times in {days} days (network hangs among them: {hangs}). Power cuts and your reboots are not counted. A kernel or firmware driver hang is likely (the known MediaTek network accelerator hang).',
             'Auto после загрузки сам возвращает VPN. Обновите прошивку GL; если повторяется, отключите аппаратное ускорение сети в интерфейсе GL и напишите в поддержку GL.',
             'Auto brings the VPN back by itself after a boot. Update the GL firmware; if it repeats, turn off hardware network acceleration in the GL interface and contact GL support.'),
    MEMORY:('Свободной памяти осталось {avail_mb} МБ из {total_mb} МБ. Программы продукта занимают {ours_mb} МБ (норма), остальное ({foreign_mb} МБ), вероятно, заняли другие программы; больше всех: {top} ({top_mb} МБ).',
            'Only {avail_mb} MB of {total_mb} MB memory is free. The product programs use {ours_mb} MB (normal), the rest ({foreign_mb} MB) is likely taken by other programs; the largest: {top} ({top_mb} MB).',
            'Auto продолжает работу. Отключите лишние службы и пакеты (например, AdGuard, облако GL, торренты) или перезагрузите роутер.',
            'Auto keeps running. Turn off extra services and packages (for example AdGuard, GL cloud, torrents) or reboot the router.'),
    FLASH:('На флеш-памяти роутера свободно {free_kb} КБ ({pct} %). Файлы продукта, вероятно, не главная причина. Когда флеш заполнен, настройки и журналы перестают сохраняться.',
           'Only {free_kb} KB ({pct} %) of the router flash is free. The product files are likely not the main cause. With a full flash, settings and logs stop being saved.',
           'Удалите ненужные пакеты в интерфейсе GL (Приложения -> Плагины) или сбросьте старые журналы. Продукт хранит свою статистику в пределах вашей настройки размера.',
           'Remove unneeded packages in the GL interface (Applications -> Plug-ins) or clear old logs. The product keeps its statistics within your size setting.'),
    HEAT:('Температура роутера достигала {max_c} °C ({hot_samples} раз за 10 мин). Вероятно, роутеру жарко: процессор может замедляться, связь становится хуже.',
          'The router temperature reached {max_c} °C ({hot_samples} times in 10 min). The router is likely too hot: the processor may slow down and the connection gets worse.',
          'Поставьте роутер в проветриваемое место, не накрывайте его, уберите от источников тепла.',
          'Put the router in a ventilated place, do not cover it, keep it away from heat sources.'),
}


def new_state():
    return {'seen':0,'boot_id':None,'boots':[],'mem':[],'flash':None,'heat':[]}


def _pass(s,t,status):
    status=L.obj(status);inp=L.obj(status.get('ext_inputs'))
    b=L.obj(inp.get('boot'));bid=b.get('id');bt=L.num(b.get('t'))
    if isinstance(bid,str) and bid and bt is not None and bid!=s['boot_id']:
        s['boot_id']=bid
        if b.get('kind') in UNEXPLAINED:L.push(s['boots'],[bt,1 if b.get('kind')=='hang' else 0],BOOT_MAX)
    for ct,code in L.new_codes(s,status):
        if code==CANARY_CODE:
            last=s['boots'][-1] if s['boots'] else None
            if last is not None and abs(ct-last[0])<=600:last[1]=1
            else:L.push(s['boots'],[ct,1],BOOT_MAX)
    total=L.num(inp.get('mem_total_kb'));avail=L.num(inp.get('mem_avail_kb'))
    if total is not None and avail is not None and total>0:
        top=inp.get('foreign_top') if isinstance(inp.get('foreign_top'),str) else None
        L.push(s['mem'],[t,total,avail,L.num(inp.get('ours_rss_kb')),top,L.num(inp.get('foreign_top_kb'))],MEM_MAX)
    free=L.num(inp.get('overlay_free_kb'));ftotal=L.num(inp.get('overlay_total_kb'))
    if free is None:
        fb=L.num(L.obj(L.obj(status.get('stats_mode')).get('capacity')).get('flash_free'))
        if fb is not None:free=fb//1024;ftotal=None
    if free is not None:s['flash']=[t,free,ftotal,L.num(inp.get('ours_flash_kb'))]
    mc=L.num(inp.get('thermal_mc'))
    if mc is not None and 0<mc<200000:L.push(s['heat'],[t,mc],HOT_MAX)


def observe(state,event):
    e=L.obj(event);t=L.num(e.get('t'))
    if e.get('kind')=='pass' and t is not None:_pass(state,t,e.get('status'))


def _low(row):
    return row[2]*100<LOW_PCT*row[1] or row[2]<LOW_KB


def detect(state,now):
    s=state;out=[]
    def add(alias,conf,since,ev,subject=None):
        out.append(L.finding(GROUP,CODES,alias,conf,since,subject,ev,(),TEXTS))
    # E1
    bs=[x for x in s['boots'] if 0<=now-x[0]<BOOT_WINDOW];hangs=sum(x[1] for x in bs)
    if len(bs)>=2 or hangs>=1:
        conf=2 if len(bs)>=3 or (len(bs)>=2 and hangs>=1) else (1 if len(bs)>=2 else 0)
        add(REBOOTS,conf,bs[0][0],{'reboots':len(bs),'hangs':hangs,'days':BOOT_WINDOW//86400})
    # E2: the last MEM_SAMPLES samples, all fresh, all low, ours known and normal in every one
    m=s['mem'][-MEM_SAMPLES:]
    if len(m)==MEM_SAMPLES and 0<=now-m[0][0]<=MEM_SPAN and all(_low(r) for r in m) \
            and all(r[3] is not None and r[3]<=OURS_NORMAL_KB for r in m):
        r=m[-1];foreign=max(0,r[1]-r[2]-r[3])
        add(MEMORY,2 if r[2]*100<CRIT_PCT*r[1] else 1,m[0][0],
            {'avail_mb':r[2]//1024,'total_mb':r[1]//1024,'ours_mb':r[3]//1024,'foreign_mb':foreign//1024,'top':r[4],
             'top_mb':None if r[5] is None else r[5]//1024},r[4])
    # E3
    f=s['flash']
    if f is not None and 0<=now-f[0]<FLASH_FRESH:
        free,total,ours=f[1],f[2],f[3]
        mine=ours is not None and total is not None and ours*2>=total-free
        pct=None if not total else free*100//total
        crit=free<FLASH_CRIT_KB or (pct is not None and pct<FLASH_CRIT_PCT)
        low=free<FLASH_LOW_KB or (pct is not None and pct<FLASH_LOW_PCT)
        if (crit or low) and not mine:add(FLASH,2 if crit else 1,f[0],{'free_kb':free,'total_kb':total,'pct':pct})
    # E4
    h=[x for x in s['heat'] if 0<=now-x[0]<HOT_WINDOW];hot=[x for x in h if x[1]>=HOT_MC]
    if hot:
        mx=max(x[1] for x in hot)
        if len(hot)>=HOT_SAMPLES or (mx>=HOT_CRIT_MC and len(hot)>=2):
            add(HEAT,2 if mx>=HOT_CRIT_MC and len(hot)>=2 else 1,hot[0][0],{'max_c':mx//1000,'hot_samples':len(hot)})
    return out
