'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {JSDOM}=require('jsdom');
const root=path.join(__dirname,'../poda_app/static');
test('Sleep review submits exact supersession revision and all applicability fields',async()=>{
  const dom=new JSDOM(fs.readFileSync(path.join(root,'memory.html'),'utf8'),{url:'http://127.0.0.1:8799/',runScripts:'outside-only'});
  const w=dom.window;
  try{
    w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
    w.HTMLDialogElement.prototype.close=function(){this.open=false;};
    w.eval(fs.readFileSync(path.join(root,'ui.js'),'utf8'));
    let calls=[];
    w.PODA.api=async(url,opts={})=>{
      calls.push([url,opts]);
      if(url==='/brain/learning')return {scheduled:false,pending_events:1,pending_workflows:0,jobs:[],procedures:[
        {id:'old',state:'approved',version:7,content:'Old method'},{id:'new',state:'candidate',version:3,content:'New method'}]};
      if(url==='/brain/learning/procedures/new/review')return {version:4};
      throw Error(url);
    };
    w.eval(fs.readFileSync(path.join(root,'brain.js'),'utf8'));
    await w.document.querySelector('#brainLearning').onclick();
    const candidate=[...w.document.querySelectorAll('dialog article')].find(e=>e.textContent.includes('New method'));
    assert.ok(candidate);
    candidate.querySelector('select').value='old';
    for(const e of candidate.querySelectorAll('textarea'))e.value='reviewed '+e.getAttribute('aria-label');
    await [...candidate.querySelectorAll('button')].find(b=>b.textContent==='Approve').onclick();
    const [url,opts]=calls.find(([url])=>url.includes('/review'));
    assert.equal(url,'/brain/learning/procedures/new/review');
    assert.equal(opts.body.expected_version,3);assert.equal(opts.body.supersedes,'old');assert.equal(opts.body.expected_superseded_version,7);
    assert.equal(Object.keys(opts.body.details).length,6);
    assert.equal(opts.body.details.verification,'reviewed verification');
  }finally{w.close();}
});
