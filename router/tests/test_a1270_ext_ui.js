// a12-70 (owner orders 22.11.2026): «Внешние причины: проверка провайдера» in «Servers»: ONE slider (6 steps, default Manual, saved
// at once as the string manual|week|day|6h|1h|inf through setup_response), the hint of the current step, the button
// «Проверить провайдера сейчас» (rpc ext_check_start, disabled while status.external_causes.running), the findings with code +
// database code + numeric code + RU/EN decoding + evidence (escaped), the empty state, the last report and the history, the Help topic.
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,ROOT,app}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const MODES=['manual','week','day','6h','1h','inf'];
const FINDING={group:'A',pattern:'PROVIDER-LOGIN-RATE-LIMIT',code:'PROVIDER-LOGIN-RATE-LIMIT',db:'VPN-EXT-001',numeric:'005-016-001',confidence:'medium',since:1700000000,
  subject:'nordvpn<b>x</b>',evidence:{refused_servers:3,window_s:600,note:'<i>e</i>'},servers:['de1.example','<u>s</u>'],
  explain:{ru:'Вероятно, лимит входов <b>',en:'Likely a login rate limit <b>'},advice:{ru:'Подождите',en:'Wait a while'}};
const click=(p,act)=>{p.T.HV.root={contains:()=>true};p.T.onClick({target:{closest:()=>({dataset:{act},tagName:'BUTTON',getAttribute(){return null;},setAttribute(){}})},preventDefault(){},stopPropagation(){}});p.T.HV.root=null;};
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru',p=load({lang});
    // default: manual, six steps, hint of manual
    p.T.snap();let h=p.T.B.ext();
    assert(/id="s-extMode"[^>]*min="0" max="5" step="1" value="0"/.test(h),lang+' slider: 6 steps, default manual');
    assert(h.includes(ru?'Только по кнопке':'Only by the button'),lang+' manual hint');
    assert(h.includes('data-act="extcheck"')&&!/data-act="extcheck" disabled/.test(h),lang+' button enabled');
    assert(h.includes(ru?'Проверить провайдера сейчас':'Check the provider now'),lang+' button text');
    assert(h.includes(ru?'Не найдено.':'Nothing found.')&&h.includes(ru?'Проверок ещё не было':'No check has run yet'),lang+' empty state');
    // hint per step
    for(const [i,m] of MODES.entries()){
      p.settings.provider_check=m;p.T.HV.draft=null;p.T.snap();h=p.T.B.ext();
      assert(new RegExp('value="'+i+'"').test(h),lang+' slider at '+m);
      if(m==='manual')continue;
      if(m==='inf')assert(h.includes(ru?'Постоянное пассивное наблюдение (без лишних входов) + активная проверка раз в день — самый бережный к провайдеру режим':'Continuous passive watching (no extra logins) + an active check once a day - the gentlest mode towards the provider'),lang+' inf hint');
      else assert(h.includes(ru?'до 6 попыток входа, не больше одного лишнего подключения; пропускается, если лимит аккаунта занят или идёт пауза после AUTH_FAILED':'up to 6 login attempts, at most one extra connection; skipped when the account limit is full or a pause after AUTH_FAILED is running')&&h.includes(ru?{week:'раз в 7 дней',day:'ночью, когда вы меньше пользуетесь сетью','6h':'4 раза в сутки','1h':'через 48 ч сама вернётся к «Раз в день»'}[m]:{week:'every 7 days',day:'at night when you use the network least','6h':'4 times a day','1h':'after 48 h it returns to «Once a day»'}[m]),lang+' hint of '+m);
    }
    // 1h: the 48 h countdown (owner 14:30)
    p.settings.provider_check='1h';p.status.external_causes={revert_at:Math.floor(Date.now()/1000)+31*3600-60};p.T.HV.draft=null;p.T.snap();h=p.T.B.ext();
    assert(h.includes(ru?'Ещё 31 ч, потом раз в день':'31 h left, then once a day'),lang+' 1h countdown');p.status.external_causes=undefined;
    // running: disabled + «Проверка идёт…»
    p.settings.provider_check='manual';p.T.HV.draft=null;p.status.external_causes={mode:'manual',running:true,active:[],history:[],checks:[]};p.T.snap();h=p.T.B.ext();
    assert(/data-act="extcheck" disabled/.test(h)&&h.includes(ru?'Проверка идёт…':'Check running…'),lang+' disabled while running');
    // finding + report + history, escaped
    p.status.external_causes={mode:'day',watch:false,running:false,next_check:1700003600,active:[FINDING],
      history:[{pattern:'PROVIDER-WIDE-OUTAGE',subject:'nord<s>',since:1699990000,until:1699995000}],
      checks:[{started:1699999000,finished:1699999200,attempts:2,results:[{n:1,kind:'openvpn',profile:'ovpn_<x>',host:'203.0.113.5',verdict:'auth_failed'},{n:2,kind:'wireguard',profile:'wg1',host:'198.51.100.2',verdict:'ok'}],
        active:[{pattern:'PROVIDER-LOGIN-RATE-LIMIT',db:'VPN-EXT-001',numeric:'005-016-001',provider:'nord',confidence:'low',evidence:{a:1},servers:[]}],skipped:['account-full']}]};
    p.settings.provider_check='day';p.T.HV.draft=null;p.T.snap();h=p.T.B.ext();
    assert(h.includes('data-code="PROVIDER-LOGIN-RATE-LIMIT"')&&h.includes('VPN-EXT-001')&&h.includes('005-016-001'),lang+' finding code + database + numeric code');
    assert(h.includes(ru?'Вероятно, VPN-провайдер ограничивает частоту входов':'The VPN provider likely limits the login rate'),lang+' decoding');
    assert(h.includes('refused_servers=3')&&h.includes(ru?'средняя уверенность':'medium confidence')&&h.includes(ru?'Вероятно, лимит входов':'Likely a login rate limit'),lang+' evidence, confidence, explain');
    assert(h.includes(ru?'Подождите':'Wait a while'),lang+' advice');
    assert(!/<b>x<\/b>|<i>e<\/i>|<u>s<\/u>|<s>|<x>/.test(h)&&h.includes('&lt;b&gt;'),lang+' everything escaped');
    assert(h.includes('203.0.113.5')&&h.includes(ru?'отказ во входе':'login refused')&&h.includes('ovpn_&lt;x&gt;')&&h.includes(ru?'попыток: 2':'attempts: 2'),lang+' report');
    assert(h.includes('data-code="PROVIDER-WIDE-OUTAGE"')&&h.includes(ru?'История':'History'),lang+' history');
    assert(h.includes(ru?'Следующая плановая проверка':'Next scheduled check'),lang+' next check');
    // empty but a check ran: when
    p.status.external_causes={mode:'manual',running:false,active:[],history:[],checks:[{started:1699999000,finished:1699999200,attempts:1,results:[],active:[],skipped:[]}]};p.T.snap();h=p.T.B.ext();
    assert(h.includes(ru?'Не найдено.':'Nothing found.')&&h.includes(ru?'Последняя проверка: ':'Last check: '),lang+' empty with last check');
    // Nano a17bf2d4 #3: the WAN fell during the check - the report says so with code + numeric code + decoding
    p.status.external_causes={mode:'manual',running:false,active:[],history:[],checks:[{started:1699999000,finished:1699999200,attempts:1,results:[],active:[],skipped:null,
      wan_lost:{code:'EXT-CHECK-WAN-LOST',db:'VPN-EXT-012',numeric:'005-016-012'}}]};p.T.snap();h=p.T.B.ext();
    assert(h.includes(ru?'WAN пропал во время проверки: ':'The WAN was lost during the check: ')&&h.includes('data-code="EXT-CHECK-WAN-LOST"')&&h.includes('VPN-EXT-012')&&h.includes('005-016-012'),lang+' WAN lost line');
    // the card with its Help link
    assert(p.T.tabs.srv().includes('data-b="ext"')&&p.T.tabs.srv().includes('data-h="external-causes"'),lang+' «Servers» card + Help link');
  }
  // each step is saved at once as the string value through setup_response
  for(const [i,m] of MODES.entries()){
    const p=load({lang:'en'});p.settings.provider_check=m==='manual'?'inf':'manual';p.T.HV.draft=null;p.T.snap();p.T.HV.root={contains:()=>true};
    p.T.onInput({target:{dataset:{set:'extMode'},type:'range',value:String(i),matches:()=>false},type:'change'});p.T.HV.root=null;await flush();
    const call=p.calls.find(c=>c.method==='setup_response');
    assert(call,m+': setup_response called');assert.strictEqual(JSON.stringify(call.params),JSON.stringify(['metric','provider_check']));assert.strictEqual(call.args[1],m);
    assert.strictEqual(p.settings.provider_check,m,m+': the inventory copy follows');
  }
  // a refused save goes back to the saved step
  {const p=load({lang:'en',answers:{setup_response:()=>({saved:false,code:'RESPONSE-METRIC-INVALID'})}});p.settings.provider_check='day';p.T.HV.draft=null;p.T.snap();p.T.HV.root={contains:()=>true};
    p.T.onInput({target:{dataset:{set:'extMode'},type:'range',value:'5',matches:()=>false},type:'change'});p.T.HV.root=null;await flush();
    assert.strictEqual(p.T.HV.draft.extMode,'day','refused: back to the saved step');}
  // the button calls ext_check_start without parameters; not again while it runs
  {const p=load({lang:'en',answers:{ext_check_start:()=>({ok:true})}});p.T.snap();click(p,'extcheck');await flush();
    const calls=p.calls.filter(c=>c.method==='ext_check_start');assert.strictEqual(calls.length,1,'ext_check_start called once');assert.strictEqual(calls[0].args.length,0,'no parameters');
    p.status.external_causes={running:true};p.T.snap();click(p,'extcheck');await flush();assert.strictEqual(p.calls.filter(c=>c.method==='ext_check_start').length,1,'no second call while running');}
  // the write path, the rpc and the Help topic
  const R=f=>fs.readFileSync(path.join(ROOT,f),'utf8'),L='router/files/usr/lib/homensai-vpn/';
  for(const f of ['setup_config.py','lua/setup.lua','setup_save.lua','inventory.lua'])assert(R(L+f).includes('provider_check'),f+' knows provider_check');
  assert(R(L+'agent.py').includes("'provider_check':''")&&R(L+'agent.py').includes("method=='ext_check_start'"),'agent.py: setup key + method');
  assert(R('router/files/usr/libexec/rpcd/homensai-vpn').includes('call:ext_check_start:2')&&R('router/files/usr/share/rpcd/acl.d/luci-app-homensai-vpn.json').includes('"ext_check_start"')&&R('router/files/usr/share/homensai-vpn/rpc-list.json').includes('ext_check_start'),'rpcd + ACL + list');
  const help=R('router/files/www/luci-static/resources/homensai-vpn/help'+app.ui_module.replace('dashboard','')+'.js');
  assert(help.includes("id:'external-causes'")&&help.includes('005-016-005')&&help.includes('PROVIDER-WIDE-OUTAGE')&&help.includes('EXT-CHECK-FINISHED')&&help.includes('Проверка провайдера'),'Help topic external-causes');
  console.log('PASS: provider check slider (6 steps, hints, saved as strings), button + running state, findings/report/history escaped, Help topic');
})().catch(e=>{console.error(e);process.exitCode=1;});
