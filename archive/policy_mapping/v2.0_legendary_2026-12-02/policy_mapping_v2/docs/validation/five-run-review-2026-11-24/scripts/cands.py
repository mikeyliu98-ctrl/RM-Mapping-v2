import json,re,collections
d=json.load(open("ref.json")); runs=json.load(open("runs.json"))
norm=lambda s: re.sub(r"[^a-z0-9]+"," ",str(s or "").lower()).strip()
STOP=set("the a an of and or to for in on by with from as be is are shall its their any other such through including include under within into that this which board authority institute council organisation livestock sector national county counties ensure provide establish promote support develop".split())
def toks(s): return {w for w in norm(s).split() if len(w)>2 and w not in STOP}
def clauses(s):
    s=str(s or "")
    out=set()
    for m in re.finditer(r"(?:§|section\s*|clause\s*)?(\d{1,3})\s*((?:\(\s*[0-9a-zA-Z]{1,4}\s*\))*)",s):
        if "p." in s[max(0,m.start()-4):m.start()]: continue
        out.add(m.group(1)+re.sub(r"\s","",m.group(2)).lower())
    return out
def pages(s):
    s=str(s or ""); m=re.findall(r"p{1,2}\.\s*([\d,\s\-–]+)",s)
    out=set()
    for g in m:
        for part in re.split(r"[,\s]+",g.strip()):
            if re.fullmatch(r"\d+[\-–]\d+",part):
                a,b=map(int,re.split(r"[\-–]",part)); out|=set(range(a,b+1))
            elif part.isdigit(): out.add(int(part))
    return out
refpos=[r for r in d["ref"] if r["decision"] in ("Include","Exclude","Borderline","Context") and r["type"]=="Policy action"]
for r in refpos:
    r["_pages"]={int(x) for x in re.findall(r"\d+",r["pages"])}
    r["_cl"]=clauses(r["clause"]); r["_t"]=toks(r["measure"])|toks(r["components"])
def cands(row):
    loc=row.get("page_or_section"); pg=pages(loc); cl=clauses(str(loc).split(";",1)[-1]) if ";" in str(loc) else set()
    t=toks(row.get("policy_action"))
    res=[]
    for r in refpos:
        pov=bool(pg & r["_pages"])
        cov=any(c==rc or c.startswith(rc) or rc.startswith(c) for c in cl for rc in r["_cl"])
        sim=len(t & r["_t"])/max(1,len(t|r["_t"]))**0.5
        score=sim+(1.0 if cov else 0)+(0.4 if pov else 0)
        if pov or cov: res.append((score,r))
    res.sort(key=lambda x:-x[0])
    return [r for s,r in res[:4]]

def cands2(row):
    a=cands(row); t=toks(row.get("policy_action"))
    sims=sorted(refpos,key=lambda r:-len(t & r["_t"])/max(1,len(t|r["_t"]))**0.5)[:3]
    out=[];seen=set()
    for r in a+sims:
        if r["id"] not in seen: seen.add(r["id"]); out.append(r)
    return out
priorlab={}
for p in d["prior"]: priorlab.setdefault(norm(p["desc"]),p)
def unlabeled():
    ud={}
    for k,rows in runs.items():
        for r in rows:
            n=norm(r["policy_action"])
            if n in priorlab: continue
            e=ud.setdefault(n,{"row":r,"runs":[],"codes":set()})
            e["runs"].append(k); e["codes"].add(str(r["links_to_which_Roadmap_Action_number"]))
    return ud
