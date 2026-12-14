// Loads the SHIPPED page (approved mockups A/C/D, 03.11.2026) into a vm with the synthetic pair fixture of the preview
// (qa/ui-preview/fixture-pair.js): no browser, no router. Every router call is recorded in order.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path');
const {luciE}=require('./luci_dom_model');  // BH3-01: E follows LuCI (a single scalar child -> innerHTML, recorded)
const ROOT=path.resolve(__dirname,'..','..');
const app=JSON.parse(fs.readFileSync(path.join(ROOT,'VERSION.json'),'utf8').replace(/^﻿/,'')).application;
const PAGE=path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+app.ui_module+'.js');
const CSS=path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+app.ui_stylesheet);
function pageSource(){return fs.readFileSync(PAGE,'utf8');}
function load(opts){
  opts=opts||{};const scn=opts.scn||'ok',innerHtml=[],calls=[],stored=Object.assign({},opts.storage||{}),modals=[],toasts=[];
  const settings={},profiles=[],status={profiles},inventory={profiles:[],servers:[],settings};
  const c={console,URL,URLSearchParams,Intl,Promise,Date,Math,JSON,Error,Object,Array,Number,String,Boolean,RegExp,Map,Set,WeakMap,
    setTimeout:(fn,ms)=>ms<=50?setTimeout(fn,0):0,clearTimeout(){},setInterval(){return 0;},clearInterval(){},
    location:{search:'?fixture=pair&scn='+scn+(opts.query||''),href:'http://router/cgi-bin/luci/admin/services/homensai-vpn',hash:opts.hash||'',pathname:'/cgi-bin/luci/admin/services/homensai-vpn'},
    localStorage:{getItem:k=>Object.prototype.hasOwnProperty.call(stored,k)?stored[k]:null,setItem:(k,v)=>{stored[k]=String(v);}},
    sessionStorage:{getItem:()=>null,setItem(){}},performance:{now:()=>Date.now()},navigator:opts.navigator||{},
    document:{hidden:false,head:null,activeElement:null,createElement:()=>({}),addEventListener(){},querySelector(){return null;},querySelectorAll(){return [];},getElementById(){return null;}},
    E:luciE((tag,attrs)=>({tag,attrs,children:[]}),innerHtml),L:{resource:p=>'/luci-static/resources/'+p,require:()=>Promise.reject(new Error('no lazy module in this test'))},
    poll:{add(){}},ui:{addNotification(){},showModal(){},hideModal(){}},view:{extend:o=>o},baseclass:{extend:o=>o},request:{},
    addEventListener(){},scrollTo(){},pageYOffset:0,fixtureCalls:[]};
  c.window=c;c.globalThis=c;
  c.pollFns=[];c.poll={add(fn){c.pollFns.push(fn);}};  // the page's poll callbacks, for tests that drive them
  const answers=Object.assign({inventory:()=>inventory,status:()=>status,setup_check:()=>({passed:true}),history:()=>({}),
    pair_manual:()=>({accepted:true,queued:true,completed:false,request_id:'b'.repeat(32)}),manual_switch:()=>({accepted:true,queued:true,completed:false,request_id:'c'.repeat(32)}),
    speed_start:()=>({accepted:true,run_id:'d'.repeat(32)}),fault_start:()=>({code:'FAULT-ACTIVE'}),statistics:()=>({events:[]})},opts.answers||{});
  /* a13-137: the page reads «Свой VPN» through ONE method, ownvpn_state; a test that answers the former ownvpn_status / ownvpn_view keeps working:
     ownvpn_state {} = its ownvpn_status answer (an answer without meta = a module status, taken as before), part = the former view action */
  if(!answers.ownvpn_state&&(answers.ownvpn_status||answers.ownvpn_view))answers.ownvpn_state=args=>{const part=args[0]||'';
    if(!part)return answers.ownvpn_status?answers.ownvpn_status([]):undefined;
    if(!answers.ownvpn_view)return undefined;
    if(part==='journal')return answers.ownvpn_view(['journal_get',args[1],null,args[args.length-1]]);
    return answers.ownvpn_view([part.indexOf('lane:')===0?'lane_get:'+part.slice(5):part+'_get']);};
  c.rpc={declare:spec=>(...args)=>{const a=answers[spec.method];return Promise.resolve(a?a(args):spec.method.indexOf('setup_')===0?{saved:true}:{queued:true,accepted:true});}};
  vm.createContext(c);
  vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-pair.js'),'utf8'),c);
  c.HV_FIXTURE({status,inventory,settings,profiles});
  if(opts.mutate)opts.mutate({status,inventory,settings,profiles});
  const inner=c.rpc.declare;
  c.rpc.declare=spec=>{const f=inner(spec);return (...args)=>{calls.push({method:spec.method,params:spec.params,args});return f(...args);};};
  const src=pageSource(),marker='return view.extend({',at=src.lastIndexOf(marker);
  const view=vm.runInContext('(function(){'+src.slice(0,at)+'globalThis.HVX=HVX;'+src.slice(at)+'\n})()',c);
  const T=c.HVX._test;
  // a12-97 (review CRITIC-96 B-05): the shipped page has Auto OFF (core.js AUTO_RETIRED = true; router/tests/test_a1297_auto_stub_ui.js
  // checks that shipped value and every closed start path). The older tests keep checking the dormant Auto code as it stays in the
  // package (the switch back is one constant): they run with the stub lifted unless a test asks for the shipped value (opts.autoRetired).
  c.HV_SHIPPED_AUTO_RETIRED=T.autoRetired();
  T.autoRetired(opts.autoRetired===undefined?false:opts.autoRetired===true);
  T.HV.inv=inventory;T.HV.st=status;T.HV.root=null;
  // a12-98 U-07: before the FIRST answer of the own VPN module the page says «Загрузка…» (ovLoading); the older tests start with the module already read
  // (the GL view as before); a test of the loading state passes opts.ownUnread
  if(opts.ownUnread!==true)T.OVS.rt=Date.now();
  // owner 25.11: the wizard first asks the mode; the older tests check the GL + Auto branch, a test passes opts.wmode (null = the choice page)
  T.HV.wmode=opts.wmode===undefined?'gl':opts.wmode;
  T.HV.testModal=o=>{modals.push(o);return {remove(){}};};T.HV.testToast=m=>{toasts.push(m);};
  T.setLocale(opts.lang||'ru');
  if(opts.tick!==false&&opts.mutate===undefined)c.HV_FIXTURE_CMD=undefined;
  T.snap();
  return {c,T,calls,innerHtml,modals,toasts,status,inventory,settings,profiles,stored,view,flush:()=>new Promise(r=>setTimeout(r,20)),
    methods:()=>calls.map(x=>x.method).filter(m=>m!=='status'&&m!=='history'&&m!=='inventory'&&m!=='advisor')};  // advisor: read-only (the slider curve)
}
function strip(html){return String(html).replace(/<[^>]*>/g,' ').replace(/&nbsp;|&#39;|&quot;|&amp;|&lt;|&gt;/g,' ').replace(/\s+/g,' ');}
module.exports={load,strip,pageSource,PAGE,CSS,ROOT,app};
