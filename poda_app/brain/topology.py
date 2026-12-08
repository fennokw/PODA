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
