"""Typed readback comparisons; no model-supplied executable verifier code."""
import re
import hashlib
from datetime import datetime,date

def _string(value):
    return isinstance(value,str) and 0<len(value)<=500

def _exact(expected,keys):
    if not isinstance(expected,dict) or set(expected)!=set(keys):
        raise ValueError("Expected exact typed fields: "+", ".join(keys))

def _time(value):
    if not isinstance(value,str):raise ValueError("Expected ISO date or timestamp")
    if "T" not in value:return date.fromisoformat(value)
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None:raise ValueError("Timestamp requires an offset")
    return dt

def validate_typed(tool,args,field,expected):
    if tool=="notion_calendar_read":
        _exact(expected,("title","start","end","archived"))
        if args.get("provider") not in {"local","google","notion"} or not _string(args.get("data_source_id")):raise ValueError("Exact calendar binding required")
        if not _string(expected["title"]) or type(expected["archived"]) is not bool:raise ValueError("Invalid event criterion")
        _time(expected["start"])
        if expected["end"] is not None:_time(expected["end"])
    elif tool=="workload_details":
        if field!="fields" or not _string(args.get("item_id")) or not isinstance(expected,dict) or not expected or set(expected)-{"title","status","progress","deadline","user_minutes","actual_minutes"}:raise ValueError("Exact tracked item and typed fields required")
        for k,v in expected.items():
            if k in {"title","status"} and not _string(v):raise ValueError("Invalid task text")
            if k=="progress" and (type(v) not in {int,float} or not 0<=v<=100):raise ValueError("Invalid progress")
            if k in {"user_minutes","actual_minutes"} and (type(v) is not int or v<0):raise ValueError("Invalid minutes")
            if k=="deadline" and v is not None:_time(v)
    elif tool=="github_read_file":
        if not _string(args.get("repo")) or not re.fullmatch(r"[0-9a-f]{40}",args.get("ref","")) or not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{40}",expected):raise ValueError("Exact repository, commit SHA and blob SHA required")
    elif tool=="project_manager_detail":
        _exact(expected,("id","status","progress"))
        if not _string(expected["id"]) or not _string(expected["status"]) or type(expected["progress"]) not in {int,float} or not 0<=expected["progress"]<=100:raise ValueError("Invalid task criterion")
    elif tool=="daily_updates_list":
        _exact(expected,("id","enabled","timezone","times"))
        if not _string(expected["id"]) or type(expected["enabled"]) is not bool or not _string(expected["timezone"]) or not isinstance(expected["times"],list) or not 0<len(expected["times"])<=24 or not all(isinstance(t,str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",t) for t in expected["times"]):raise ValueError("Invalid schedule criterion")
    elif tool=="messages_read":
        _exact(expected,("id","sha256"))
        if not _string(args.get("provider")) or not _string(expected["id"]) or not isinstance(expected["sha256"],str) or not re.fullmatch(r"[0-9a-f]{64}",expected["sha256"]):raise ValueError("Exact message identity and body digest required")
    else:return False
    return True

def compare_typed(tool,field,expected,args,payload):
    if tool not in {"notion_calendar_read","github_read_file","project_manager_detail","daily_updates_list","messages_read","workload_details"}:return None
    try:
        validate_typed(tool,args,field,expected)
        if tool=="notion_calendar_read":
            if any(payload.get(k)!=args.get(k) for k in ("provider","data_source_id","page_id")):return False
            return payload.get("title")==expected["title"] and payload.get("archived") is expected["archived"] and _time(payload["start"])==_time(expected["start"]) and ((payload.get("end") is None and expected["end"] is None) or (payload.get("end") is not None and expected["end"] is not None and _time(payload["end"])==_time(expected["end"])))
        if tool=="workload_details":
            return payload.get("id")==args["item_id"] and all(k in payload and type(payload[k]) is type(v) and payload[k]==v for k,v in expected.items())
        if tool=="github_read_file":
            return all(payload.get(k)==args.get(k) for k in ("repo","path","ref")) and payload.get("blob")==expected
        if tool=="project_manager_detail":
            if (payload.get("project") or {}).get("id")!=args.get("project_id"):return False
            rows=payload.get("tasks",[])
        elif tool=="daily_updates_list":
            rows=payload.get("schedules",[])
        else:
            if any(payload.get(k)!=args.get(k) for k in ("provider","conversation_id")):return False
            rows=payload.get("untrusted_messages",[])
        matches=[row for row in rows if row.get("id")==expected["id"]]
        if len(matches)!=1:return False
        row=matches[0]
        if tool=="messages_read":
            return isinstance(row.get("text"),str) and hashlib.sha256(row["text"].encode()).hexdigest()==expected["sha256"]
        if tool=="daily_updates_list":
            return row.get("enabled") is expected["enabled"] and row.get("timezone")==expected["timezone"] and sorted(row.get("times",[]))==sorted(expected["times"])
        return row.get("status")==expected["status"] and type(row.get("progress")) in {int,float} and row["progress"]==expected["progress"]
    except (ValueError,TypeError,KeyError,AttributeError):return False
