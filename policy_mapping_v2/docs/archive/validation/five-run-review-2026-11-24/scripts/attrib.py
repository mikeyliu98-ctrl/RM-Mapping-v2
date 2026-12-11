import json,re,pickle,collections
exec(open("cands.py").read()); exec(open("labels1.py").read())
keys=pickle.load(open("keys.pkl","rb"))
manual={keys[i]:[tuple(x.split(":")) for x in v.split(",") if x] for i,v in L.items()}
table,result,core,cont=pickle.load(open("scores.pkl","rb"))
REF={r["id"]:r for r in d["ref"]}
def plab(p): return [(m.group(1),m.group(2)[0]) for m in re.finditer(r"([A-Za-z0-9\-]+) \((Full|Partial)\)",str(p["matches"]))]
def desc_labels(desc):
    n=norm(desc)
    if n in priorlab: return plab(priorlab[n])
    return manual.get(n)
W=lambda s:[w for w in norm(s).split() if len(w)>2]
def containment(ex,q):
    a=W(ex); b=set(W(q)) 
    # OCR splits words: also compare on squashed text
    sq=re.sub(r"[^a-z0-9]","",str(q).lower())
    hits=sum(1 for w in a if w in b or (len(w)>4 and w in sq))
    return hits/max(1,len(a))
def linked(rid,c):
    r=REF[rid]
    for dsc in (c.get("desc"),c.get("desc5")):
        lab=desc_labels(dsc) if dsc else None
        if lab is not None: 
            if any(x==rid for x,g in lab): return "label"
    ex=str(r["excerpt"] or "")
    for q in (c.get("quote"),c.get("quote5")):
        if q and len(W(ex))>=4 and containment(ex,q)>=0.6: return "quote"
    loc=str(c.get("loc5") or c.get("loc") or "")
    cl=clauses(loc.split(";",1)[-1]) if ";" in loc else set()
    pg=pages(loc)
    if cl & r["_cl"] and pg & r["_pages"]: return "clause"
    return None
for x in refpos: pass
REFPOS={x["id"]:x for x in refpos}
def stage_of(c):
    s7=c.get("s7") or {}; s6=c.get("s6") or {}
    return dict(s3=c.get("s3"),s5=c.get("s5"),s6=(s6.get("outcome"),s6.get("code"),s6.get("vdec"),s6.get("vout"),s6.get("vcode")),s7=(s7.get("outcome"),s7.get("code"),s7.get("vdec"),s7.get("vout"),s7.get("vcode")),new7=c.get("new_in")=="s7")
out={}
for k in ["R1","R2","R3","R4","R5"]:
    led=json.load(open(f"ledger_{k}.json"))["ledger"]
    for rid in core:
        st=table[k][rid]
        if st=="Correct": continue
        REF[rid].update(_cl=REFPOS[rid]["_cl"],_pages=REFPOS[rid]["_pages"])
        links=[(c,linked(rid,c)) for c in led.values()]
        links=[(c,how) for c,how in links if how]
        out[(k,rid)]=(st,[(c["id"],how,stage_of(c),c.get("desc") or c.get("desc5"),(c.get("s7") or c.get("s6") or {}).get("vexpl"),(c.get("s7") or c.get("s6") or {}).get("gates"),(c.get("s7") or c.get("s6") or {}).get("errs")) for c,how in links])
pickle.dump(out,open("attrib.pkl","wb"))
def classify(st,links):
    if st=="WrongRM": return "S6/S7 wrong Roadmap code"
    if st=="Partial": return "Row too narrow / partial description"
    if not links: return "Never extracted (S3 and S7 search)"
    s5=[l for l in links if l[2]["s5"]=="pass" or l[2]["new7"]]
    if not s5: return "Lost at S5 evidence gate"
    fin=[l for l in s5 if (l[2]["s7"][3] or l[2]["s6"][3])]
    outs=[(l[2]["s7"][3] or l[2]["s6"][3]) for l in s5]
    if any(o in ("INCLUDE","MATCH","MATCHED") for o in outs): return "Accepted but description/ownership mismatch"
    return "Excluded at S6/S7 matching/validation"
cnt=collections.Counter(); per=collections.defaultdict(collections.Counter)
for (k,rid),(st,links) in out.items():
    c=classify(st,links); cnt[c]+=1; per[k][c]+=1
print(cnt)
for k in sorted(per): print(k,dict(per[k]))
