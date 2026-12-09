// The shipped page + the shipped help module booted into router/tests/mini_dom.js (alpha11 Help page tests).
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,strip,ROOT,app}=require('./approved_page');
const {makeDoc}=require('./mini_dom');
const lazyFile=path.join(ROOT,'router/files/www/luci-static/resources/'+app.ui_lazy_modules.find(m=>/help[0-9]+\.js$/.test(m)));
const moduleSource=fs.readFileSync(lazyFile,'utf8');
const flush=()=>new Promise(r=>setTimeout(r,25));
/* The shipped page booted into a mini DOM with the real help module behind L.require. */
async function page(opts){
  opts=opts||{};
  const p=load({lang:opts.lang||'ru',scn:opts.scn,storage:opts.storage,hash:opts.hash});
  const doc=makeDoc();doc.execCommand=()=>true;
  const c=p.c;c.document=doc;c.history={replaceState:(s,t,u)=>{c.location.hash=u.slice(u.indexOf('#'));}};
  c.baseclass.extend=spec=>Object.assign(spec,{instantiate(){return spec;}});
  // the help module behind its own name; another optional module (srv<N>.js, server display standard) is not loaded here
  c.L.require=name=>/\.help[0-9]+$/.test(name)?Promise.resolve(vm.runInContext('(function(){'+moduleSource+'})()',c).instantiate([])):Promise.reject(new Error('not loaded in this harness: '+name));
  const root=doc.createElement('div');doc.root.appendChild(root);
  if(opts.lang)c.localStorage.setItem('homensai-vpn-language',opts.lang);
  c.HVX.boot(root,[p.inventory,p.status]);
  p.T.HV.testModal=o=>{p.modals.push(o);return {remove(){}};};p.T.HV.testToast=m=>{p.toasts.push(m);};
  await flush();
  return Object.assign(p,{doc,root,HV:p.T.HV,
    q:sel=>root.querySelector(sel),qa:sel=>root.querySelectorAll(sel),
    click:async sel=>{const el=typeof sel==='string'?root.querySelector(sel):sel;assert(el,'no element '+sel);el.click();await flush();return el;},
    text:sel=>strip((root.querySelector(sel)||{innerHTML:''}).innerHTML)});
}
module.exports={page,moduleSource,flush};
