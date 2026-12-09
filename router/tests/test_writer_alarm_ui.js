// R3 (2.1.0-alpha12): a long WRITER-UNRESOLVED (status.writer_alarm) is a red bar on the page with its catalogue code and
// the button "Clear the stuck writer record"; the button asks first and sends writer_clear {confirm:true} only after Clear.
'use strict';
const assert=require('assert');
const fs=require('fs'),path=require('path');
const {load,strip,ROOT}=require('./approved_page');
const ALARM={code:'WRITER-UNRESOLVED-ALARM',since:1000,age:420,command:'uci',damaged:false};

(async()=>{
  { // no alarm: no bar
    const {T}=load({scn:'ok',lang:'ru',mutate:()=>{}});T.snap();
    assert.ok(!/data-writer-alarm/.test(T.B.banner()));
  }
  for(const lang of ['ru','en']){ // the bar: text, code link and button, RU and EN
    const {T}=load({scn:'ok',lang,mutate:({status})=>{status.writer_alarm=Object.assign({},ALARM);}});T.snap();
    const html=T.B.banner(),text=strip(html);
    assert.match(html,/class="note bad warnbar" data-writer-alarm/);
    assert.match(html,/data-act="code" data-code="WRITER-UNRESOLVED-ALARM"/);
    assert.match(html,/data-act="writerclear"/);
    assert.match(text,lang==='ru'?/Программа записи политики \(uci\) не подтвердила завершение уже 420 с/:/A policy writer \(uci\) has not confirmed its end for 420 s/);
    assert.match(text,lang==='ru'?/Снять зависшую запись/:/Clear the stuck writer record/);
  }
  { // a hostile command name or a wrong code is never shown
    const {T}=load({scn:'ok',lang:'en',mutate:({status})=>{status.writer_alarm=Object.assign({},ALARM,{command:'<img src=x onerror=1>',age:'x'});}});T.snap();
    const html=T.B.banner();
    assert.ok(!/<img/.test(html)&&!/onerror/.test(html),html);
    assert.match(strip(html),/has not confirmed its end for \? s/);
    const other=load({scn:'ok',lang:'en',mutate:({status})=>{status.writer_alarm={code:'OTHER'};}});other.T.snap();
    assert.ok(!/data-writer-alarm/.test(other.T.B.banner()));
  }
  { // the button asks first: Cancel sends nothing, Clear sends writer_clear(true) and refreshes on success
    const answers={writer_clear:()=>({cleared:true,code:'WRITER-CLEARED-BY-OWNER'})};
    const {T,calls,modals,toasts,methods,flush}=load({scn:'ok',lang:'en',answers,mutate:({status})=>{status.writer_alarm=Object.assign({},ALARM);}});
    T.HV.root={contains:()=>true,querySelectorAll:()=>[]};
    const click=act=>T.onClick({target:{closest:()=>({dataset:{act},tagName:'BUTTON',getAttribute:()=>null})},preventDefault(){},stopPropagation(){}});
    click('writerclear');
    assert.equal(modals.length,1);assert.match(modals[0].title,/Clear the stuck writer record\?/);
    assert.match(strip(modals[0].body),/no uci or rtp2 command runs/);
    assert.deepEqual(methods(),[],'no call before the confirmation');
    const [cancel,clear]=modals[0].buttons;
    assert.equal(cancel.fn,undefined,'Cancel only closes');
    assert.match(clear.cls,/danger/);
    clear.fn();for(let i=0;i<5;i++)await flush();
    const sent=calls.filter(c=>c.method==='writer_clear');
    assert.equal(sent.length,1);assert.deepEqual(sent[0].params,['confirm']);assert.deepEqual(sent[0].args,[true]);
    assert.ok(toasts.some(m=>/Record cleared/.test(m)),toasts.join('|'));
  }
  { // a refusal opens the failure dialog with the router's code
    const answers={writer_clear:()=>({cleared:false,code:'WRITER-STILL-RUNNING'})};
    const {T,modals,flush}=load({scn:'ok',lang:'en',answers,mutate:({status})=>{status.writer_alarm=Object.assign({},ALARM);}});
    T.HV.root={contains:()=>true,querySelectorAll:()=>[]};
    T.onClick({target:{closest:()=>({dataset:{act:'writerclear'},tagName:'BUTTON',getAttribute:()=>null})},preventDefault(){},stopPropagation(){}});
    modals[0].buttons[1].fn();for(let i=0;i<5;i++)await flush();
    assert.equal(modals.length,2);assert.match(modals[1].title,/Record not cleared/);assert.match(modals[1].body,/WRITER-STILL-RUNNING/);
  }
  { // catalogue rows and the Help topic exist in both languages
    const rows=fs.readFileSync(path.join(ROOT,'router/error_rows_extra.inc.js'),'utf8');
    for(const code of ['WRITER-UNRESOLVED-ALARM','WRITER-STILL-RUNNING','WRITER-CLEARED-BY-OWNER'])assert.ok(rows.includes('["'+code+'", "switch"'),code);
    assert.ok(rows.includes('["WRITER-", "switch"'),'WRITER- family');
    const help=fs.readFileSync(path.join(ROOT,'router/help_panel.inc.js'),'utf8');
    assert.ok(help.includes('"id": "writer-stuck"')&&help.includes('Снять зависшую запись')&&help.includes('Clear the stuck writer record'));
  }
  console.log('PASS: writer alarm bar (RU/EN, code link, safe text) and the confirmed manual clear (writer_clear)');
})().catch(e=>{console.error(e);process.exit(1);});
