// Actual timeline rendering, confirmation and API wiring in the existing DOM test runner.
'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {JSDOM}=require('jsdom');
const root=path.join(__dirname,'../poda_app/static');
const settle=()=>new Promise(resolve=>setTimeout(resolve,20));

test('Brain timeline follows exact cross-stream source and creates a branch only after confirmation',async()=>{
  const dom=new JSDOM(fs.readFileSync(path.join(root,'memory.html'),'utf8'),{url:'http://127.0.0.1:8799/',runScripts:'outside-only'});
  const w=dom.window;
  try{
    w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
    w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event('close'));};
    w.eval(fs.readFileSync(path.join(root,'ui.js'),'utf8'));
    const calls=[];
    let confirmed=false;
    w.PODA.confirmDialog=async()=>confirmed;
    const base={role:'user',occurred_at:'2026-12-12T00:00:00Z',completion_state:'complete',state:'live',previous_event_id:null,next_event_id:null};
    w.PODA.api=async(url,opts={})=>{
      calls.push([url,opts]);
      if(url==='/brain/streams?limit=100')return {streams:[{session_id:'child',latest_at:'2026-12-12',event_count:1}]};
      if(url==='/brain/timeline?session_id=child')return {before:null,events:[{...base,id:'fork',sequence_no:1,content:'Child request',relations:[{kind:'BRANCHED_FROM',parent_id:'source',parent_stream_id:'session:parent',parent_sequence:37,parent_state:'live',source_revision:2}]}]};
      if(url==='/brain/timeline?session_id=parent&before=38')return {before:37,events:[{...base,id:'source',sequence_no:37,content:'Exact parent',relations:[]}]};
      if(url==='/brain/events/source/branch'&&opts.method==='POST')return {session_id:'new-branch'};
      throw Error('Unexpected call '+url);
    };
    w.eval(fs.readFileSync(path.join(root,'brain.js'),'utf8'));
    await w.document.querySelector('#brainTimeline').onclick();
    const button=text=>[...w.document.querySelectorAll('dialog button')].find(b=>b.textContent===text);
    assert.ok(button('Open exact source'));
    assert.match(w.document.querySelector('dialog').textContent,/source revision 2/);
    button('Open exact source').click();
    await settle();
    assert.equal(calls.at(-1)[0],'/brain/timeline?session_id=parent&before=38');
    assert.match(w.document.querySelector('dialog').textContent,/Selected branch source/);
    assert.match(w.document.querySelector('dialog').textContent,/Exact parent/);
    await button('Branch into Work Discussion').onclick();
    assert.equal(calls.filter(([url])=>url.endsWith('/branch')).length,0);
    confirmed=true;
    await button('Branch into Work Discussion').onclick();
    assert.equal(calls.at(-1)[0],'/brain/events/source/branch');
    assert.equal(calls.at(-1)[1].method,'POST');
    assert.equal(w.location.hash,'#/ask?session=new-branch');
  }finally{w.close();}
});
