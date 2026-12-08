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
              el('div',{class:'faint small'},'Previous: '+(event.previous_event_id||'-')+' · Next: '+(event.next_event_id||'-')),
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
  $('#brainLearning').onclick=async()=>{
    const body=modal('Brain Sleep & learned procedures');
    async function refresh(){
      try{
        const data=await api('/brain/learning');
        const run=el('button',{class:'btn btn-primary'},'Run bounded consolidation');
        const toggle=el('button',{class:'btn'},data.scheduled?'Disable scheduled Sleep':'Enable scheduled Sleep');
        run.onclick=async()=>{run.disabled=true;try{await api('/brain/learning/run',{method:'POST'});await refresh();}catch(e){body.append(errorNode(e));run.disabled=false;}};
        toggle.onclick=async()=>{try{await api('/brain/learning/settings',{method:'POST',body:{enabled:!data.scheduled}});await refresh();}catch(e){body.append(errorNode(e));}};
        body.replaceChildren(el('p',{class:'muted small'},'Local, incremental extraction of explicit user lessons. Approval is required before recall; no model training occurs here.'),el('div',{class:'row'},run,toggle));
        for(const p of data.procedures){
          const buttons=el('div',{class:'row'});
          for(const state of p.state==='candidate'?['approved','retired']:p.state==='approved'?['retired']:[]){
            const b=el('button',{class:'btn btn-sm'},state==='approved'?'Approve':'Retire');
            b.onclick=async()=>{try{await api('/brain/learning/procedures/'+encodeURIComponent(p.id)+'/review',{method:'POST',body:{state,expected_version:p.version}});await refresh();}catch(e){body.append(errorNode(e));}};
            buttons.append(b);
          }
          body.append(el('article',{class:'notice'},el('strong',{},p.state+' · revision '+p.version),el('p',{},p.content),el('p',{class:'mono small'},p.id),buttons));
        }
        body.append(el('details',{},el('summary',{},'Consolidation job history'),el('pre',{class:'json'},JSON.stringify(data.jobs,null,2))));
      }catch(e){body.replaceChildren(errorNode(e));}
    }await refresh();
  };
  window.PODABrain={associations:async(nodeId)=>{
    const body=modal('Committed association weights');
    async function refresh(){
      try{
        const data=await api('/brain/associations?node_id='+encodeURIComponent(nodeId));
        body.replaceChildren(el('p',{class:'muted small'},'These weights change graph activation. Geometry-derived links are edited in the 3D scene. No change to embedding vectors or model parameters.'));
        for(const l of data.links){
          const input=el('input',{class:'input',type:'number',min:0,max:1,step:.01,value:l.strength??.5,'aria-label':'Association weight'});
          const commit=el('button',{class:'btn btn-primary btn-sm'},'Commit weight');
          const discard=el('button',{class:'btn btn-sm'},'Discard');
          const history=el('button',{class:'btn btn-sm'},'Revisions');
          const detail=el('div',{});
          input.disabled=commit.disabled=['next','geometry_cosine'].includes(l.relation.toLowerCase());
          discard.onclick=()=>{input.value=l.strength??.5;};
          commit.onclick=async()=>{try{await api('/brain/associations/'+encodeURIComponent(l.id)+'/commit',{method:'POST',body:{weight:Number(input.value),expected_revision:l.updated_at}});await refresh();}catch(e){detail.replaceChildren(errorNode(e));}};
          history.onclick=async()=>{try{
            const data=await api('/brain/associations/'+encodeURIComponent(l.id)+'/history');detail.replaceChildren();
            for(const rev of data.revisions){
              const rollback=el('button',{class:'btn btn-sm'},'Rollback');
              rollback.disabled=rev.resulting_revision!==l.updated_at;
              rollback.onclick=async()=>{try{await api('/brain/associations/revisions/'+encodeURIComponent(rev.id)+'/rollback',{method:'POST'});await refresh();}catch(e){detail.append(errorNode(e));}};
              detail.append(el('div',{},rev.before_weight+' → '+rev.after_weight+' · '+rev.created_at,rollback));
            }
          }catch(e){detail.replaceChildren(errorNode(e));}};
          body.append(el('article',{class:'notice'},el('strong',{},l.source_title+' → '+l.target_title),el('p',{class:'small'},l.relation),el('div',{class:'row'},input,commit,discard,history),detail));
        }
      }catch(e){body.replaceChildren(errorNode(e));}
    }await refresh();
  }};
})();

