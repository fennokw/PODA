const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');

test('stream bypasses total deadline and resumes by event ID',async()=>{
  const source=fs.readFileSync(path.join(__dirname,'../poda_app/static/app.js'),'utf8');
  const start=source.indexOf('  async function* chatEvents(');
  const end=source.indexOf('\n  const chatPhase',start);
  assert.ok(start>=0&&end>start);
  const requested=[];
  const encoder=new TextEncoder();
  const frame=(id,event,data)=>encoder.encode('id: '+id+'\nevent: '+event+'\ndata: '+JSON.stringify(data)+'\n\n');
  const batches=[
    [frame(1,'token',{text:'first'})],
    [frame(1,'token',{text:'first'}),frame(2,'heartbeat',{}),frame(3,'done',{answer:'first second'})]
  ];
  const api=async(url,opts)=>{
    requested.push(url);
    assert.equal(opts.timeoutMs,null);
    const chunks=batches.shift();
    assert.ok(chunks);
    return {ok:true,body:{getReader:()=>({read:async()=>chunks.length?{value:chunks.shift(),done:false}:{done:true},cancel:async()=>{}})}};
  };
  const deadlines=[];
  const fakeSetTimeout=(callback,ms)=>{deadlines.push(ms);if(ms<60000)queueMicrotask(callback);return 1;};
  const events=new Function('api','ApiError','setTimeout','clearTimeout',source.slice(start,end)+'\nreturn chatEvents;')(api,Error,fakeSetTimeout,()=>{});
  const received=[];
  for await(const event of events('test',new AbortController().signal))received.push(event);
  assert.deepEqual(requested,['/chat/runs/test/stream?after=0','/chat/runs/test/stream?after=1']);
  assert.deepEqual(received.map(x=>x[0]),['token','reconnecting','heartbeat','done']);
  assert.equal(received.at(-1)[1].answer,'first second');
  assert.ok(deadlines.includes(60000));
});
