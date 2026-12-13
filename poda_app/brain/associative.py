"""Bounded typed walk over indexed canonical records, not a second store."""
from .graph import activate
from datetime import datetime,timezone
VERSION="single-brain-association-walk-v1"
NEGATIVE={"inhibits","contradicts","corrects","supersedes"}
POLICY={"next":.6,"has_experience":1.,"evidenced_by":1.,"member_of":.42,"checkpoint":.8,"subject":.85,"object":.85,"trained_for":.5,"continues":.8,"subregion":.55,"reply_to":.85,"branched_from":.7}

def install(db):
    for stmt in (
        "CREATE INDEX IF NOT EXISTS brain_objective_event_reverse ON brain_objective_events(event_id,objective_id)",
        "CREATE INDEX IF NOT EXISTS brain_memory_source ON memory_nodes(source_message_id)",
        "CREATE INDEX IF NOT EXISTS brain_memory_link_target ON memory_links(target_id)",
        "CREATE INDEX IF NOT EXISTS brain_fact_memory ON knowledge_facts(memory_id)",
        "CREATE INDEX IF NOT EXISTS brain_adapter_procedure ON brain_adapters(procedure_id)",
        "CREATE INDEX IF NOT EXISTS brain_region_member_strength ON brain_region_members(region_id,membership DESC,node_id)",
        "CREATE INDEX IF NOT EXISTS brain_event_date ON brain_events(julianday(occurred_at))",
    ):db.execute(stmt)
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

def installed(db):
    return bool(db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(VERSION,)).fetchone())

def _has(db,*names):
    return all(db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(name,)).fetchone() for name in names)

def adjacent(db,node):
    kind,_,key=node.partition(":")
    result=[]
    def add(sql,args,src,dst,rel,weight=1.):
        for row in db.execute(sql,args):
            a=src(row);b=dst(row)
            if a and b and a!=b:result.append((a,b,rel(row) if callable(rel) else rel,weight(row) if callable(weight) else weight))
    fixed=lambda r:node
    if kind=="event":
        add("SELECT previous_event_id FROM brain_events WHERE id=? AND state!='deleted'",(key,),lambda r:"event:"+r[0] if r[0] else None,fixed,"NEXT")
        add("SELECT id FROM brain_events WHERE previous_event_id=? AND state!='deleted' LIMIT 8",(key,),fixed,lambda r:"event:"+r[0],"NEXT")
        if _has(db,"brain_event_relations"):
            add("SELECT child_id,parent_id,kind FROM brain_event_relations WHERE child_id=? OR parent_id=? LIMIT 24",(key,key),lambda r:"event:"+r[0],lambda r:"event:"+r[1],lambda r:r[2])
        add("SELECT id FROM memory_nodes WHERE source_message_id=? OR response_message_id=? LIMIT 12",(key,key),lambda r:"memory:"+r[0],fixed,"EVIDENCED_BY")
        add("SELECT objective_id FROM brain_objective_events WHERE event_id=? LIMIT 12",(key,),lambda r:"objective:"+r[0],fixed,"HAS_EXPERIENCE")
        add("SELECT id FROM brain_procedures WHERE id=? AND state='approved'",(key,),lambda r:"procedure:"+r[0],fixed,"EVIDENCED_BY")
        add("SELECT receipt_id FROM brain_operation_sources WHERE event_id=?",(key,),fixed,lambda r:"receipt:"+r[0],"EVIDENCED_BY")
    elif kind=="memory":
        add("SELECT source_id,target_id,relation,strength FROM memory_links WHERE source_id=? OR target_id=? LIMIT 48",(key,key),lambda r:"memory:"+r[0],lambda r:"memory:"+r[1],lambda r:r[2],lambda r:r[3] or 0.)
        for col in ("source_message_id","response_message_id"):
            add("SELECT "+col+" FROM memory_nodes WHERE id=?",(key,),fixed,lambda r:"event:"+r[0] if r[0] else None,"EVIDENCED_BY")
        add("SELECT id FROM current_knowledge_facts WHERE memory_id=? LIMIT 24",(key,),lambda r:"fact:"+r[0],fixed,"EVIDENCED_BY")
    elif kind=="objective":
        add("SELECT event_id FROM brain_objective_events WHERE objective_id=? ORDER BY rowid DESC LIMIT 32",(key,),fixed,lambda r:"event:"+r[0],"HAS_EXPERIENCE")
        add("SELECT proposal_id FROM brain_objective_checkpoints WHERE objective_id=? ORDER BY rowid DESC LIMIT 12",(key,),fixed,lambda r:"proposal:"+r[0],"CHECKPOINT")
        add("SELECT receipt_id FROM brain_objective_receipts WHERE objective_id=? ORDER BY rowid DESC LIMIT 16",(key,),fixed,lambda r:"receipt:"+r[0],"EVIDENCED_BY")
        if _has(db,"brain_objective_requirements"):
            add("SELECT requires_id FROM brain_objective_requirements WHERE objective_id=? LIMIT 16",(key,),fixed,lambda r:"objective:"+r[0],"REQUIRES")
            add("SELECT objective_id FROM brain_objective_requirements WHERE requires_id=? LIMIT 16",(key,),lambda r:"objective:"+r[0],fixed,"REQUIRES")
    elif kind=="procedure":
        add("SELECT id FROM brain_procedures WHERE id=? AND state='approved'",(key,),fixed,lambda r:"event:"+r[0],"EVIDENCED_BY")
        add("SELECT supersedes FROM brain_procedures WHERE id=? AND supersedes IS NOT NULL",(key,),fixed,lambda r:"procedure:"+r[0],"SUPERSEDES")
        add("SELECT id FROM brain_adapters WHERE procedure_id=? AND state='deployed' LIMIT 8",(key,),lambda r:"adapter:"+r[0],fixed,"TRAINED_FOR")
        if _has(db,"brain_training_jobs","brain_training_lineage","brain_training_examples"):
            add("""SELECT DISTINCT j.adapter_id FROM brain_training_examples e
                JOIN brain_training_lineage l ON l.example_id=e.id JOIN brain_training_jobs j ON j.id=l.job_id
                JOIN brain_adapters a ON a.id=j.adapter_id WHERE e.procedure_id=? AND j.state='succeeded' AND a.state='deployed'
                ORDER BY j.adapter_id LIMIT 8""",(key,),lambda r:"adapter:"+r[0],fixed,"TRAINED_FOR")
    elif kind=="adapter":
        add("SELECT procedure_id FROM brain_adapters WHERE id=? AND state='deployed' AND procedure_id IS NOT NULL",(key,),fixed,lambda r:"procedure:"+r[0],"TRAINED_FOR")
        if _has(db,"brain_training_jobs","brain_training_lineage","brain_training_examples"):
            add("""SELECT DISTINCT e.procedure_id FROM brain_training_jobs j JOIN brain_training_lineage l ON l.job_id=j.id
                JOIN brain_training_examples e ON e.id=l.example_id WHERE j.adapter_id=? AND j.state='succeeded'
                ORDER BY e.procedure_id LIMIT 16""",(key,),fixed,lambda r:"procedure:"+r[0],"TRAINED_FOR")
    elif kind=="region":
        add("SELECT node_id,membership FROM brain_region_members WHERE region_id=? ORDER BY membership DESC,node_id LIMIT 36",(key,),lambda r:r[0],fixed,"MEMBER_OF",lambda r:r[1])
        add("SELECT parent_id FROM brain_regions WHERE id=? AND parent_id IS NOT NULL",(key,),fixed,lambda r:"region:"+r[0],"SUBREGION")
        add("SELECT id FROM brain_regions WHERE parent_id=? ORDER BY id LIMIT 16",(key,),lambda r:"region:"+r[0],fixed,"SUBREGION")
    elif kind=="entity":
        add("SELECT id FROM current_knowledge_facts WHERE subject_id=? OR object_id=? LIMIT 32",(key,key),lambda r:"fact:"+r[0],fixed,"ABOUT")
    elif kind=="fact":
        row=db.execute("SELECT memory_id,subject_id,object_id FROM current_knowledge_facts WHERE id=?",(key,)).fetchone()
        if row:result.extend([(node,"memory:"+row[0],"EVIDENCED_BY",1.),(node,"entity:"+row[1],"SUBJECT",.8),(node,"entity:"+row[2],"OBJECT",.8)])
    elif kind=="receipt":
        add("SELECT objective_id FROM brain_objective_receipts WHERE receipt_id=?",(key,),lambda r:"objective:"+r[0],fixed,"EVIDENCED_BY")
        add("SELECT event_id FROM brain_operation_sources WHERE receipt_id=?",(key,),lambda r:"event:"+r[0],fixed,"EVIDENCED_BY")
    elif kind=="proposal":
        add("SELECT objective_id FROM brain_objective_checkpoints WHERE proposal_id=?",(key,),lambda r:"objective:"+r[0],fixed,"CHECKPOINT")
    if kind in {"memory","event"}:
        add("SELECT region_id,membership FROM brain_region_members WHERE node_id=? LIMIT 6",(node,),fixed,lambda r:"region:"+r[0],"MEMBER_OF",lambda r:r[1])
    return result

def allowed(db,node,session_id,global_history,excluded):
    kind,_,key=node.partition(":")
    if node in excluded:return False
    if kind=="event":
        row=db.execute("SELECT stream_id,state FROM brain_events WHERE id=?",(key,)).fetchone()
        return bool(row and row[1]!="deleted" and (global_history or row[0]=="session:"+(session_id or "")))
    if kind in {"objective","receipt","proposal"}:
        table={"objective":"brain_objectives","receipt":"action_receipts","proposal":"agent_proposals"}[kind]
        row=db.execute("SELECT session_id FROM "+table+" WHERE id=?",(key,)).fetchone()
        return bool(row and (global_history or row[0]==session_id))
    if kind=="memory":
        if _has(db,"brain_inhibited_memory") and db.execute("SELECT 1 FROM brain_inhibited_memory WHERE memory_id=?",(key,)).fetchone():return False
        return bool(db.execute("""SELECT 1 FROM memory_nodes n LEFT JOIN poda_memory_feedback f ON f.poda_node_id=n.id
           WHERE n.id=? AND n.node_type IN ('memory','surface') AND n.superseded_by IS NULL AND n.valid_until IS NULL
           AND COALESCE(f.assessment,'') NOT IN ('incorrect','outdated')""",(key,)).fetchone())
    if kind=="procedure":
        from . import learning
        return learning.approved(db,key) is not None
    if kind=="fact":return bool(db.execute("SELECT 1 FROM current_knowledge_facts WHERE id=?",(key,)).fetchone())
    if kind=="adapter":return bool(db.execute("SELECT 1 FROM brain_adapters WHERE id=? AND state='deployed'",(key,)).fetchone())
    if kind=="region":return bool(db.execute("SELECT 1 FROM brain_regions WHERE id=? AND anchor_id!=''",(key,)).fetchone())
    return kind=="entity"

def walk(db,seeds,session_id=None,global_history=False,excluded=(),max_nodes=128,hops=3):
    max_nodes=max(1,min(192,max_nodes))
    permitted={}
    def can(n):
        if n not in permitted:permitted[n]=allowed(db,n,session_id,global_history,excluded)
        return permitted[n]
    roots={k:v for k,v in sorted(seeds.items(),key=lambda x:(-x[1],x[0]))[:32] if v>0 and can(k)}
    known=set(roots);frontier=list(roots);adj={};negative=set()
    for _ in range(min(4,hops)):
        new=[]
        for n in frontier:
            for a,b,kind,w in adjacent(db,n):
                if not can(a) or not can(b):continue
                w=max(0.,min(1.,float(w or 0)))
                if not w:continue
                rel=kind.casefold()
                if rel in NEGATIVE:
                    negative.add((a,b,w,rel));continue
                for item in (a,b):
                    if item not in known and len(known)<max_nodes:known.add(item);new.append(item)
                if a in known and b in known:
                    w*=POLICY.get(rel,.7)
                    adj.setdefault(a,{})[b]=max(w,adj.get(a,{}).get(b,0.))
                    adj.setdefault(b,{})[a]=max(.75*w,adj.get(b,{}).get(a,0.))
        frontier=new
        if not frontier:break
    scores=activate(roots,{n:sorted(a.items(),key=lambda x:(-x[1],x[0])) for n,a in adj.items()},hops=min(4,hops),max_nodes=max_nodes)
    suppression={}
    for a,b,w,rel in negative:
        if a not in scores or b not in scores:continue
        penalty=w*(1. if rel in {"corrects","supersedes"} else min(.85,scores[a]/max(scores[b],1e-9)))
        suppression[b]=max(suppression.get(b,0.),penalty)
    return {"scores":{n:s*(1-suppression.get(n,0.)) for n,s in scores.items() if s*(1-suppression.get(n,0.))>0},"suppression":suppression}

def seeds_for(db,query,event_scores):
    seeds={"event:"+k:v for k,v in event_scores.items()}
    from ..memory import knowledge
    for i,key in enumerate(knowledge._seeds(db,query)):seeds["entity:"+key]=.75/(1+i*.2)
    from . import learning
    for i,p in enumerate(learning.relevant(db,query)):seeds["procedure:"+p["id"]]=.5/(1+i*.2)
    return seeds
