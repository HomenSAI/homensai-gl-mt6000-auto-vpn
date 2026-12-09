/* Experiment page: loads exp<N>.js (ui/experiment.js) */
var EXP={n:'__LAZY_EXP_MODULE__',m:0,p:0};
function expHost(){return '<div data-exp-host><p role="status">'+t('Загрузка…','Loading…')+'</p></div>';}
function expMount(){var h=$('[data-exp-host]',HV.root);if(!h)return;if(EXP.m)return EXP.m.mount(h);if(!EXP.p)EXP.p=L.require(EXP.n).then(function(m){EXP.m=m.create({t:t,esc:esc,rpcCall:rpcCall,toast:toast,modal:modal,codeFull:codeFull});expMount();},function(){EXP.p=0;h.innerHTML='<p role="alert">UI-EXP-LOAD-FAILED</p>';});}
