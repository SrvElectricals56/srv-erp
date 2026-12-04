const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

function setup({isNew = true, dirty = true, permission = true} = {}) {
 const events = {}, dialogs = [], calls = [];
 let hooks, routes = 0, saves = 0, reloads = 0;
 const location = {href: 'http://test/app/sales-order/new-test', reload(){reloads++;}};
 const button = {prop(){return this;}};
 const frm = {doctype:'Sales Order', doc:{name:'new-test',docstatus:0,__unsaved:dirty},
  is_new:()=>isNew, is_dirty:()=>!!frm.doc.__unsaved,
  save:async()=>{saves++; isNew=false; frm.doc.__unsaved=0;}, reload_doc:async()=>{reloads++;}};
 const window = {cur_frm:frm, location, history:{replaceState(s,t,url){location.href=url;}},
  addEventListener:(name,fn)=>events[name]=fn, removeEventListener(){}};
 const frappe = {router:{route:async()=>{routes++;},is_app_route:p=>p.startsWith('/app')},
  ui:{form:{on:(dt,handlers)=>hooks=handlers},Dialog:class {
   constructor(options){Object.assign(this,options);dialogs.push(this);}
   show(){} hide(){this.onhide();} get_primary_btn(){return button;} get_secondary_btn(){return button;}
  }},model:{can_delete:()=>permission,delete_from_locals:(dt,name)=>{delete locals[dt][name];}},
  after_ajax:async()=>{}, call:async options=>calls.push(options),throw:message=>{throw Error(message);}};
 const locals={'Sales Order':{'new-test':frm.doc}};
 vm.runInNewContext(fs.readFileSync(`${__dirname}/../../public/js/sales_order_leave_guard.js`,'utf8'),{
  window,frappe,locals,document:{activeElement:{blur(){}},addEventListener(){}},URL,__:s=>s,console:{error(){}},
 });
 hooks.refresh(frm);
 return {frappe,frm,window,events,dialogs,calls,counts:()=>({routes,saves,reloads}),
  leave(){location.href='http://test/app/customer';return frappe.router.route();}};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 let s=setup();let leaving=s.leave();await tick();assert.equal(s.counts().routes,0);
 assert.equal(s.window.location.href,'http://test/app/sales-order/new-test');
 s.dialogs[0].hide();await leaving;assert.equal(s.counts().routes,0,'Closing dialog stays on order');
 leaving=s.leave();await tick();await s.dialogs[1].primary_action();await leaving;
 assert.equal(s.counts().saves,1);assert.equal(s.counts().routes,1);assert.equal(s.calls.length,0);

 s=setup();leaving=s.leave();await tick();await s.dialogs[0].secondary_action();await leaving;
 assert.equal(s.calls.length,0,'New order discarded without server deletion');assert.equal(s.counts().routes,1);

 s=setup({isNew:false});leaving=s.leave();await tick();await s.dialogs[0].secondary_action();await leaving;
 assert.equal(s.calls[0].method,'frappe.client.delete');assert.equal(s.counts().routes,1);

 s=setup({isNew:false,permission:false});leaving=s.leave();await tick();await s.dialogs[0].secondary_action();
 assert.equal(s.calls.length,0);assert.equal(s.counts().routes,0);s.dialogs[0].hide();await leaving;

 s=setup();s.frm.save=async()=>{};leaving=s.leave();await tick();await s.dialogs[0].primary_action();
 assert.equal(s.counts().routes,0,'Invalid save keeps order open');s.dialogs[0].hide();await leaving;

 s=setup({isNew:false,dirty:false});await s.leave();assert.equal(s.dialogs.length,0);assert.equal(s.counts().routes,1);

 s=setup();let prevented=false;const refreshing=s.events.keydown({key:'F5',preventDefault(){prevented=true;},stopImmediatePropagation(){}});
 await tick();assert.equal(prevented,true);assert.equal(s.counts().reloads,0);
 await s.dialogs[0].secondary_action();await refreshing;assert.equal(s.counts().reloads,1);

 s=setup();prevented=false;const unload={preventDefault(){prevented=true;}};s.events.beforeunload(unload);
 assert.equal(prevented,true);assert.equal(unload.returnValue,'');
 console.log('Passed: blocked navigation, dismiss stays, explicit save, new-order discard, saved-order deletion, permission denial, failed validation, clean-order navigation, refresh shortcut, native unload warning.');
})().catch(error=>{console.error(error);process.exitCode=1;});
