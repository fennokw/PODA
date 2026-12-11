"""Canonical graph projection over all source-backed Brain types."""
from datetime import datetime,timezone
VERSION="single-brain-topology-v1"

def install(db):
    if db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(VERSION,)).fetchone():return False
    for name in ("brain_node_view","brain_edge_view"):db.execute("DROP VIEW IF EXISTS "+name)
    db.execute("""CREATE VIEW brain_node_view AS
        SELECT 'event:'||id AS node_id,'experience' AS kind,role AS label,occurred_at AS created_at,
          CASE WHEN role='user' THEN 'user_statement' WHEN role LIKE 'tool_%' THEN 'receipt' ELSE 'assistant_output' END AS trust FROM brain_events WHERE state!='deleted'
        UNION ALL SELECT 'memory:'||id,CASE WHEN node_type IN ('root','domain','surface') THEN 'region' ELSE 'knowledge' END,title,created_at,'legacy_memory' FROM memory_nodes
        UNION ALL SELECT 'objective:'||id,'objective',state,updated_at,'user_goal' FROM brain_objectives
        UNION ALL SELECT 'proposal:'||id,'objective_checkpoint',status,created_at,'proposal' FROM agent_proposals
        UNION ALL SELECT 'receipt:'||id,'observation',tool,started_at,outcome FROM action_receipts
        UNION ALL SELECT 'procedure:'||id,'procedure',state,updated_at,state FROM brain_procedures
        UNION ALL SELECT 'region:'||id,'semantic_region',label,updated_at,'derived' FROM brain_regions
        UNION ALL SELECT 'fact:'||id,'fact',predicate,NULL,'source_backed' FROM current_knowledge_facts
        UNION ALL SELECT 'entity:'||id,'entity',name_key,NULL,'derived' FROM knowledge_entities
        UNION ALL SELECT 'adapter:'||id,'adapter',model_id,created_at,state FROM brain_adapters
        UNION ALL SELECT 'feature:'||id,'feature_experiment','Residual direction',created_at,'experimental' FROM brain_feature_experiments
    """)
    db.execute("""CREATE VIEW brain_edge_view AS
       SELECT 'event:'||previous_event_id AS src,'event:'||id AS dst,'NEXT' AS kind,1.0 AS weight FROM brain_events WHERE previous_event_id IS NOT NULL AND state!='deleted'
       UNION ALL SELECT 'memory:'||source_id,'memory:'||target_id,relation,COALESCE(strength,.5) FROM memory_links
       UNION ALL SELECT 'memory:'||id,'event:'||source_message_id,'EVIDENCED_BY',1.0 FROM memory_nodes WHERE source_message_id IS NOT NULL
       UNION ALL SELECT 'memory:'||id,'event:'||response_message_id,'EVIDENCED_BY',1.0 FROM memory_nodes WHERE response_message_id IS NOT NULL
       UNION ALL SELECT 'objective:'||objective_id,'event:'||event_id,'HAS_EXPERIENCE',1.0 FROM brain_objective_events
       UNION ALL SELECT 'objective:'||objective_id,'proposal:'||proposal_id,'CHECKPOINT',1.0 FROM brain_objective_checkpoints
       UNION ALL SELECT 'objective:'||objective_id,'receipt:'||receipt_id,'EVIDENCED_BY',1.0 FROM brain_objective_receipts
       UNION ALL SELECT 'proposal:'||id,'proposal:'||json_extract(plan_json,'$.continuation_of'),'CONTINUES',1.0 FROM agent_proposals WHERE json_valid(plan_json) AND json_extract(plan_json,'$.continuation_of') IS NOT NULL
       UNION ALL SELECT 'proposal:'||p.id,'receipt:'||r.value,'EVIDENCED_BY',1.0 FROM agent_proposals p JOIN json_each(CASE WHEN json_valid(p.receipt_ids_json) THEN p.receipt_ids_json ELSE '[]' END) r
       UNION ALL SELECT 'event:'||event_id,'receipt:'||receipt_id,'EVIDENCED_BY',1.0 FROM brain_operation_sources
       UNION ALL SELECT 'procedure:'||id,'event:'||id,'EVIDENCED_BY',1.0 FROM brain_procedures
       UNION ALL SELECT 'procedure:'||id,'procedure:'||supersedes,'SUPERSEDES',1.0 FROM brain_procedures WHERE supersedes IS NOT NULL
       UNION ALL SELECT node_id,'region:'||region_id,'MEMBER_OF',membership FROM brain_region_members
       UNION ALL SELECT 'region:'||id,'region:'||parent_id,'SUBREGION',.7 FROM brain_regions WHERE parent_id IS NOT NULL
       UNION ALL SELECT 'fact:'||id,'memory:'||memory_id,'EVIDENCED_BY',1.0 FROM current_knowledge_facts
       UNION ALL SELECT 'fact:'||id,'entity:'||subject_id,'SUBJECT',.8 FROM current_knowledge_facts
       UNION ALL SELECT 'fact:'||id,'entity:'||object_id,'OBJECT',.8 FROM current_knowledge_facts
       UNION ALL SELECT 'adapter:'||id,'procedure:'||procedure_id,'TRAINED_FOR',1.0 FROM brain_adapters WHERE procedure_id IS NOT NULL
       UNION ALL SELECT 'feature:'||id,'procedure:'||procedure_id,'EXPERIMENT_FOR',1.0 FROM brain_feature_experiments
    """)
    db.execute("INSERT INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat()))
    return True

EXTENDED_VERSION="single-brain-topology-lineage-v2"

def extend(db):
    """One graph projection, installed after all owning schemas exist."""
    if db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(EXTENDED_VERSION,)).fetchone():return False
    nodes=db.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name='brain_node_view'").fetchone()[0]
    edges=db.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name='brain_edge_view'").fetchone()[0]
    db.execute("DROP VIEW brain_edge_view")
    db.execute("DROP VIEW brain_node_view")
    db.execute(nodes+"""
        UNION ALL SELECT 'training:'||id,'training_job',state,created_at,state FROM brain_training_jobs
        UNION ALL SELECT 'example:'||id,'training_example',split,created_at,'reviewed' FROM brain_training_examples
        UNION ALL SELECT 'plan-job:'||proposal_id,'scheduled_plan',state,due_at,state FROM brain_plan_jobs
        UNION ALL SELECT 'verify-job:'||objective_id,'scheduled_verification',state,due_at,state FROM brain_verification_jobs
    """)
    db.execute(edges+"""
        UNION ALL SELECT 'objective:'||parent_id,'objective:'||child_id,'SUBGOAL',1.0 FROM brain_objective_hierarchy
        UNION ALL SELECT 'objective:'||objective_id,'objective:'||requires_id,'REQUIRES',1.0 FROM brain_objective_dependencies
        UNION ALL SELECT 'objective:'||objective_id,'plan-job:'||proposal_id,'SCHEDULED_EXECUTION',1.0 FROM brain_plan_jobs
        UNION ALL SELECT 'plan-job:'||proposal_id,'proposal:'||proposal_id,'EXACT_PLAN',1.0 FROM brain_plan_jobs
        UNION ALL SELECT 'objective:'||objective_id,'verify-job:'||objective_id,'SCHEDULED_VERIFICATION',1.0 FROM brain_verification_jobs
        UNION ALL SELECT 'training:'||id,'procedure:'||procedure_id,'TRAINING_SOURCE',1.0 FROM brain_training_jobs
        UNION ALL SELECT 'training:'||job_id,'example:'||example_id,'TRAINING_LINEAGE',1.0 FROM brain_training_lineage
        UNION ALL SELECT 'example:'||id,'procedure:'||procedure_id,'EVIDENCED_BY',1.0 FROM brain_training_examples
        UNION ALL SELECT 'adapter:'||adapter_id,'training:'||id,'TRAINED_FROM',1.0 FROM brain_training_jobs WHERE adapter_id IS NOT NULL
    """)
    db.execute("INSERT INTO schema_migrations VALUES (?,?)",(EXTENDED_VERSION,datetime.now(timezone.utc).isoformat()))
    return True

def neighborhood(db,node_id,limit=64):
    from .graph import query_rows
    node=query_rows(db,"SELECT * FROM brain_node_view WHERE node_id=?",(node_id,))
    if not node:raise KeyError("Node not found")
    edges=query_rows(db,"SELECT * FROM brain_edge_view WHERE src=? OR dst=? ORDER BY weight DESC LIMIT ?",(node_id,node_id,max(1,min(100,limit))))
    ids=set(x for e in edges for x in (e["src"],e["dst"]))
    ids.add(node_id)
    nodes=query_rows(db,"SELECT * FROM brain_node_view WHERE node_id IN ("+",".join("?" for _ in ids)+")",tuple(ids))
    valid={n["node_id"] for n in nodes}
    return {"nodes":nodes,"edges":[e for e in edges if e["src"] in valid and e["dst"] in valid]}


def detail(db,node_id):
    """Fetch source evidence on selection, not in the whole scene."""
    kind,_,key=node_id.partition(":")
    from .graph import query_rows
    sql={
        "event":"SELECT * FROM brain_experience_view WHERE id=? AND state!='deleted'",
        "objective":"SELECT o.*,e.content FROM brain_objectives o JOIN brain_experience_view e ON e.id=o.id WHERE o.id=?",
        "procedure":"SELECT p.*,e.content FROM brain_procedures p JOIN brain_experience_view e ON e.id=p.id WHERE p.id=?",
        "receipt":"SELECT id,tool,outcome,verification,started_at FROM action_receipts WHERE id=?",
        "adapter":"SELECT id,model_id,base_sha256,adapter_sha256,procedure_id,state,version,evaluation_json,created_at FROM brain_adapters WHERE id=?",
        "training":"SELECT id,procedure_id,model_id,base_sha256,source_sha256,state,metrics_json,adapter_id,created_at,updated_at FROM brain_training_jobs WHERE id=?",
        "example":"SELECT id,procedure_id,input,target,split,group_id,created_at FROM brain_training_examples WHERE id=?",
        "plan-job":"SELECT proposal_id,objective_id,objective_version,state,due_at,deadline,last_result FROM brain_plan_jobs WHERE proposal_id=?",
        "verify-job":"SELECT objective_id,objective_version,state,due_at,deadline,attempts,last_result FROM brain_verification_jobs WHERE objective_id=?",
    }.get(kind)
    if not sql:return None
    records=query_rows(db,sql,(key,))
    if records and kind=="procedure":
        from . import consolidation
        records[0]["workflow_evidence"]=consolidation.evidence(db,key)
    if records and kind=="objective":
        from . import progress,execution
        records[0].update(progress.details(db,key))
        records[0].update(execution.policy(db,key))
    return records[0] if records else None

def overlay(db,legacy,regions):
    """Bounded read-only rendering projection. Placement is cosmetic."""
    from .graph import query_rows
    import hashlib,json
    nodes=query_rows(db,"""SELECT 'event:'||id AS node_id,'experience' AS kind,role AS label,occurred_at AS created_at,state AS trust
       FROM brain_events WHERE state!='deleted' ORDER BY rowid DESC LIMIT 60""")
    for kind,n in (("objective",20),("procedure",15),("observation",15),("objective_checkpoint",10),("entity",15),("fact",15),("adapter",8),("training_job",8),("scheduled_plan",8),("scheduled_verification",8),("feature_experiment",5)):
        nodes.extend(query_rows(db,"SELECT * FROM brain_node_view WHERE kind=? ORDER BY created_at DESC LIMIT ?",(kind,n)))
    coords={"memory:"+n["id"]:[float(n.get(k) or 0) for k in ("x","y","z")] for n in legacy}
    coords.update({"region:"+n["id"]:[float(n[k]) for k in ("x","y","z")] for n in regions})
    selected={n["node_id"] for n in nodes}
    ids=json.dumps(sorted(selected))
    edges=query_rows(db,"""SELECT * FROM brain_edge_view
       WHERE src IN (SELECT value FROM json_each(?)) OR dst IN (SELECT value FROM json_each(?))
       LIMIT 1600""",(ids,ids)) if selected else []
    allowed=selected|set(coords)
    edges=[e for e in edges if e["src"] in allowed and e["dst"] in allowed]
    chrono=query_rows(db,"""SELECT 'event:'||previous_event_id AS src,'event:'||id AS dst,'NEXT' AS kind,1.0 AS weight
       FROM brain_events WHERE id IN (SELECT substr(value,7) FROM json_each(?) WHERE value LIKE 'event:%')
       AND previous_event_id IN (SELECT substr(value,7) FROM json_each(?) WHERE value LIKE 'event:%')""",(ids,ids))
    edges=list({(e["src"],e["dst"],e["kind"]):e for e in edges+chrono}.values())
    for n in nodes:
        key=n["node_id"]
        linked=[coords[e["dst"] if e["src"]==key else e["src"]] for e in edges if key in (e["src"],e["dst"]) and (e["dst"] if e["src"]==key else e["src"]) in coords]
        center=[sum(p[i] for p in linked)/len(linked) for i in range(3)] if linked else [0.,0.,0.]
        h=hashlib.sha256(key.encode()).digest()
        scale=26. if linked else 100.
        p=[center[i]+(h[i]/255.-.5)*2*scale for i in range(3)]
        coords[key]=p
        n.update({"id":key,"node_type":"brain_source","title":n["kind"]+" · "+str(n["label"] or key),"x":p[0],"y":p[1],"z":p[2]})
    return {"nodes":nodes,"edges":edges,"position_rule":"cosmetic source projection; only committed memory/association edits affect recall"}

RELATION_VERSION="single-brain-topology-relations-v3"

def extend_relations(db):
    if db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(RELATION_VERSION,)).fetchone():
        return False
    sql=db.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name='brain_edge_view'").fetchone()[0]
    db.execute("DROP VIEW brain_edge_view")
    db.execute(sql+""" UNION ALL SELECT 'event:'||r.child_id,'event:'||r.parent_id,r.kind,1.0
        FROM brain_event_relations r JOIN brain_events c ON c.id=r.child_id JOIN brain_events p ON p.id=r.parent_id
        WHERE c.state!='deleted' AND p.state!='deleted'""")
    db.execute("INSERT INTO schema_migrations VALUES (?,?)",(RELATION_VERSION,datetime.now(timezone.utc).isoformat()))
    return True
