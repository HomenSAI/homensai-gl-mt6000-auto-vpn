// A very small HTML DOM for the page tests (no jsdom in this repository): parses the page's own escaped HTML strings into
// elements with attributes, dataset, classList, innerHTML (re-parsed on assignment), insertAdjacentHTML, querySelector(All)
// for compound selectors (tag, #id, .class, [attr], [attr="v"]) with descendant and child (>) combinators and comma lists, closest,
// contains, focus (recorded in doc.activeElement) and addEventListener (recorded, callable through dispatch).
'use strict';
const VOID=new Set(['input','br','img','hr','meta','link','wbr','source','col','area','base','embed','param','track']);
function decode(s){return String(s).replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&nbsp;/g,' ').replace(/&amp;/g,'&');}
function makeDoc(){
  const doc={activeElement:null,listeners:{}};
  class El{
    constructor(tag,attrs){this.tagName=String(tag||'#root').toUpperCase();this.attrs=Object.assign({},attrs||{});this.children=[];this.parentNode=null;this._html='';this.listeners={};this.text='';
      const self=this;this.classList={contains:c=>self.className.split(/\s+/).includes(c),add:c=>{if(!self.classList.contains(c))self.className=(self.className+' '+c).trim();},
        remove:c=>{self.className=self.className.split(/\s+/).filter(x=>x&&x!==c).join(' ');},toggle:(c,on)=>{on=on===undefined?!self.classList.contains(c):!!on;on?self.classList.add(c):self.classList.remove(c);return on;}};
      this.style={setProperty(){},removeProperty(){}};}
    get id(){return this.attrs.id||'';}
    get className(){return this.attrs.class||'';}set className(v){this.attrs.class=String(v);}
    get dataset(){const d={};for(const k of Object.keys(this.attrs))if(k.indexOf('data-')===0)d[k.slice(5).replace(/-([a-z])/g,(m,c)=>c.toUpperCase())]=this.attrs[k];return d;}
    get hidden(){return 'hidden' in this.attrs;}set hidden(v){if(v)this.attrs.hidden='';else delete this.attrs.hidden;}
    get disabled(){return 'disabled' in this.attrs;}set disabled(v){if(v)this.attrs.disabled='';else delete this.attrs.disabled;}
    get value(){return this.attrs.value||'';}set value(v){this.attrs.value=String(v);}
    get open(){return 'open' in this.attrs;}set open(v){if(v)this.attrs.open='';else delete this.attrs.open;}
    get isConnected(){let n=this;while(n.parentNode)n=n.parentNode;return n===doc.root;}
    getAttribute(k){return Object.prototype.hasOwnProperty.call(this.attrs,k)?this.attrs[k]:null;}
    setAttribute(k,v){this.attrs[k]=String(v);}removeAttribute(k){delete this.attrs[k];}hasAttribute(k){return k in this.attrs;}
    get innerHTML(){return this._html;}
    set innerHTML(html){for(const c of this.children)c.parentNode=null;this.children=[];this._html=String(html);parseInto(this,this._html);}
    get textContent(){return this.text+this.children.map(c=>c instanceof El?c.textContent:typeof c==='string'?c:'').join('');}
    set textContent(v){this.children=[];this.text=String(v);this._html=String(v);}
    insertAdjacentHTML(pos,html){const holder=new El('div');parseInto(holder,String(html));for(const c of holder.children){c.parentNode=this;this.children.push(c);}this._html+=html;}
    appendChild(n){if(n.parentNode)n.parentNode.removeChild(n);n.parentNode=this;this.children.push(n);return n;}
    removeChild(n){this.children=this.children.filter(c=>c!==n);n.parentNode=null;return n;}
    remove(){if(this.parentNode)this.parentNode.removeChild(this);}
    contains(n){while(n){if(n===this)return true;n=n.parentNode;}return false;}
    closest(sel){let n=this;while(n&&n.tagName!=='#ROOT'){if(matches(n,sel))return n;n=n.parentNode;}return null;}
    matches(sel){return matches(this,sel);}
    querySelectorAll(sel){const out=[];const walk=n=>{for(const c of n.children||[]){if(!(c instanceof El))continue;if(matches(c,sel,this))out.push(c);walk(c);}};walk(this);return out;}
    querySelector(sel){return this.querySelectorAll(sel)[0]||null;}
    focus(){doc.activeElement=this;}
    blur(){if(doc.activeElement===this)doc.activeElement=null;}
    scrollIntoView(){this.scrolled=(this.scrolled||0)+1;}
    select(){this.selected=true;}
    addEventListener(type,fn){(this.listeners[type]=this.listeners[type]||[]).push(fn);}
    removeEventListener(type,fn){this.listeners[type]=(this.listeners[type]||[]).filter(f=>f!==fn);}
    dispatch(type,extra){const e=Object.assign({type,target:this,defaultPrevented:false,preventDefault(){this.defaultPrevented=true;},stopPropagation(){}},extra||{});
      let n=this;while(n){for(const fn of (n.listeners[type]||[]))fn(e);n=n.parentNode;}return e;}
    click(){return this.dispatch('click');}
  }
  function parseInto(parent,html){
    const re=/<!--[\s\S]*?-->|<\/([a-zA-Z0-9-]+)\s*>|<([a-zA-Z][a-zA-Z0-9-]*)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|[^<]+|</g;
    const stack=[{el:parent,start:0}];let m;
    while((m=re.exec(html))){
      const top=stack[stack.length-1];
      if(m[1]){const tag=m[1].toUpperCase();for(let i=stack.length-1;i>0;i--){if(stack[i].el.tagName===tag){for(let j=stack.length-1;j>=i;j--){stack[j].el._html=html.slice(stack[j].start,j===i?m.index:m.index);}stack.length=i;break;}}continue;}
      if(m[2]){const attrs={};const ar=/([^\s=>\/]+)(?:\s*=\s*("([^"]*)"|'([^']*)'|([^\s>]+)))?/g;let a;while((a=ar.exec(m[3]||''))){attrs[a[1].toLowerCase()]=a[2]===undefined?'':decode(a[3]!==undefined?a[3]:a[4]!==undefined?a[4]:a[5]);}
        const el=new El(m[2],attrs);el.parentNode=top.el;top.el.children.push(el);
        if(!VOID.has(m[2].toLowerCase())&&!m[4])stack.push({el,start:re.lastIndex});continue;}
      if(m[0]&&m[0][0]!=='<'||m[0]==='<'){top.el.text+=decode(m[0]);}
    }
    for(let j=stack.length-1;j>0;j--)stack[j].el._html=html.slice(stack[j].start);
  }
  function compound(el,s){
    const re=/^([a-zA-Z0-9*-]+)?((?:#[\w-]+|\.[\w-]+|\[[^\]]+\])*)$/;const m=re.exec(s.trim());if(!m)throw new Error('mini_dom selector: '+s);
    if(m[1]&&m[1]!=='*'&&el.tagName!==m[1].toUpperCase())return false;
    const parts=m[2].match(/#[\w-]+|\.[\w-]+|\[[^\]]+\]/g)||[];
    for(const p of parts){
      if(p[0]==='#'){if(el.id!==p.slice(1))return false;}
      else if(p[0]==='.'){if(!el.classList.contains(p.slice(1)))return false;}
      else{const a=/^\[([^=\]]+)(?:=("([^"]*)"|'([^']*)'|([^\]]*)))?\]$/.exec(p);const k=a[1].trim();if(!(k in el.attrs))return false;
        if(a[2]!==undefined){const v=a[3]!==undefined?a[3]:a[4]!==undefined?a[4]:a[5];if(el.attrs[k]!==v)return false;}}
    }
    return true;
  }
  function matches(el,sel,scope){
    return String(sel).split(',').some(one=>{
      const toks=one.trim().replace(/\s*>\s*/g,' > ').split(/\s+/);  // compound ( ' ' | '>' compound )*
      const up=(node,k)=>{  // does node match toks[k] with the chain before it?
        if(!compound(node,toks[k]))return false;if(k===0)return true;
        const comb=toks[k-1]==='>'?'>':' ',prev=comb==='>'?k-2:k-1;let n=node.parentNode;
        if(comb==='>')return !!n&&n!==scope&&n.tagName!=='#ROOT'&&up(n,prev);
        while(n&&n!==scope&&n.tagName!=='#ROOT'){if(up(n,prev))return true;n=n.parentNode;}return false;};
      return up(el,toks.length-1);});
  }
  doc.El=El;doc.root=new El('#root');doc.body=doc.root;
  doc.createElement=tag=>new El(tag);
  doc.querySelector=sel=>doc.root.querySelector(sel);doc.querySelectorAll=sel=>doc.root.querySelectorAll(sel);
  doc.getElementById=id=>doc.root.querySelector('#'+id);
  doc.addEventListener=(type,fn)=>{(doc.listeners[type]=doc.listeners[type]||[]).push(fn);};
  doc.key=(key,extra)=>{const e=Object.assign({type:'keydown',key,target:doc.activeElement||doc.body,defaultPrevented:false,preventDefault(){this.defaultPrevented=true;}},extra||{});for(const fn of (doc.listeners.keydown||[]))fn(e);return e;};
  return doc;
}
module.exports={makeDoc};
