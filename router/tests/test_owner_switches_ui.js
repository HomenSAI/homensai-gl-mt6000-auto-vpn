// R7 (2.1.0-alpha12): the auto-adaptation card shows the switches of the data window made by Auto (the advisor counts only
// these: away / back, unnecessary) apart from the switches the owner made (network_advisor.journal.pair owner_*), RU and EN.
'use strict';
const assert=require('assert');
const {load,strip}=require('./approved_page');

function card(pair,lang){
  const p=load({lang,mutate:({status})=>{status.network_advisor={mode:'advice',window_days:7,curve_version:1,
    current:{t_ref:0.5,slider_t:0.5,attached:true,label:'slider',nearest_t:0.5,failure_model:'hmm',theta:0.6,dur_b:5,pg:0.95,primary_stable:120,rescue_stable:10},
    recommendation:null,journal:pair===undefined?undefined:{days:7,window_days:7,tunnels:{},pair},last_change:null};}});
  p.c.HV_FIXTURE_ADVISOR_OFF=true;p.T.snap();
  return p.T.advCardHTML();
}
for(const lang of ['ru','en']){
  const html=card({switches:3,returns:2,unnecessary:1,owner_switches:4,owner_returns:5},lang);
  assert.match(html,/data-adv="pair"/);
  const text=strip(html);
  assert.ok(text.includes(lang==='ru'?'Переключения за окно':'Switches in the window'),text);
  assert.ok(text.includes('Auto: 3 / 2 '+(lang==='ru'?'(уход / возврат), лишних 1':'(away / back), unnecessary 1')),text);
  assert.ok(text.includes((lang==='ru'?'вы: ':'you: ')+'4 / 5'),text);
}
{ // a journal of an older router (no owner fields) shows zeros for the owner; no journal: no line
  assert.ok(strip(card({switches:1,returns:0,unnecessary:0},'en')).includes('you: 0 / 0'));
  assert.ok(!/data-adv="pair"/.test(card(undefined,'en')));
  assert.ok(strip(card({switches:'<b>',returns:null,unnecessary:1,owner_switches:2,owner_returns:0},'en')).includes('Auto: 0 / 0'),'non-numbers are 0');
}
console.log('PASS: auto-adaptation card - Auto switches apart from the owner\'s (RU/EN)');
