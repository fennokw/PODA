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
      async function load(reset,atSequence=null,focusId=null){
        if(reset){generation++;cursor=atSequence===null?null:atSequence+1;entries.replaceChildren();}
        const own=generation;older.disabled=true;
        try{
          const page=await api('/brain/timeline?session_id='+encodeURIComponent(select.value)+(cursor?'&before='+cursor:''));
          if(own!==generation)return;
          const fragment=document.createDocumentFragment();
          for(const event of page.events){
            const detail=el('div',{}), inspect=el('button',{class:'btn btn-sm'},'Related evidence'), revisions=el('button',{class:'btn btn-sm'},'Prior revisions');
            inspect.onclick=async()=>{try{const d=await api('/brain/neighborhood?node_id='+encodeURIComponent('event:'+event.id));detail.replaceChildren(el('pre',{class:'json'},JSON.stringify(d,null,2)));}catch(e){detail.replaceChildren(errorNode(e));}};
            revisions.onclick=async()=>{try{const d=await api('/brain/events/'+encodeURIComponent(event.id)+'/revisions');detail.replaceChildren(el('pre',{class:'json'},JSON.stringify(d,null,2)));}catch(e){detail.replaceChildren(errorNode(e));}};
            const branch=el('button',{class:'btn btn-sm'},'Branch into Work Discussion');
            branch.disabled=event.state==='deleted'||!['user','assistant'].includes(event.role);
            branch.onclick=async()=>{
              if(!await confirmDialog({title:'Branch from this experience?',body:'Create a new Work Discussion with historical context up to this message. The original remains unchanged. Prior approvals, active tasks and tool grants are not copied.',confirmLabel:'Create branch'}))return;
              branch.disabled=true;
              try{const created=await api('/brain/events/'+encodeURIComponent(event.id)+'/branch',{method:'POST'});window.location.assign('/#/ask?session='+encodeURIComponent(created.session_id));}
              catch(e){detail.replaceChildren(errorNode(e));branch.disabled=false;}
            };
            const forget=el('button',{class:'btn btn-sm'},'Forget experience');
            forget.disabled=event.state==='deleted'||event.role.startsWith('tool_');
            forget.onclick=async()=>{if(!await confirmDialog({title:'Forget this experience?',body:'Deletes the retained source and its linked derived copies. Backup files and external exports are not removed. This cannot be undone in Brain.',confirmLabel:'Forget'}))return;try{await api('/brain/events/'+encodeURIComponent(event.id)+'/forget',{method:'POST',body:{confirm:true}});await load(true);}catch(e){detail.replaceChildren(errorNode(e));}};
            fragment.append(el('article',{class:'notice',style:{margin:'8px 0'}},
              el('div',{class:'mono small'},'#'+event.sequence_no+' · '+event.role+' · '+event.occurred_at+' · '+event.completion_state+(event.id===focusId?' · Selected branch source':'')),
              el('div',{class:'faint small'},'Previous: '+(event.previous_event_id||'-')+' · Next: '+(event.next_event_id||'-')),
              ...(event.relations||[]).map(link=>el('div',{class:'small'},link.kind+' · '+link.parent_id+' · '+link.parent_state+(link.source_revision?' · source revision '+link.source_revision:''),
                link.parent_stream_id.startsWith('session:')?el('button',{class:'btn btn-sm btn-ghost',onclick:async()=>{const sid=link.parent_stream_id.slice(8);if(!Array.from(select.options).some(o=>o.value===sid))select.append(el('option',{value:sid},'Source stream '+sid.slice(0,8)));select.value=sid;await load(true,link.parent_sequence,link.parent_id);}},'Open exact source'):null)),
              el('div',{style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}},event.content??'[Deleted or unavailable]'),el('div',{class:'row'},inspect,revisions,branch,forget),detail));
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
        const [queue,all]=await Promise.all([api('/brain/queue'),api('/brain/objectives')]);
        const data={objectives:[...queue.objectives,...all.objectives.filter(g=>!queue.objectives.some(q=>q.id===g.id))]};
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
          const policy=el('details',{},el('summary',{},'Scheduling & verified end conditions'));
          const priority=el('input',{type:'number',min:-10,max:10,value:goal.priority||0});
          const deps=el('select',{multiple:true,size:Math.min(5,data.objectives.length)},...data.objectives.filter(g=>g.id!==goal.id).map(g=>{const o=el('option',{value:g.id},g.goal.slice(0,100));o.selected=(goal.dependencies||[]).includes(g.id);return o;}));
          const apply=el('button',{class:'btn btn-sm'},'Save dependencies & priority');
          apply.onclick=async()=>{try{await api('/brain/objectives/'+encodeURIComponent(goal.id)+'/policy',{method:'POST',body:{expected_version:goal.version,priority:Number(priority.value),dependencies:[...deps.selectedOptions].map(o=>o.value)}});await refresh();}catch(err){body.append(errorNode(err));}};
          const fieldsByTool={fs_read:['sha256'],sandbox_read:['sha256'],mail_read:['read','flagged','mailbox'],desktop_native_observe:['element'],notion_calendar_read:['event'],github_read_file:['blob'],project_manager_detail:['task'],workload_details:['fields'],daily_updates_list:['schedule'],messages_read:['message']};
          const labels={fs_read:'Granted file SHA-256',sandbox_read:'Sandbox file SHA-256',mail_read:'Exact email state',desktop_native_observe:'Exact application control value',notion_calendar_read:'Exact calendar event',github_read_file:'GitHub commit and blob',project_manager_detail:'Exact project task',workload_details:'Exact tracked work item fields',daily_updates_list:'Exact automation schedule',messages_read:'Exact message digest'};
          const tool=el('select',{},...Object.entries(labels).map(([value,label])=>el('option',{value},label)));
          const path=el('input',{placeholder:'Exact file path or JSON tool arguments',class:'input'}),expected=el('input',{placeholder:'Expected hash, mailbox, or typed JSON value',class:'input'});
          const field=el('select',{},el('option',{value:'sha256'},'sha256'));
          tool.onchange=()=>{field.replaceChildren(...fieldsByTool[tool.value].map(f=>el('option',{value:f},f)));};
          const verify=el('button',{class:'btn btn-sm'},'Add required readback');
          verify.onclick=async()=>{try{await api('/brain/objectives/'+encodeURIComponent(goal.id)+'/criteria',{method:'POST',body:{expected_version:goal.version,tool:tool.value,args:['fs_read','sandbox_read'].includes(tool.value)?{path:path.value}:JSON.parse(path.value||'{}'),field:field.value,expected:['sha256','mailbox','blob'].includes(field.value)?expected.value:JSON.parse(expected.value)}});await refresh();}catch(err){body.append(errorNode(err));}};
          const editable=['active','paused','blocked'].includes(goal.state);
          const seal=el('button',{class:'btn btn-sm'},goal.criteria_sealed?'Re-review criteria':'Confirm these criteria cover the entire objective');
          seal.disabled=!editable||!(goal.criteria||[]).length;
          seal.onclick=async()=>{if(!await confirmDialog({title:'Review terminal criteria?',body:'Confirm these conditions together prove the entire objective. PODA must collect fresh readback evidence; this does not authorize any action.',confirmLabel:'Confirm criteria'}))return;try{await api('/brain/objectives/'+encodeURIComponent(goal.id)+'/seal',{method:'POST',body:{expected_version:goal.version,confirm:true}});await refresh();}catch(err){body.append(errorNode(err));}};
          const readback=el("button",{class:"btn btn-sm"},"Verify all conditions now");
          readback.disabled=!editable||!goal.criteria_sealed||!!(goal.blocked_by||[]).length||(goal.criteria||[]).some(c=>c.tool.startsWith("desktop_"));
          readback.onclick=async()=>{try{await api("/brain/objectives/"+encodeURIComponent(goal.id)+"/verify",{method:"POST",body:{expected_version:goal.version,confirm:true}});await refresh();}catch(err){body.append(errorNode(err));}};
          const resume=el("p",{class:"mono small"},"In chat: resume objective "+goal.id);
          apply.disabled=verify.disabled=!editable;
          policy.append(el('label',{},'Priority ',priority),el('label',{},'Requires completed objectives ',deps),apply,el('p',{class:'small'},(goal.blocked_by||[]).length?'Waiting for '+goal.blocked_by.length+' dependencies':'No unfinished dependencies'),el('pre',{class:'json'},JSON.stringify(goal.criteria||[],null,2)),tool,field,path,expected,verify,seal,readback,resume);
          const recovery=el('details',{},el('summary',{},'Outcome recovery and comparison evidence'));
          recovery.append(el('p',{class:'small muted'},'Inspection never retries a write. Matching evidence establishes the intended state now, not causation. A manual decision is not verified completion.'));
          if(goal.completion_basis)recovery.append(el('p',{class:'small'},'Completion basis: '+goal.completion_basis));
          for(const c of goal.recoveries||[]){
            const panel=el('div',{class:'notice'},el('strong',{},c.tool+' · '+c.state),el('p',{class:'small'},'Original receipt: '+(c.receipt_id||'unavailable')),el('pre',{class:'json'},JSON.stringify(c.readback||{note:'Manual inspection required'},null,2)),el('pre',{class:'json'},JSON.stringify(c.observations||[],null,2)));
            const inspect=el('button',{class:'btn btn-sm'},'Inspect exact effect'),review=el('button',{class:'btn btn-sm'},'Record manual inspection');
            inspect.disabled=c.state!=='uncertain'||!c.readback||c.inspections>=c.max_inspections;
            review.disabled=c.state!=='uncertain';
            const endpoint='/brain/objectives/'+encodeURIComponent(goal.id)+'/recoveries/'+encodeURIComponent(c.id);
            inspect.onclick=async()=>{try{if(!await confirmDialog({title:'Inspect original effect?',body:'This performs only the displayed readback, subject to current grants. It does not repeat the write.',confirmLabel:'Inspect'}))return;await api(endpoint+'/inspect',{method:'POST',body:{expected_version:goal.version,confirm:true}});await refresh();}catch(e){panel.append(errorNode(e));}};
            review.onclick=async()=>{try{if(!await confirmDialog({title:'Record manual inspection?',body:'Confirm you have inspected the current state. This does not verify the old effect or authorize replay. A different correction requires fresh review.',confirmLabel:'Record inspection'}))return;await api(endpoint+'/acknowledge',{method:'POST',body:{expected_version:goal.version,confirm:true}});await refresh();}catch(e){panel.append(errorNode(e));}};
            panel.append(inspect,review);recovery.append(panel);
          }
          recovery.append(el('pre',{class:'json'},JSON.stringify(goal.readback_evidence||[],null,2)));
          policy.append(recovery);
          const hierarchy=el('details',{},el('summary',{},'Objective hierarchy'));
          const parent=el('select',{},el('option',{value:''},'No parent'),...data.objectives.filter(g=>g.id!==goal.id&&['active','paused','blocked'].includes(g.state)).map(g=>el('option',{value:g.id},g.goal.slice(0,100))));
          parent.value=goal.parent_id||'';
          const setParent=el('button',{class:'btn btn-sm'},'Save parent objective');
          setParent.disabled=!editable;
          setParent.onclick=async()=>{try{const selected=data.objectives.find(g=>g.id===parent.value);await api('/brain/objectives/'+encodeURIComponent(goal.id)+'/parent',{method:'POST',body:{expected_version:goal.version,parent_id:selected?.id||null,parent_version:selected?.version||null}});await refresh();}catch(e){hierarchy.append(errorNode(e));}};
          hierarchy.append(el('p',{class:'small'},'A parent cannot execute mutations or verify completion until its child objectives are complete.'),parent,setParent,el('p',{class:'small'},'Children: '+(goal.children||[]).map(id=>data.objectives.find(g=>g.id===id)?.goal||id).join('; ')));
          policy.append(hierarchy);
          const schedules=el('details',{},el('summary',{},'Scheduled execution and verification'));
          const base='/brain/objectives/'+encodeURIComponent(goal.id);
          const iso=input=>{if(!input.value)throw new Error('Choose a local date and time');return new Date(input.value).toISOString();};
          const due=el('input',{type:'datetime-local','aria-label':'Plan execution time'}),deadline=el('input',{type:'datetime-local','aria-label':'Plan execution deadline'});
          const pending=(goal.checkpoints||[]).filter(p=>p.status==='pending'&&!(goal.scheduled_plans||[]).some(j=>j.proposal_id===p.id));
          const pick=el('select',{},...pending.map(p=>el('option',{value:p.id},p.created_at+' · '+p.id.slice(0,12))));
          const preview=el('pre',{class:'json'}),review=el('button',{class:'btn btn-sm'},'Review exact proposal'),schedule=el('button',{class:'btn btn-sm'},'Authorize scheduled plan');
          let reviewed=null;review.disabled=goal.state!=='active'||!pending.length;schedule.disabled=true;
          pick.onchange=()=>{reviewed=null;schedule.disabled=true;preview.replaceChildren();};
          review.onclick=async()=>{try{const selected=pick.value;const p=await api('/agent/proposals/'+encodeURIComponent(selected));if(selected!==pick.value)return;if(p.status!=='pending')throw new Error('Proposal no longer pending');preview.textContent=JSON.stringify(p.plan,null,2);reviewed=selected;schedule.disabled=false;}catch(e){preview.replaceChildren(errorNode(e));}};
          schedule.onclick=async()=>{try{if(reviewed!==pick.value)throw new Error('Review the exact proposal first');const due_at=iso(due),end=iso(deadline);if(!await confirmDialog({title:'Authorize this exact plan for later execution?',body:'PODA will execute only the reviewed immutable proposal, within the stated time window, with current grants. Native, destructive and unsupported operations require fresh approval. Uncertain writes are never repeated.',confirmLabel:'Authorize exact plan'}))return;await api(base+'/schedule-plan',{method:'POST',body:{expected_version:goal.version,proposal_id:reviewed,due_at,deadline:end,confirm:true}});await refresh();}catch(e){schedules.append(errorNode(e));}};
          schedules.append(el('p',{class:'small muted'},'Schedule a reviewed pending plan. Review the full arguments; successful execution does not establish objective completion.'),pick,review,preview,el('label',{},'Execute after ',due),el('label',{},'Expires ',deadline),schedule);
          for(const job of goal.scheduled_plans||[]){const stop=el('button',{class:'btn btn-sm'},'Cancel scheduled plan');stop.disabled=!['queued','running'].includes(job.state);stop.onclick=async()=>{try{await api(base+'/schedule-plan/'+encodeURIComponent(job.proposal_id),{method:'DELETE'});await refresh();}catch(e){schedules.append(errorNode(e));}};schedules.append(el('div',{class:'notice'},el('p',{},job.state+' · '+job.due_at+' · '+(job.last_result||'')),stop));}
          const checkDue=el('input',{type:'datetime-local','aria-label':'Verification time'}),checkDeadline=el('input',{type:'datetime-local','aria-label':'Optional verification deadline'}),checkInterval=el('input',{type:'number',value:300,min:60,max:86400,'aria-label':'Verification retry seconds'}),checkAttempts=el('input',{type:'number',value:3,min:1,max:10,'aria-label':'Verification attempt limit'});
          const scheduleCheck=el('button',{class:'btn btn-sm'},'Schedule reviewed readback'),stopCheck=el('button',{class:'btn btn-sm'},'Cancel scheduled readback');
          scheduleCheck.disabled=goal.state!=='active'||!goal.criteria_sealed||(goal.criteria||[]).some(c=>c.tool.startsWith('desktop_'));
          stopCheck.disabled=!goal.schedule||!['queued','running'].includes(goal.schedule.state);
          scheduleCheck.onclick=async()=>{try{if(!await confirmDialog({title:'Schedule independent readback?',body:'Only reviewed read operations will run, subject to current permission and the unchanged objective revision.',confirmLabel:'Schedule readback'}))return;await api(base+'/schedule-verification',{method:'POST',body:{expected_version:goal.version,due_at:iso(checkDue),deadline:checkDeadline.value?iso(checkDeadline):null,interval_seconds:Number(checkInterval.value),max_attempts:Number(checkAttempts.value),confirm:true}});await refresh();}catch(e){schedules.append(errorNode(e));}};
          stopCheck.onclick=async()=>{try{await api(base+'/schedule-verification',{method:'DELETE'});await refresh();}catch(e){schedules.append(errorNode(e));}};
          schedules.append(el('p',{class:'small'},goal.schedule?goal.schedule.state+' · '+goal.schedule.due_at+' · '+(goal.schedule.last_result||''):'No scheduled readback'),el('label',{},'Verify after ',checkDue),el('label',{},'Optional deadline ',checkDeadline),el('label',{},'Retry seconds ',checkInterval),el('label',{},'Maximum attempts ',checkAttempts),scheduleCheck,stopCheck);
          const replan=el('details',{},el('summary',{},'Autonomous progression and recovery'));
          const reDue=el('input',{type:'datetime-local','aria-label':'Replan start time'}),reEnd=el('input',{type:'datetime-local','aria-label':'Replan deadline'}),reAttempts=el('input',{type:'number',value:3,min:1,max:5,'aria-label':'Draft attempt limit'});
          const reStart=el('button',{class:'btn btn-sm'},'Authorize bounded draft planning'),reStop=el('button',{class:'btn btn-sm'},'Cancel draft planning');
          const reActive=goal.replan&&['queued','running','awaiting_review'].includes(goal.replan.state);
          reStart.disabled=reActive||!['active','blocked'].includes(goal.state);reStop.disabled=!reActive;
          reStart.onclick=async()=>{try{if(!await confirmDialog({title:'Authorize autonomous draft planning?',body:'PODA may prepare new reviewable proposals within this time and attempt budget. New tools never execute without review. Uncertain effects require inspection, and native targets require fresh interactive access.',confirmLabel:'Authorize drafts only'}))return;await api(base+'/schedule-replanning',{method:'POST',body:{expected_version:goal.version,due_at:iso(reDue),deadline:iso(reEnd),interval_seconds:300,max_attempts:Number(reAttempts.value),confirm:true}});await refresh();}catch(e){replan.append(errorNode(e));}};
          reStop.onclick=async()=>{try{await api(base+'/schedule-replanning',{method:'DELETE'});await refresh();}catch(e){replan.append(errorNode(e));}};
          replan.append(el('p',{class:'small muted'},'Reviewed execution and readback share the priority and resource queue. Drafts are separate from execution approval.'),el('p',{class:'small'},goal.replan?goal.replan.state+' · '+goal.replan.attempts+'/'+goal.replan.max_attempts+' attempts · '+(goal.replan.last_result||''):'No autonomous draft policy'),el('label',{},'Draft after ',reDue),el('label',{},'Expires ',reEnd),el('label',{},'Maximum drafts ',reAttempts),reStart,reStop);
          if(goal.replan?.proposal_id&&goal.replan.state==='awaiting_review'){
            const pid=goal.replan.proposal_id,details=el('pre',{class:'json'}),view=el('button',{class:'btn btn-sm'},'Inspect new draft'),approve=el('button',{class:'btn btn-sm'},'Approve exact draft now'),reject=el('button',{class:'btn btn-sm'},'Reject draft');
            approve.disabled=true;
            view.onclick=async()=>{try{const p=await api('/agent/proposals/'+encodeURIComponent(pid));details.textContent=JSON.stringify(p.plan,null,2);approve.disabled=p.status!=='pending';}catch(e){replan.append(errorNode(e));}};
            approve.onclick=async()=>{try{if(!await confirmDialog({title:'Execute this exact reviewed draft?',body:'Only the displayed proposal will execute, with current grants and dependencies.',confirmLabel:'Execute reviewed draft'}))return;await api('/agent/proposals/'+encodeURIComponent(pid)+'/approve',{method:'POST'});await refresh();}catch(e){replan.append(errorNode(e));}};
            reject.onclick=async()=>{try{await api('/agent/proposals/'+encodeURIComponent(pid)+'/reject',{method:'POST'});await refresh();}catch(e){replan.append(errorNode(e));}};
            replan.append(view,details,approve,reject);
          }
          schedules.append(replan);
          policy.append(schedules);
          const planGraph=el('details',{},el('summary',{},'Durable plan · '+(goal.subgoals||[]).length+' subgoals · '+(goal.planned_actions||[]).length+' actions'));
          const sourceLabel={model:'Semantic decomposition',concrete:'Concrete action fallback  -  remaining requirements need review',action_graph:'Canonical action checkpoints'}[goal.plan_source]||'No materialized plan yet';
          planGraph.append(el('p',{class:'small'},sourceLabel),el('p',{class:'muted small'},goal.planning_note||'No materialized plan yet.'));
          if((goal.objective_blocked_by||[]).length)planGraph.append(el('p',{class:'small'},'Required objectives unfinished: '+goal.objective_blocked_by.join(', ')));
          for(const s of goal.subgoals||[]){
            planGraph.append(el('div',{class:'notice'},el('strong',{},s.goal),el('p',{class:'small'},s.state+(s.ready?' · ready to plan':'')),el('p',{class:'small'},'Criterion: '+s.done_when),el('p',{class:'small'},'Requires: '+(s.depends_on||[]).join(', ')+' · Blocked by: '+(s.blocked_by||[]).join(', '))));
          }
          for(const a of goal.planned_actions||[]){
            planGraph.append(el('p',{class:'small'},a.tool+' · '+a.state+(a.ready?' · eligible for review':'')+(a.blocker?' · '+a.blocker:'')+(a.receipt_id?' · receipt '+a.receipt_id.slice(0,8):'')));
          }
          body.append(el('article',{class:'notice',style:{margin:'8px 0'}},
              el('strong',{},goal.state+' · '+goal.goal),planGraph,el('p',{class:'small'},goal.created_at+' · revision '+goal.version),
              el('details',{},el('summary',{},goal.checkpoints.length+' checkpoints · '+goal.receipts.length+' receipts'),el('pre',{class:'json'},JSON.stringify({checkpoints:goal.checkpoints,receipts:goal.receipts,steps:goal.steps,verification:goal.verification},null,2))),policy,buttons));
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
        body.replaceChildren(el('p',{class:'muted small'},'Local, incremental extraction of explicit user lessons and supported verified workflows. Approval is required before recall; no model training occurs here. Pending source events: '+data.pending_events+' · Pending verified workflows: '+data.pending_workflows),el('div',{class:'row'},run,toggle));
        for(const p of data.procedures){
          const buttons=el('div',{class:'row'});
          const prior=el('select',{class:'input','aria-label':'Supersede approved procedure'},el('option',{value:''},'No supersession'),...data.procedures.filter(x=>x.state==='approved'&&x.id!==p.id).map(x=>el('option',{value:x.id},x.content.slice(0,100))));
          const fields={};
          if(p.state==='candidate'){
            for(const key of ['scope','prerequisites','steps','expected_effect','verification','failure_modes']){
              fields[key]=el('textarea',{class:'input','aria-label':key,placeholder:key.replaceAll('_',' ')});
              fields[key].value=p.candidate_draft?.[key]||(key==='steps'?p.content:'');
            }
          }
          for(const state of p.state==='candidate'?['approved','retired']:p.state==='approved'?['retired']:[]){
            const b=el('button',{class:'btn btn-sm'},state==='approved'?'Approve':'Retire');
            b.onclick=async()=>{try{await api('/brain/learning/procedures/'+encodeURIComponent(p.id)+'/review',{method:'POST',body:{state,expected_version:p.version,...(state==='approved'?{details:Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,v.value])),supersedes:prior.value||null,expected_superseded_version:data.procedures.find(x=>x.id===prior.value)?.version||null}:{})}});await refresh();}catch(e){body.append(errorNode(e));}};
            buttons.append(b);
          }
          body.append(el('article',{class:'notice'},el('strong',{},p.state+' · revision '+p.version),el('p',{},p.content),el('p',{class:'mono small'},p.id),...(p.state==='candidate'?[prior,...Object.values(fields)]:[]),el('details',{},el('summary',{},'Review and verification evidence'),el('pre',{class:'json'},JSON.stringify({details:p.details,workflow:p.workflow_evidence,reviews:p.reviews,training_draft:p.training_draft},null,2))),buttons));
        }
        body.append(el('details',{},el('summary',{},'Consolidation job history'),el('pre',{class:'json'},JSON.stringify(data.jobs,null,2))));
      }catch(e){body.replaceChildren(errorNode(e));}
    }await refresh();
  };
  window.PODABrain={inspect:async(nodeId)=>{
    const body=modal('Canonical source graph');
    let generation=0;
    async function load(id){
      const current=++generation;body.replaceChildren(el('p',{},'Loading source…'));
      try{
        const data=await api('/brain/neighborhood?node_id='+encodeURIComponent(id));
        if(current!==generation)return;
        const selected=data.nodes.find(n=>n.node_id===id);
        body.replaceChildren(el('h3',{},selected?.kind+' · '+selected?.label),el('div',{class:'mono small'},id),el('pre',{class:'json'},JSON.stringify(data.detail||selected,null,2)));
        for(const edge of data.edges){
          const next=edge.src===id?edge.dst:edge.src,n=data.nodes.find(x=>x.node_id===next);
          if(!n)continue;
          const btn=el('button',{class:'btn btn-sm'},edge.kind+' · '+n.kind+' · '+n.label);
          btn.onclick=()=>load(next);body.append(el('div',{class:'row'},btn));
        }
      }catch(e){if(current===generation)body.replaceChildren(errorNode(e));}
    }
    await load(nodeId);
  },associations:async(nodeId)=>{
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
  $('#brainNeural').onclick=async()=>{
    const body=modal('Experimental neural adaptation');
    async function refresh(){
      try{
        const [data,learn,quality]=await Promise.all([api('/brain/neural'),api('/brain/learning'),api('/brain/quality')]);
        const select=el('select',{class:'input','aria-label':'Base model'},...data.models.map(m=>el('option',{value:m.id},m.label)));
        const inspect=el('button',{class:'btn'},'Inspect actual GGUF');
        const fingerprint=el('input',{class:'input',placeholder:'Expected base SHA-256 from adapter provenance','aria-label':'Expected base SHA-256'});
        const path=el('input',{class:'input',placeholder:'Absolute path to local LoRA GGUF','aria-label':'Adapter path'});
        const proc=el('select',{class:'input','aria-label':'Approved procedure'},...learn.procedures.filter(p=>p.state==='approved').map(p=>el('option',{value:p.id},p.content.slice(0,100))));
        const output=el('div',{});
        const register=el('button',{class:'btn btn-primary'},'Register candidate');
        inspect.onclick=async()=>{inspect.disabled=true;try{
          const d=await api('/brain/neural/inspect?model_id='+encodeURIComponent(select.value));
          output.replaceChildren(el('pre',{class:'json'},JSON.stringify(d,null,2)));
        }catch(e){output.replaceChildren(errorNode(e));}finally{inspect.disabled=false;}};
        register.disabled=!data.capability.supported||!proc.options.length||!select.options.length;
        register.onclick=async()=>{if(!(await confirmDialog({title:'Register experimental adapter?',body:'Only register adapters whose source and base checkpoint you trust. Encrypted at rest; llama.cpp must temporarily materialize the artifact in a private file while loading. The file is removed after verification.',confirmLabel:'Register'})))return;
          register.disabled=true;try{await api('/brain/neural/register',{method:'POST',body:{model_id:select.value,base_sha256:fingerprint.value,procedure_id:proc.value,adapter_path:path.value,confirm_local_artifact:true}});await refresh();}catch(e){output.replaceChildren(errorNode(e));register.disabled=false;}};
        body.replaceChildren(el('p',{class:'muted small'},'Actual local LoRA loading and comparison, not graph-weight editing. Optional local training is available in Training; feature steering remains experimental. Deployment only affects matching ordinary replies, not tools.'),el('pre',{class:'json'},JSON.stringify(data.capability,null,2)),select,inspect,fingerprint,path,proc,register,output);
        for(const a of data.adapters){
          const detail=el('div',{}),prompt=el('textarea',{class:'input',placeholder:'Non-sensitive evaluation prompt',rows:3});
          const compare=el('button',{class:'btn'},'Run actual baseline vs adapter');
          compare.disabled=!['candidate','evaluated'].includes(a.state);
          compare.onclick=async()=>{compare.disabled=true;try{const result=await api('/brain/neural/'+a.id+'/evaluate',{method:'POST',body:{model_id:a.model_id,prompt:prompt.value}});detail.replaceChildren(el('pre',{class:'json'},JSON.stringify(result,null,2)),el('button',{class:'btn',onclick:refresh},'Refresh state'));}catch(e){detail.replaceChildren(errorNode(e));compare.disabled=false;}};
          const role=el('select',{class:'input','aria-label':'Evaluation role'},...quality.supported_roles.map(x=>el('option',{value:x},x)));
          const suite=el('textarea',{class:'input',rows:5,placeholder:'JSON array: 4+ target and 4+ control cases, each {prompt,expected,split}'});
          const validate=el('button',{class:'btn'},'Run reviewed held-out suite');
          validate.disabled=!['candidate','evaluated'].includes(a.state);
          validate.onclick=async()=>{if(!await confirmDialog({title:'Evaluate local adapter?',body:'Confirm these independently reviewed cases were not used in training. Exact-answer scoring is local and no tools execute.',confirmLabel:'Evaluate'}))return;validate.disabled=true;try{const result=await api('/brain/neural/'+a.id+'/quality',{method:'POST',body:{model_id:a.model_id,role:role.value,cases:JSON.parse(suite.value),consent:true}});detail.replaceChildren(el('pre',{class:'json'},JSON.stringify(result,null,2)),el('button',{class:'btn',onclick:refresh},'Refresh state'));}catch(e){detail.replaceChildren(errorNode(e));validate.disabled=false;}};
          const passed=quality.evaluations.some(q=>q.adapter_id===a.id&&q.passed);
          const buttons=el('div',{class:'row'});
          for(const state of a.state==='evaluated'&&passed?['deployed','retired']:a.state==='deployed'?['evaluated','retired']:a.state==='retired'?[]:['retired']){
            const b=el('button',{class:'btn'},state==='deployed'?'Deploy after review':state==='evaluated'?'Deactivate / rollback':'Retire permanently');
            b.onclick=async()=>{if(!(await confirmDialog({title:state==='deployed'?'Deploy actual LoRA?':state==='evaluated'?'Roll back this deployment?':'Retire adapter?',body:state==='evaluated'?'New requests will use the base model or another separately approved adapter. The evaluated artifact is retained for explicit redeployment. In-flight replies can finish.':'This cannot grant permissions. Deployment requires reviewed current-model quality; retirement cannot be reversed.',confirmLabel:'Confirm'})))return;
              try{await api('/brain/neural/'+a.id+'/state',{method:'POST',body:{state,expected_version:a.version,reviewed:true}});await refresh();}catch(e){detail.replaceChildren(errorNode(e));}};
            buttons.append(b);
          }
          body.append(el('article',{class:'notice'},el('strong',{},a.model_id+' · '+a.state),el('p',{class:'mono small'},a.adapter_sha256),a.evaluation_json?el('details',{},el('summary',{},'Actual evaluation'),el('pre',{class:'json'},JSON.stringify(JSON.parse(a.evaluation_json),null,2))):null,prompt,compare,role,suite,validate,el('pre',{class:'json'},JSON.stringify(quality.evaluations.filter(q=>q.adapter_id===a.id),null,2)),buttons,detail));
        }
      }catch(e){body.replaceChildren(errorNode(e));}
    }await refresh();
  };
  $('#brainRegions').onclick=async()=>{
    const body=modal('Overlapping semantic regions');
    async function refresh(){
      try{
        const data=await api('/brain/regions');
        const build=el('button',{class:'btn btn-primary'},'Enrich next batch');
        build.onclick=async()=>{build.disabled=true;try{await api('/brain/regions/refresh',{method:'POST'});await refresh();}catch(e){body.append(errorNode(e));build.disabled=false;}};
        body.replaceChildren(el('p',{class:'muted small'},'Regions are derived from actual local embeddings, independently of chat streams and display coordinates. Outliers may be unassigned.'),build);
        for(const r of data.regions){
          const name=el('input',{class:'input',value:r.label,'aria-label':'Region label'});
          const save=el('button',{class:'btn'},'Commit label');
          const details=el('div',{});
          save.onclick=async()=>{try{await api('/brain/regions/'+r.id+'/rename',{method:'POST',body:{label:name.value,expected_revision:r.revision,locked:true}});await refresh();}catch(e){details.replaceChildren(errorNode(e));}};
          const members=el('button',{class:'btn'},'Inspect members');
          members.onclick=async()=>{try{const d=await api('/brain/regions/'+r.id);details.replaceChildren(...d.members.map(m=>el('p',{class:'small'},m.kind+' · '+m.label+' · '+m.membership.toFixed(3)+' · '+m.node_id)));}catch(e){details.replaceChildren(errorNode(e));}};
          body.append(el('article',{class:'notice'},el('strong',{},(r.level?'Subregion':'Region')+' · '+r.members+' members'),el('p',{class:'mono small'},r.id+(r.parent_id?' · parent '+r.parent_id:'')),name,save,members,details));
        }
      }catch(e){body.replaceChildren(errorNode(e));}
    }await refresh();
  };
  $('#brainTraining').onclick=async()=>{
    const body=modal('Local neural training');
    async function refresh(){
      try{
        const [data,learn,neural,quality]=await Promise.all([api('/brain/training'),api('/brain/learning'),api('/brain/neural'),api('/brain/quality')]);
        const proc=el('select',{class:'input','aria-label':'Approved source procedure'},...learn.procedures.filter(p=>p.state==='approved').map(p=>el('option',{value:p.id},p.content.slice(0,100))));
        const model=el('select',{class:'input','aria-label':'Installed text checkpoint'},...neural.models.map(m=>el('option',{value:m.id},m.label)));
        const replay=el('select',{class:'input','aria-label':'Prior validated adapter'},el('option',{value:''},'First learning cycle  -  no replay'),...neural.adapters.filter(a=>['evaluated','deployed'].includes(a.state)&&data.jobs.some(j=>j.adapter_id===a.id&&j.state==='succeeded')&&quality.evaluations.some(q=>q.adapter_id===a.id&&q.passed)).map(a=>el('option',{value:a.id},a.model_id+' · '+a.id.slice(0,12))));
        const input=el('textarea',{class:'input',placeholder:'Reviewed input prompt'});
        const target=el('textarea',{class:'input',placeholder:'Verified expected answer'});
        const split=el('select',{class:'input','aria-label':'Dataset split'},...['train','eval','control'].map(s=>el('option',{value:s},s)));
        const group=el('input',{class:'input',placeholder:'Independent example group'});
        const add=el('button',{class:'btn'},'Approve training example');
        const source=el('input',{class:'input',placeholder:'Absolute local source checkpoint directory'});
        const srcSha=el('input',{class:'input',placeholder:'Source SHA-256'});
        const baseSha=el('input',{class:'input',placeholder:'Installed GGUF SHA-256'});
        const steps=el('input',{class:'input',type:'number',min:1,max:200,value:30,'aria-label':'Training steps'});
        const hash=el('button',{class:'btn'},'Inspect source / base fingerprints');
        const run=el('button',{class:'btn btn-primary'},'Queue actual local training');
        const out=el('div',{});
        add.onclick=async()=>{if(!(await confirmDialog({title:'Approve this training example?',body:'Confirm the expected answer is verified and you consent to local training on this text. Do not include secrets.',confirmLabel:'Approve'})))return;
          try{await api('/brain/training/examples',{method:'POST',body:{procedure_id:proc.value,input:input.value,target:target.value,split:split.value,group:group.value,consent:true}});await refresh();}catch(e){out.replaceChildren(errorNode(e));}};
        hash.onclick=async()=>{try{const [s,b]=await Promise.all([api('/brain/training/source-fingerprint?path='+encodeURIComponent(source.value)),api('/brain/neural/inspect?model_id='+encodeURIComponent(model.value))]);srcSha.value=s.sha256;baseSha.value=b.base_sha256;}catch(e){out.replaceChildren(errorNode(e));}};
        run.disabled=!data.capability.supported||!proc.options.length;
        run.onclick=async()=>{if(!(await confirmDialog({title:'Start local gradient training?',body:'Confirm source checkpoint matches the installed GGUF. Approved examples and numerical artifacts will temporarily exist in a private local directory while training, then be cleaned up. Training uses a network-denied worker; chat inference may be busy. Do not use sensitive data without disk encryption.',confirmLabel:'Queue training'})))return;
          try{await api('/brain/training/start',{method:'POST',body:{procedure_id:proc.value,model_id:model.value,base_sha256:baseSha.value,source:source.value,source_sha256:srcSha.value,steps:Number(steps.value),prior_adapter_id:replay.value||null,consent:true}});await refresh();}catch(e){out.replaceChildren(errorNode(e));}};
        const reload=el('button',{class:'btn'},'Refresh jobs');reload.onclick=refresh;
        body.replaceChildren(el('p',{class:'muted small'},'Actual local gradient training for verified supported text models. Select a prior validated adapter to replay its approved sources and require independent retention tests. A successful job creates a candidate, not an automatically deployed model.'),el('pre',{class:'json'},JSON.stringify(data.capability,null,2)),proc,input,target,split,group,add,model,replay,source,srcSha,baseSha,steps,hash,run,reload,out);
        for(const e of data.examples){
          const del=el('button',{class:'btn btn-sm'},'Remove example / retire dependent adapters');
          del.onclick=async()=>{if(await confirmDialog({title:'Remove training example?',body:'Dependent adapters are retired. This cannot guarantee erasure from backups or separately exported files.',confirmLabel:'Remove'})){await api('/brain/training/examples/'+e.id,{method:'DELETE'});await refresh();}};
          body.append(el('article',{class:'notice'},el('strong',{},e.split+' · '+e.group_id),el('p',{},e.input),el('p',{},e.target),del));
        }
        for(const j of data.jobs){
          const cancel=el('button',{class:'btn'},'Cancel');cancel.disabled=!['queued','running'].includes(j.state);
          cancel.onclick=async()=>{await api('/brain/training/'+j.id+'/cancel',{method:'POST'});await refresh();};
          body.append(el('article',{class:'notice'},el('strong',{},j.state+' · '+j.model_id),el('pre',{class:'json'},JSON.stringify(j,null,2)),cancel));
        }
      }catch(e){body.replaceChildren(errorNode(e));}
    }await refresh();
  };

  $('#brainExperiments').onclick=async()=>{
    const body=modal('Isolated neural experiments');
    try{
      const [f,p,n,l]=await Promise.all([api('/brain/features'),api('/brain/patches'),api('/brain/neural'),api('/brain/learning')]);
      const proc=el('select',{class:'input','aria-label':'Approved source procedure'},...l.procedures.filter(x=>x.state==='approved').map(x=>el('option',{value:x.id},x.content.slice(0,100))));
      const source=el('input',{class:'input',placeholder:'Local Llama or Qwen2 text safetensors directory'});
      const sha=el('input',{class:'input',placeholder:'Source fingerprint'});
      const hash=el('button',{class:'btn'},'Fingerprint source');
      const layer=el('input',{class:'input',type:'number',min:0,value:0,'aria-label':'Transformer layer'});
      const strength=el('input',{class:'input',type:'number',min:-2,max:2,step:.1,value:1,'aria-label':'Intervention strength'});
      const positive=el('textarea',{class:'input',placeholder:'Positive examples, one per line (at least 2)'});
      const negative=el('textarea',{class:'input',placeholder:'Contrast examples, one per line (at least 2)'});
      const heldout=el('textarea',{class:'input',placeholder:'Distinct held-out prompts, one per line (at least 2)'});
      const run=el('button',{class:'btn btn-primary'},'Measure residual-stream intervention');
      const out=el('div',{});
      const lines=v=>v.value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
      hash.onclick=async()=>{try{sha.value=(await api('/brain/training/source-fingerprint?path='+encodeURIComponent(source.value))).sha256;}catch(e){out.replaceChildren(errorNode(e));}};
      run.disabled=!f.capability.supported||!proc.options.length;
      run.onclick=async()=>{if(!await confirmDialog({title:'Run local feature experiment?',body:'Prompts are temporarily materialized in a private directory. Use nonsecret data only. The original model remains frozen. This can occupy the local inference slot.',confirmLabel:'Run'}))return;
        run.disabled=true;try{const data=await api('/brain/features',{method:'POST',body:{procedure_id:proc.value,source:source.value,source_sha256:sha.value,layer:Number(layer.value),strength:Number(strength.value),positive:lines(positive),negative:lines(negative),heldout:lines(heldout),consent:true}});out.replaceChildren(el('pre',{class:'json'},JSON.stringify(data,null,2)));}catch(e){out.replaceChildren(errorNode(e));}finally{run.disabled=false;}};
      const model=el('select',{class:'input','aria-label':'GGUF base'},...n.models.map(x=>el('option',{value:x.id},x.label)));
      const base=el('input',{class:'input',placeholder:'Base SHA-256'});
      const tensor=el('input',{class:'input',placeholder:'Exact F32/F16 tensor name'});
      const index=el('input',{class:'input',type:'number',min:0,value:0,'aria-label':'Flat parameter index'});
      const delta=el('input',{class:'input',type:'number',step:.001,min:-1,max:1,value:.01,'aria-label':'Parameter delta'});
      const inspect=el('button',{class:'btn'},'Inspect base tensors');
      const patch=el('button',{class:'btn btn-primary'},'Create separate checkpoint');
      const result=el('div',{});
      const list=el('div',{});
      async function refreshPatches(){
        const d=await api('/brain/patches');list.replaceChildren();
        for(const x of d.patches){
          const detail=el('div',{}), prompt=el('textarea',{class:'input',placeholder:'Nonsecret comparison prompt'});
          const evaluate=el('button',{class:'btn'},'Compare original vs patched'),discard=el('button',{class:'btn'},'Discard experimental copy');
          evaluate.disabled=discard.disabled=x.state==='discarded';
          evaluate.onclick=async()=>{evaluate.disabled=true;try{detail.replaceChildren(el('pre',{class:'json'},JSON.stringify(await api('/brain/patches/'+x.id+'/evaluate',{method:'POST',body:{prompt:prompt.value}}),null,2)));}catch(e){detail.replaceChildren(errorNode(e));}finally{evaluate.disabled=false;}};
          discard.onclick=async()=>{if(await confirmDialog({title:'Remove experimental copy?',body:'The original checkpoint is unaffected.',confirmLabel:'Discard'})){try{await api('/brain/patches/'+x.id,{method:'DELETE'});await refreshPatches();}catch(e){detail.replaceChildren(errorNode(e));}}};
          list.append(el('article',{class:'notice'},el('strong',{},x.model_id+' · '+x.state),el('pre',{class:'json'},JSON.stringify(JSON.parse(x.metadata_json),null,2)),x.evaluation_json?el('pre',{class:'json'},x.evaluation_json):null,prompt,evaluate,discard,detail));
        }
      }
      inspect.onclick=async()=>{try{const d=await api('/brain/neural/inspect?model_id='+encodeURIComponent(model.value));base.value=d.base_sha256;result.replaceChildren(el('pre',{class:'json'},JSON.stringify(d.tensors,null,2)));}catch(e){result.replaceChildren(errorNode(e));}};
      patch.disabled=!n.capability.supported||!model.options.length;
      patch.onclick=async()=>{if(!await confirmDialog({title:'Create edited checkpoint copy?',body:'This uses disk space for a full separate GGUF and changes one numeric parameter. It never overwrites or deploys the original.',confirmLabel:'Create copy'}))return;
        patch.disabled=true;try{result.replaceChildren(el('pre',{class:'json'},JSON.stringify(await api('/brain/patches',{method:'POST',body:{model_id:model.value,base_sha256:base.value,tensor:tensor.value,index:Number(index.value),delta:Number(delta.value),consent:true}}),null,2)));await refreshPatches();}catch(e){result.replaceChildren(errorNode(e));}finally{patch.disabled=false;}};
      body.append(el('h3',{},'Contrastive activation steering'),el('p',{class:'muted small'},'Measures a real hidden-state direction and held-out next-token logit changes. It does not establish semantic localization or deploy a new model.'),proc,source,sha,hash,layer,strength,positive,negative,heldout,run,out,
        el('details',{},el('summary',{},'Recorded feature experiments'),el('pre',{class:'json'},JSON.stringify(f.experiments,null,2))),el('h3',{},'Numerical checkpoint editing'),model,inspect,base,tensor,index,delta,patch,result,list);
      await refreshPatches();
    }catch(e){body.replaceChildren(errorNode(e));}
  };
})();




