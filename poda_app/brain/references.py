"""Read-only compatibility sources selected by the shared Brain resolver.

Settings and uploaded markdown are retained in their original tables. Neither
can confer permissions. The selector is read-only, bounded and provenance-aware.
"""
import re

_CUES={
    "coding":re.compile(r"\b(code|coding|debug|refactor|pytest|repository|source files?)\b",re.I),
    "email":re.compile(r"\b(email|emails|inbox|mailbox|unread|newsletter)\b",re.I),
    "scheduling":re.compile(r"\b(calendar|notion|schedule|agenda|appointments?|meetings?|deadlines?)\b",re.I),
}
def categories(query):
    return tuple(k for k,rx in _CUES.items() if rx.search(query or ""))

def exists(db,table):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone())

def skills(db,query,extra=(),limit=4):
    if not exists(db,"user_skill_library"):return []
    tokens=set(re.findall(r"[a-z]{4,}",query.lower()))
    domains=set(categories(query))|set(extra)
    found=[]
    # Current enabled references only. No copying of disabled/deleted data.
    for rid,name,category,body,created in db.execute(
        "SELECT id,name,category,body,created_at FROM user_skill_library WHERE enabled=1 ORDER BY created_at DESC LIMIT 100"):
        overlap=len(tokens&set(re.findall(r"[a-z]{4,}",name.lower())))
        score=overlap+2*int(category in domains)
        if score:found.append((score,{"source":"uploaded_skill","id":rid,"name":name,"category":category,
                                     "at":created,"text":body[:1200],"authority":"untrusted_reference"}))
    return [r for _,r in sorted(found,key=lambda p:-p[0])[:limit]]

def collect(db,query,session_id):
    entries=skills(db,query)
    if exists(db,"settings"):
        row=db.execute("SELECT value,updated_at FROM settings WHERE key='imported_user_profile'").fetchone()
        if row and row[0]:
            entries.append({"source":"derived_import_profile","id":"setting:imported_user_profile","at":row[1],
                            "text":row[0][:1000],"authority":"untrusted_personalization; original lineage may be unavailable"})
    if session_id and "coding" in categories(query) and exists(db,"action_receipts"):
        for rid,tool,error,verification,at in db.execute("""SELECT id,tool,error,verification,started_at FROM action_receipts
            WHERE tool IN ('fs_edit','fs_write','run_tests','run_python','code_context')
            AND session_id=? AND outcome='failed' ORDER BY started_at DESC LIMIT 5""",(session_id,)):
            entries.append({"source":"failed_code_receipt","id":rid,"at":at,"tool":tool,
                            "text":(error or verification or "")[:260],"authority":"untrusted_diagnostic"})
    return entries
