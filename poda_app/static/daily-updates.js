/* PODA Daily Updates: scheduled local prompts and output history. */
(function(){
  'use strict';
  const {route,el,api,toast,confirmDialog,errorDetail}=window.PODA;
  const md=window.PODAMarkdown;
  const field=(label,node)=>el('label',{class:'field'},el('span',{class:'label'},label),node);
  const input=(name,value='',type='text',extra={})=>el('input',{class:'input',name,type,value,...extra});
  const button=(label,fn,primary=false)=>el('button',{class:primary?'btn btn-primary':'btn btn-sm',type:'button',onclick:fn},label);
  const note=(msg)=>el('p',{class:'small muted'},msg);
  route('daily',async({view,inspector,setTitle,setInspectorTitle})=>{
    setTitle('Daily Automation');setInspectorTitle('Local scheduler');
    document.getElementById('viewCrumb').textContent='Scheduled questions · notifications · history';
    const root=el('div',{class:'screen stack daily-screen'});view.append(root);
    inspector.append(note('Prompts run locally while PODA is running and the Mac is awake. If the Mac sleeps, PODA runs only the latest missed slot when it wakes within 24 hours. Shut down stops all execution.'),
      note('Runs are isolated from chat memory. Explicitly authorized email, calendar, file, and task changes can run unattended; other actions still require approval.'));
    let editing=null,activeActionGroup='Calendar';
    const render=async()=>{
      let data;
      try{data=await api('/daily-updates');}catch(e){root.replaceChildren(note(errorDetail(e).message));return;}
      root.replaceChildren(el('div',{class:'daily-top'},
        el('div',{},el('h2',{},'Daily Automations'),note('Give PODA a question to answer automatically at one or several times every day.')),
        button('Refresh results',render)));
      const columns=el('div',{class:'daily-columns'}),scheduleCol=el('div',{class:'stack'}),historyCol=el('div',{class:'stack'});
      columns.append(scheduleCol,historyCol);root.append(columns);
      const form=el('form',{class:'daily-editor-form'});
      const editor=el('div',{class:'daily-editor-overlay',hidden:true,role:'presentation'});
      const closeEditor=()=>{editor.hidden=true;editing=null;};
      const openEditor=(tab='Schedule')=>{editor.hidden=false;switchTab(tab);};
      editor.addEventListener('click',event=>{if(event.target===editor)closeEditor();});
      const title=input('title','','text',{required:true,maxlength:120,placeholder:'Morning overview'});
      const prompt=el('textarea',{class:'input',rows:5,placeholder:'Example: Review important emails since yesterday, summarize meetings, and tell me what needs attention.'});
      const times=input('times','08:00','text',{required:true,placeholder:'08:00, 17:00'});
      const tz=input('timezone',Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC','text',{required:true});
      const enabled=el('input',{type:'checkbox',checked:true});
      const permissionArea=el('div',{class:'stack-sm'});
      const messagePermissionArea=el('div',{class:'stack-sm'});
      const configuredPermissions=[];
      let permissionCatalog=[],mailAccounts=[],messageConversations=[],messagesStatus=[],catalogError='';
      try {
        const grants=await api('/daily-updates/permissions/catalog');
        permissionCatalog=grants.permissions||[];
        mailAccounts=grants.mail_accounts||[];
        messageConversations=grants.messaging_conversations||[];
        messagesStatus=grants.messaging_status||[];
      } catch(e) { catalogError=errorDetail(e).message; }
      const selectedAccounts=new Set();
      const mailAccountArea=el('div',{class:'stack-sm'});
      const renderMailAccounts=()=>{
        mailAccountArea.replaceChildren(note('Select any combination of already-connected inboxes for this automation. Each outgoing email still needs its own approved sending permission.'));
        for(const account of mailAccounts){
          const box=el('input',{type:'checkbox',checked:selectedAccounts.has(account.id)});
          box.onchange=()=>{if(box.checked)selectedAccounts.add(account.id);else selectedAccounts.delete(account.id);redrawPermissions();};
          mailAccountArea.append(el('label',{class:'check'},box,account.account_name+' · '+account.address_masked));
        }
        if(!mailAccounts.length)mailAccountArea.append(el('a',{class:'btn text-link',href:'#/mail'},'Connect a mail account'));
      };
      const groupForTool=tool=>tool.startsWith('notion_calendar_')?'Calendar':tool.startsWith('mail_')?'Mail':tool.startsWith('fs_')||tool.startsWith('run_')?'Files':'Projects';
      const redrawPermissions=()=>{
        permissionArea.replaceChildren(note('Authorize only the specific changes this automation needs. Reading an already-connected inbox or calendar requires no additional unattended write permission.'));
        messagePermissionArea.replaceChildren(note('Choose one conversation that already has Send permission in Messages. PODA sends the completed summary, not every intermediate step.'));
        if(catalogError){
          const warning=el('div',{class:'notice notice-warn'},'Could not load automation permissions: '+catalogError+'. Check Messages connection and reopen this editor.');
          permissionArea.append(warning.cloneNode(true));
          messagePermissionArea.append(warning);
        }
        for(const entry of permissionCatalog){
          if(entry.tool==='messages_send'){
            const grant=configuredPermissions.find(p=>p.tool==='messages_send');
            const enabledGrant=el('input',{type:'checkbox',checked:!!grant});
            if(grant && !messageConversations.some(c=>c.provider===grant.scope.provider && c.id===grant.scope.conversation_id)){
              const status=messagesStatus.find(c=>c.provider===grant.scope.provider);
              messageConversations.push({provider:grant.scope.provider,id:grant.scope.conversation_id,
                name:'Saved automation recipient',writable:!!status?.writable});
            }
            const choice=el('select',{class:'input','aria-label':'Daily update message destination'},el('option',{value:''},'Choose a conversation'));
            for(const [index,c] of messageConversations.entries()){
              const option=el('option',{value:String(index),disabled:!c.writable},`${c.provider==='apple'?'Apple Messages':'GroupMe'} · ${c.name}${c.writable?'':' (enable Send in Messages)'}`);
              choice.append(option);
              if(grant?.scope?.provider===c.provider && grant?.scope?.conversation_id===c.id)choice.value=String(index);
            }
            const syncMessage=()=>{
              const index=configuredPermissions.findIndex(g=>g.tool==='messages_send');
              if(index>=0)configuredPermissions.splice(index,1);
              if(enabledGrant.checked){
                const c=choice.value===''?null:messageConversations[Number(choice.value)];
                configuredPermissions.push({tool:'messages_send',scope:{provider:c?.provider||'',conversation_id:c?.id||''}});
              }
            };
            enabledGrant.onchange=syncMessage;choice.onchange=syncMessage;
            const searchProvider=el('select',{class:'input','aria-label':'Search provider'},
              ...messagesStatus.filter(s=>s.all_chats && s.writable).map(s=>el('option',{value:s.provider},s.provider==='apple'?'Apple Messages':'GroupMe')));
            const search=el('input',{class:'input',placeholder:'Search connected conversations (2+ letters)','aria-label':'Search permitted conversations'});
            const matches=el('div',{class:'daily-message-matches'});
            let searchTimer;
            search.oninput=()=>{
              clearTimeout(searchTimer);matches.replaceChildren();
              if(search.value.trim().length<2||!searchProvider.value)return;
              searchTimer=setTimeout(async()=>{
                try{
                  const provider=searchProvider.value;
                  const results=await api('/messaging/'+encodeURIComponent(provider)+'/conversations?query='+
                    encodeURIComponent(search.value.trim())+'&limit=25');
                  matches.replaceChildren(...(results.conversations||[]).map(row=>
                    button('Choose · '+row.name,()=>{
                      let index=messageConversations.findIndex(c=>c.provider===provider&&c.id===row.id);
                      if(index<0){index=messageConversations.push({...row,provider,writable:true})-1;
                        choice.append(el('option',{value:String(index)},(provider==='apple'?'Apple Messages':'GroupMe')+' · '+row.name));}
                      choice.value=String(index);enabledGrant.checked=true;syncMessage();matches.replaceChildren();
                    })));
                  if(!results.conversations?.length)matches.append(note('No conversations found. Check Messages access and the search text.'));
                }catch(err){matches.replaceChildren(el('p',{class:'small muted'},errorDetail(err).message));}
              },280);
            };
            const searchArea=messagesStatus.some(s=>s.all_chats&&s.writable)
              ?el('div',{class:'daily-message-search'},note('Your Messages permission allows all conversations. Search to select a specific alert recipient.'),searchProvider,search,matches)
              :null;
            messagePermissionArea.append(el('div',{class:'stack-sm'},el('strong',{},entry.label),
              el('label',{class:'check'},enabledGrant,'Send the completed update'),choice,searchArea,
              note('Each completed run sends its response to this conversation. Participants and the provider can see it; long updates may be shortened. Set up conversation sending in Messages first.'),
              !entry.available?note(entry.reason):null));
            if(!messageConversations.some(c=>c.writable) && !messagesStatus.some(s=>s.all_chats&&s.writable)){
              messagePermissionArea.append(el('div',{class:'notice notice-warn'},'No writable conversations are selected. Open Messages → Apple Messages or GroupMe → enable Send for a conversation, then reopen the editor.'));
            }
            continue;
          }
          const isMail=entry.tool.startsWith('mail_');
          const grants=configuredPermissions.filter(p=>p.tool===entry.tool);
          const section=el('div',{class:'stack-sm'},el('strong',{},entry.label));
          section.dataset.group=groupForTool(entry.tool);
          const allowedAccounts=isMail?mailAccounts.filter(a=>selectedAccounts.has(a.id)):[null];
          if(isMail && !allowedAccounts.length){section.append(note('Select an inbox above first.'));permissionArea.append(section);continue;}
          for(const account of allowedAccounts){
            const grant=grants.find(g=>!account||g.scope.account_id===account.id);
            const scoped={};
            const header=el('label',{class:'check'});
            const enabledGrant=el('input',{type:'checkbox',checked:!!grant,disabled:!entry.available && !grant});
            header.append(enabledGrant,account?account.account_name+' · '+account.address_masked:'Allow this action');
            const block=el('div',{class:'stack-sm'},header);
            for(const f of entry.fields||[]){
              if(f.name==='account_id')continue;
              let ctl;
              if(f.name==='action'){
                ctl=el('select',{class:'input'},...['mark_read','mark_unread','flag','unflag','archive'].map(v=>el('option',{value:v},v.replace('_',' '))));
                ctl.value=grant?.scope?.[f.name]||'mark_read';
              }else ctl=input(f.name,grant?.scope?.[f.name]||'','text',{placeholder:f.label});
              scoped[f.name]=ctl;
              block.append(field(f.label,ctl));
            }
            const sync=()=>{
              const index=configuredPermissions.findIndex(g=>g.tool===entry.tool && (!account||g.scope.account_id===account.id));
              if(index>=0)configuredPermissions.splice(index,1);
              if(enabledGrant.checked)configuredPermissions.push({tool:entry.tool,scope:{
                ...(account?{account_id:account.id}:{}),
                ...Object.fromEntries(Object.entries(scoped).map(([k,v])=>[k,v.value]))
              }});
            };
            enabledGrant.onchange=sync;
            for(const ctl of Object.values(scoped)){ctl.onchange=sync;ctl.oninput=sync;}
            section.append(block);
          }
          if(!entry.available)section.append(note(entry.reason));
          permissionArea.append(section);
        }
        const actionTabs=el('div',{class:'daily-action-tabs',role:'tablist','aria-label':'Unattended action categories'});
        const setActionGroup=group=>{
          activeActionGroup=group;
          for(const section of permissionArea.querySelectorAll('[data-group]'))section.hidden=section.dataset.group!==group;
          for(const tab of actionTabs.querySelectorAll('[data-category]'))
            tab.setAttribute('aria-selected',String(tab.dataset.category===group));
        };
        for(const [group,title] of [['Calendar','Calendar'],['Mail','Mail changes'],['Files','Files & code'],['Projects','Projects']]){
          actionTabs.append(el('button',{type:'button',class:'daily-editor-tab',role:'tab',
            'data-category':group,onclick:()=>setActionGroup(group)},title));
        }
        permissionArea.prepend(actionTabs);
        setActionGroup(activeActionGroup);
      };
      renderMailAccounts();
      redrawPermissions();

      const save=el('button',{class:'btn btn-primary',type:'submit'},'Save automation');
      const cancel=button('Cancel',closeEditor);
      const templates={
        morning:{title:'Morning briefing',prompt:'Review unread emails received in the last 24 hours from the selected connected accounts. Read today’s calendar, deadlines and tracked project tasks. Summarize commitments, urgent messages and practical focus blocks; distinguish verified facts and suggested priorities. Do not send, archive or modify anything.'},
        newsletters:{title:'Newsletter review',prompt:'Inspect the selected inboxes for recent newsletters. Group candidates by sender and list exact subject lines and dates. Recommend which ones to archive, but do not archive or modify any message until explicitly approved.'},
        meeting:{title:'Meeting preparation',prompt:'Inspect the selected calendar for meetings in the next two hours. For each meeting, retrieve relevant correspondence from the selected accounts and associated project tasks. Prepare a concise brief with agenda, recent decisions, open questions and preparation actions. If there are no meetings, say so. Do not send invitations or emails.'}
      };
      const template=el('select',{class:'input'},el('option',{value:''},'Start from a blank prompt'),el('option',{value:'morning'},'Morning briefing'),el('option',{value:'newsletters'},'Newsletter review'),el('option',{value:'meeting'},'Meeting preparation'));
      const applyTemplate=el('button',{type:'button',class:'btn btn-sm',onclick:async()=>{
        const selected=templates[template.value];if(!selected)return;
        if(prompt.value.trim()&&!(await confirmDialog({title:'Replace the current prompt?',body:'This inserts the reusable workflow instructions. Your selected inboxes, permissions and times are unchanged.'})))return;
        title.value=selected.title;prompt.value=selected.prompt;
      }},'Use template');
      const scheduleFields=el('section',{class:'daily-editor-panel'},
        el('div',{class:'row'},template,applyTemplate),
        field('Name',title),field('Automation prompt',prompt),
        field('Run times (24-hour, comma-separated)',times),field('Time zone',tz),
        el('label',{class:'check'},enabled,'Active'));
      const inboxFields=el('section',{class:'daily-editor-panel'},
        note('Select the accounts PODA should inspect. Use multiple selections for multi-inbox briefings.'),
        mailAccountArea);
      const alertsFields=el('section',{class:'daily-editor-panel'},messagePermissionArea);
      const actionFields=el('section',{class:'daily-editor-panel'},permissionArea);
      const tabs=[
        ['Schedule',scheduleFields,'Prompt and run times'],
        ['Inboxes',inboxFields,'Accounts to inspect'],
        ['Alerts',alertsFields,'Text delivery'],
        ['Actions',actionFields,'Unattended write access']
      ];
      const tabbar=el('div',{class:'daily-editor-tabs',role:'tablist','aria-label':'Automation settings'});
      const panels=el('div',{class:'daily-editor-content'});
      function switchTab(name){
        for(const [title,panel] of tabs){
          panel.hidden=title!==name;
          const tab=tabbar.querySelector('[data-tab="'+title+'"]');
          if(tab)tab.setAttribute('aria-selected',String(title===name));
        }
      }
      for(const [name,panel,description] of tabs){
        const tab=el('button',{type:'button',class:'daily-editor-tab',role:'tab','data-tab':name,
          'aria-selected':'false',onclick:()=>switchTab(name)},name,el('small',{},description));
        tabbar.append(tab);panels.append(panel);
      }
      const header=el('div',{class:'daily-editor-header'},
        el('div',{},el('h2',{},'Automation settings'),note('Edit one category at a time without scrolling through unrelated permissions.')),
        button('Close',closeEditor));
      form.append(tabbar,panels,el('div',{class:'daily-editor-footer'},cancel,save));
      editor.append(el('div',{class:'daily-editor-dialog',role:'dialog','aria-modal':'true','aria-label':'Automation settings'},header,form));
      root.append(editor);
      switchTab('Schedule');
      scheduleCol.append(el('div',{class:'card daily-create'},
        el('div',{},el('h3',{},'Scheduled prompts'),note('Automations run with your saved instructions and explicitly approved access.')),
        button('New automation',()=>{
          editing=null;title.value='';prompt.value='';times.value='08:00';
          tz.value=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';enabled.checked=true;
          selectedAccounts.clear();configuredPermissions.splice(0);
          renderMailAccounts();redrawPermissions();save.textContent='Save automation';openEditor();
        },true)));
      form.onsubmit=async e=>{
        e.preventDefault();save.disabled=true;
        const messageGrant=configuredPermissions.find(g=>g.tool==='messages_send');
        if(messageGrant && !(await confirmDialog({title:'Send daily updates by message?',body:'Every completed run will send its update to the selected conversation. Everyone in that conversation and the provider can see its contents.',confirmLabel:'Save automation'}))){save.disabled=false;return;}
        if(messageGrant && (!messageGrant.scope.conversation_id ||
            !messageConversations.some(c=>c.provider===messageGrant.scope.provider &&
                c.id===messageGrant.scope.conversation_id && c.writable))){
          toast('Choose a recipient with Send permission in Alerts.','warn');switchTab('Alerts');save.disabled=false;return;
        }
        const payload={title:title.value,prompt:prompt.value,times:times.value.split(',').map(x=>x.trim()).filter(Boolean),
                       timezone:tz.value.trim(),enabled:enabled.checked,
                       permissions:configuredPermissions,mail_account_ids:Array.from(selectedAccounts)};
        try{
          await api(editing?'/daily-updates/'+encodeURIComponent(editing):'/daily-updates',
            {method:editing?'PUT':'POST',body:payload});
          editing=null;editor.hidden=true;toast('Daily prompt saved locally','ok');await render();
        }catch(err){toast(errorDetail(err).message,'danger');}finally{save.disabled=false;}
      };
      const schedules=el('section',{class:'card stack'},el('h3',{},'Your schedules'));
      if(!data.schedules?.length)schedules.append(note('No daily prompts yet. Create one to start.'));
      for(const s of data.schedules||[]){
        schedules.append(el('div',{class:'daily-entry'},
          el('div',{},el('strong',{},s.title),note(s.times.join(' · ')+' · '+s.timezone),
            note(s.enabled?'Enabled':'Paused'),note(s.prompt.slice(0,190))),
          el('div',{class:'row'},
            button('Run now',async()=>{
              try{
                await api('/daily-updates/'+encodeURIComponent(s.id)+'/run',{method:'POST'});
                toast('Daily prompt started; refresh for its result','ok');await render();
              }catch(err){toast(errorDetail(err).message,'danger');}
            }),
            button('Edit',()=>{
              editing=s.id;title.value=s.title;prompt.value=s.prompt;times.value=s.times.join(', ');
              tz.value=s.timezone;enabled.checked=s.enabled;selectedAccounts.clear();for(const id of (s.mail_account_ids|| (s.mail_account_id?[s.mail_account_id]:[]))) selectedAccounts.add(id);
              renderMailAccounts();
              configuredPermissions.splice(0,configuredPermissions.length,...(JSON.parse(s.permissions_json||'[]')));
              redrawPermissions();save.textContent='Save changes';openEditor('Schedule');title.focus();
            }),
            button(s.enabled?'Pause':'Resume',async()=>{
              try{
                await api('/daily-updates/'+encodeURIComponent(s.id),{method:'PUT',
                  body:{title:s.title,prompt:s.prompt,times:s.times,timezone:s.timezone,enabled:!s.enabled,permissions:JSON.parse(s.permissions_json||'[]'),mail_account_ids:s.mail_account_ids|| (s.mail_account_id?[s.mail_account_id]:[])}});
                render();
              }catch(err){toast(errorDetail(err).message,'danger');}
            }),
            button('Remove',async()=>{
              if(!(await confirmDialog({title:'Delete scheduled prompt?',body:'Existing result history is retained.',confirmLabel:'Delete'})))return;
              try{await api('/daily-updates/'+encodeURIComponent(s.id),{method:'DELETE'});render();}
              catch(err){toast(errorDetail(err).message,'danger');}
            }))));
      }
      scheduleCol.append(schedules);
      const history=el('section',{class:'card stack'},el('div',{class:'row-between'},
        el('h3',{},'Completed updates'),button('Refresh',render)));
      if(!data.runs?.length)history.append(note('Your scheduled responses will appear here.'));
      for(const r of (data.runs||[]).slice(0,60)){
        const details=el('details',{class:'daily-result'},el('summary',{},
          el('span',{},r.title||'Daily update'),el('span',{class:'chip'},r.status),
          el('span',{class:'small muted'},new Date(r.scheduled_for).toLocaleString())));
        if(r.status==='running')details.querySelector('summary').append(el('span',{class:'small muted'},
          (r.phase||'Starting').replace(/_/g,' ')+' · '+
          Math.max(0,Math.floor((Date.now()-new Date(r.started_at||r.scheduled_for).getTime())/1000))+'s elapsed'));
        else if(r.started_at&&r.finished_at)details.querySelector('summary').append(el('span',{class:'small muted'},
          Math.max(0,Math.round((new Date(r.finished_at)-new Date(r.started_at))/1000))+'s runtime'));
        details.append(el('div',{class:'daily-result-body'},r.response?
          el('div',{class:'markdown'},el('div',{html:md.render(r.response)})):
          r.error?el('div',{class:'stack-sm'},note('The run could not finish.'),el('pre',{class:'json dev-only'},r.error)):note('Still processing…'),
          r.message_delivery_status && r.message_delivery_status!=='not_requested'?note('Message delivery: '+r.message_delivery_status+(r.message_delivery_detail?' · '+r.message_delivery_detail:'')):null,
          el('p',{class:'small muted dev-only'},r.notified?'Desktop notification requested':'Notification not confirmed')));
        if(r.recovery_count)details.querySelector('summary').append(el('span',{class:'small muted'},'Recovery '+r.recovery_count));
        const savedSchedule=(data.schedules||[]).find(s=>s.id===r.prompt_id);
        if(['failed','interrupted'].includes(r.status)&&savedSchedule?.enabled&&
            r.schedule_revision&&r.schedule_revision===savedSchedule.updated_at){
          details.append(el('div',{class:'daily-result-body stack-sm'},
            note('Resume this same run. Completed writes are not repeated; uncertain writes and message sends require review.'),
            button('Resume safely',async()=>{try{
              await api('/daily-updates/runs/'+encodeURIComponent(r.id)+'/resume',{method:'POST'});
              toast('Recovery started','ok');await render();
            }catch(err){toast(errorDetail(err).message,'danger');}})));
        }
        if(r.error&&r.response)details.append(el('div',{class:'daily-result-body'},note(r.error)));
        history.append(details);
      }
      historyCol.append(history);
      if((data.runs||[]).some(r=>['queued','running'].includes(r.status))){
        setTimeout(()=>{if(root.isConnected && editor.hidden)render();},4000);
      }
    };
    await render();
  });
})();
