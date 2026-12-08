/* Actual Brain views over the local, authenticated API. No independent state. */
(function(){
  'use strict';
  const {$,el,api,errorNode,confirmDialog}=window.PODA;
  function modal(title){
    const body=el('div',{style:{maxHeight:'65vh',overflow:'auto',minWidth:'min(70vw,650px)'}});
    const close=el('button',{class:'btn'},'Close');
    const dialog=el('dialog',{},el('h2',{},title),body,close);
    close.onclick=()=>dialog.close();
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    document.body.append(dialog);dialog.showModal();return body;
  }
  $('#brainTimeline').onclick=async()=>{
    const body=modal('Chronological experience timeline');
    try{
      const data=await api('/brain/streams?limit=100');
      const select=el('select',{class:'input','aria-label':'Provenance stream'},...data.streams.map(s=>el('option',{value:s.session_id},s.latest_at+' · '+s.event_count+' experiences · '+s.session_id.slice(0,8))));
      const entries=el('div',{});const older=el('button',{class:'btn'},'Earlier experiences');
      let cursor=null, generation=0;
      async function load(reset){
        if(reset){generation++;cursor=null;entries.replaceChildren();}
        const own=generation;older.disabled=true;
        try{
          const page=await api('/brain/timeline?session_id='+encodeURIComponent(select.value)+(cursor?'&before='+cursor:''));
          if(own!==generation)return;
          const fragment=document.createDocumentFragment();
          for(const event of page.events){
            fragment.append(el('article',{class:'notice',style:{margin:'8px 0'}},
              el('div',{class:'mono small'},'#'+event.sequence_no+' · '+event.role+' · '+event.occurred_at+' · '+event.completion_state),
              el('div',{class:'faint small'},'Previous: '+(event.previous_event_id||'—')+' · Next: '+(event.next_event_id||'—')),
              el('div',{style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}},event.content??'[Deleted or unavailable]')));
          }
          entries.prepend(fragment);cursor=page.before;older.disabled=!cursor;
        }catch(err){if(own===generation)entries.append(errorNode(err));}
      }
      select.onchange=()=>load(true);older.onclick=()=>load(false);
      body.append(el('p',{class:'muted small'},'Streams are provenance, not semantic regions. Older legacy records may have missing lineage.'),select,older,entries);
      if(data.streams.length)await load(true);else older.disabled=true;
    }catch(err){body.replaceChildren(errorNode(err));}
  };
  $('#brainObjectives').onclick=async()=>{
    const body=modal('Persistent objectives');
    async function refresh(){
      try{
        const data=await api('/brain/objectives');
        body.replaceChildren(el('p',{class:'muted small'},'Execution receipts are evidence, not confirmation that a goal is complete. Objective changes do not grant tool access or stop a running operation.'));
        for(const goal of data.objectives){
          const buttons=el('div',{class:'row'});
          const valid=goal.state==='active'?['paused','blocked','completed','cancelled']:['paused','blocked'].includes(goal.state)?['active','completed','cancelled']:[];
          for(const state of valid){
            const b=el('button',{class:'btn btn-sm'},state);
            b.onclick=async()=>{
              if(!(await confirmDialog({title:'Mark objective '+state+'?',body:'This records your goal state only. It does not execute actions or verify prior effects.',confirmLabel:'Confirm'})))return;
              try{await api('/brain/objectives/'+encodeURIComponent(goal.id)+'/state',{method:'POST',body:{state,expected_version:goal.version}});await refresh();}catch(err){body.append(errorNode(err));}
            };buttons.append(b);
          }
          body.append(el('article',{class:'notice',style:{margin:'8px 0'}},
              el('strong',{},goal.state+' · '+goal.goal),el('p',{class:'small'},goal.created_at+' · revision '+goal.version),
              el('details',{},el('summary',{},goal.checkpoints.length+' checkpoints · '+goal.receipts.length+' receipts'),el('pre',{class:'json'},JSON.stringify({checkpoints:goal.checkpoints,receipts:goal.receipts},null,2))),buttons));
        }
      }catch(err){body.replaceChildren(errorNode(err));}
    }await refresh();
  };
})();
