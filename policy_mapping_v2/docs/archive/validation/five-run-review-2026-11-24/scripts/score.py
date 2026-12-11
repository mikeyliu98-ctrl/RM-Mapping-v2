import json,re,pickle,collections
exec(open("cands.py").read()); exec(open("labels1.py").read())
keys=pickle.load(open("keys.pkl","rb"))
assert set(L)==set(range(len(keys))), set(range(len(keys)))-set(L)
manual={keys[i]:[tuple(x.split(":")) for x in v.split(",") if x] for i,v in L.items()}
REF={r["id"]:r for r in d["ref"]}
def prior_labels(p):
    out=[]
    for m in re.finditer(r"([A-Za-z0-9\-]+) \((Full|Partial|Evidence only)\)",str(p["matches"])):
        out.append((m.group(1),{"Full":"F","Partial":"P","Evidence only":"E"}[m.group(2)]))
    return out
def labels(row):
    n=norm(row["policy_action"])
    if n in priorlab: return prior_labels(priorlab[n])
    return manual[n]
def accepted(rid): return [x.strip() for x in str(REF[rid]["accepted"] or "").split(",") if x.strip() and x.strip()!="None"]
result={}
for k,rows in runs.items():
    st=collections.defaultdict(lambda:{"F":0,"P":0,"E":0,"correct":0,"codes":set(),"rows":[]})
    for r in rows:
        code=str(r["links_to_which_Roadmap_Action_number"]).strip()
        for rid,g in labels(r):
            if rid not in REF: continue
            s=st[rid]; s[g]+=1; s["rows"].append(r["xl"])
            if g=="F":
                s["codes"].add(code)
                if code in accepted(rid): s["correct"]+=1
    result[k]=st
core=[r["id"] for r in d["ref"] if r["tier"]=="Core" and r["decision"]=="Include"]
cont=[r["id"] for r in d["ref"] if r["tier"]=="Contextual" and r["decision"]=="Include"]
def status(st,rid):
    s=st.get(rid)
    if not s: return "Missing"
    if s["F"]: return "Correct" if s["correct"] else "WrongRM"
    if s["P"]: return "Partial"
    return "Evidence"
table={k:{rid:status(st,rid) for rid in core+cont} for k,st in result.items()}
pickle.dump((table,{k:{a:{x:(sorted(y) if isinstance(y,set) else y) for x,y in b.items()} for a,b in v.items()} for k,v in result.items()},core,cont),open("scores.pkl","wb"))
print("run  rows  coreFull  coreCorrect  wrongRM  partial  missing | contextual full")
for k in runs:
    t=table[k]; c=collections.Counter(t[x] for x in core); cc=collections.Counter(t[x] for x in cont)
    print(k, len(runs[k]), c["Correct"]+c["WrongRM"], c["Correct"], c["WrongRM"], c["Partial"], c["Missing"]+c["Evidence"], "|", cc["Correct"]+cc["WrongRM"])
