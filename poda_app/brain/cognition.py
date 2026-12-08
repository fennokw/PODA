"""Bounded shared activation spanning experience, semantic memory, and regions."""
from .graph import activate,query_rows

def rank(db,seeds,eligible,experience_scores=None):
    eligible=set(eligible)
    roots={"memory:"+k:v for k,v in seeds.items() if k in eligible and v>0}
    roots.update({"event:"+k:v for k,v in (experience_scores or {}).items() if v>0})
    roots=dict(sorted(roots.items(),key=lambda x:(-x[1],x[0]))[:64])
    if not roots:return {}
    adj={};known=set(roots);frontier=list(roots)
    def allow(n):
        return n in known or (n.startswith("memory:") and n[7:] in eligible) or n.startswith(("region:","fact:","entity:"))
    for _ in range(3):
        if not frontier:break
        marks=",".join("?" for _ in frontier)
        edges=query_rows(db,f"""SELECT src,dst,kind,weight FROM brain_edge_view
           WHERE src IN ({marks}) OR dst IN ({marks}) LIMIT 2048""",(*frontier,*frontier))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_region_members'").fetchone():
            from .regions import neighbors
            edges+= [{**r,"kind":"MEMBER_OF"} for r in neighbors(db,frontier)]
        new=[]
        for e in edges:
            a,b=e["src"],e["dst"]
            if not a or not b or a==b or not allow(a) or not allow(b):continue
            relation=e["kind"].casefold()
            if relation in {"inhibits","contradicts","supersedes","corrects"}:continue
            w=max(0.,min(1.,float(e["weight"] or 0)))
            if not w:continue
            for n in (a,b):
                if n not in known and len(known)<192:known.add(n);new.append(n)
            if a in known and b in known:
                adj.setdefault(a,{})[b]=max(w,adj.get(a,{}).get(b,0))
                adj.setdefault(b,{})[a]=max(.7*w,adj.get(b,{}).get(a,0))
        frontier=new
    scores=activate(roots,{k:sorted(v.items(),key=lambda x:(-x[1],x[0])) for k,v in adj.items()},max_nodes=192)
    return {k[7:]:v for k,v in scores.items() if k.startswith("memory:") and k[7:] in eligible}
