// HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/
// a12-32: the code card shows the error database line: link to the database page, «Цифровой код 005-002-051» /
// «Numeric code …» and the former code in brackets; the shipped Help module carries the same code (one place).
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.resolve(__dirname,'..','..');
const ctx={};vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(root,'router/ui/catalogue_help.js'),'utf8')+'\n'+fs.readFileSync(path.join(root,'router/ui/error_db.js'),'utf8'),ctx);
const table=fs.readFileSync(path.join(root,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt'),'utf8');
// before the table is read: an empty hidden slot, the card itself still renders
let html=ctx.codeCatalogueBodyHTML(['WAN-001','monitor','Internet is down','Нет интернета','why','почему','do','делать'],'WAN-001','ru');
assert.ok(/<p class="small code-db" data-errdb="WAN-001" data-lang="ru" hidden><\/p>/.test(html),html);
ctx.ERRDB=ctx.errorDbParse(table);
html=ctx.codeCatalogueBodyHTML(['WAN-001','monitor','Internet is down','Нет интернета','why','почему','do','делать'],'WAN-001','ru');
assert.ok(html.includes('<a class="mono" href="https://homensai.github.io/ERROR-DATABASE/errors/VPN-MON-051" target="_blank" rel="noopener">VPN-MON-051</a> · Цифровой код 005-002-051 (прежний код WAN-001)'),html);
assert.ok(html.indexOf('Нет интернета')<html.indexOf('Цифровой код'),'text first, then the codes');
html=ctx.codeCatalogueBodyHTML(['WAN-001','monitor','Internet is down','Нет интернета','why','почему','do','делать'],'WAN-001','en');
assert.ok(html.includes('VPN-MON-051</a> · Numeric code 005-002-051 (former code WAN-001)'),html);
// a family row and a full code of the family both resolve; an unknown code shows no database line
assert.deepStrictEqual(ctx.errorDbOf('PAIR-SOMETHING-NEW'),ctx.errorDbOf('PAIR-*'));
assert.ok(ctx.errorDbOf('PAIR-*'));
assert.strictEqual(ctx.errorDbHTML('NOT-A-CODE','ru'),'');
assert.deepStrictEqual(Array.from(ctx.errorDbOf('CHANNEL-CONGESTED-ON')),['VPN-MON-070','005-002-070']);
assert.deepStrictEqual(Array.from(ctx.errorDbOf('SYSTEM-001')),['VPN-INST-163','005-003-163']);
// a12-70: a superseded code is struck out, says «code is invalid, replaced by X» with a link and the reason; a valid code does not
html=ctx.errorDbHTML('WG-SERVER-NO-ANSWER','ru');
assert.ok(html.includes('<s>')&&html.includes('Код недействителен, заменён на')&&html.includes('VPN-SRV-063')&&html.includes('WG-SERVER-SILENT'),html);
assert.ok(ctx.errorDbHTML('WG-SERVER-NO-ANSWER','en').includes('The code is invalid, replaced by'));
assert.strictEqual(ctx.errorDbSuperseded('WAN-001'),null);
assert.ok(!ctx.errorDbHTML('WAN-001','ru').includes('<s>'));
// the escaped former code cannot break the markup
assert.ok(!ctx.errorDbSlot('<x>','ru').includes('<x>'));
// the shipped Help module and the page builder carry the same functions
const version=JSON.parse(fs.readFileSync(path.join(root,'VERSION.json'),'utf8')).application.ui_module.replace('dashboard','');
const help=fs.readFileSync(path.join(root,'router/files/www/luci-static/resources/homensai-vpn/help'+version+'.js'),'utf8');
for(const name of ['function errorDbParse(','function errorDbSlot(',"errorDbSlot(code,lang)","homensai-vpn/errdb.txt"])assert.ok(help.includes(name),name);
console.log('ERRDB-UI-OK');
