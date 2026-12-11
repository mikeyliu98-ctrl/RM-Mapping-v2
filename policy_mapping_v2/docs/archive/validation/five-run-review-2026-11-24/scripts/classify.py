import pickle,json,collections
out=pickle.load(open("attrib.pkl","rb"))
d=json.load(open("ref.json")); REF={r["id"]:r for r in d["ref"]}
OK={"High","Medium","Low"}
def final(s): return s["s7"][3] if s["s7"][3] is not None else s["s6"][3]
def reason(errs):
    e=set(errs or [])
    for code,name in [("WRONG_INSTRUMENT","instrument label"),("COMPOSITE_ACTION","bundled/composite"),("INCOMPLETE_EVIDENCE","evidence incomplete"),
                      ("WRONG_OUTCOME","no qualifying outcome"),("WRONG_MECHANISM","mechanism mismatch"),("WRONG_OBJECT","object mismatch"),
                      ("MISSING_QUALIFIER","missing qualifier"),("BETTER_ACTION_EXISTS","stronger action")]:
        if code in e: return name
    return "other/unspecified"
rows=[]
for (k,rid),(st,links) in out.items():
    links=sorted(links,key=lambda l:{"label":0,"quote":1,"clause":2}[l[1]])
    if st=="WrongRM": cat="Wrong Roadmap code"; why=""
    elif st=="Partial": cat="Only a partial/narrower row survives"; why=""
    elif not links: cat="Never extracted (Stage 3 and Stage 7)"; why=""
    else:
        passed=[l for l in links if l[2]["s5"]=="pass" or l[2]["new7"]]
        if not passed: cat="Rejected at Stage 5 evidence gate"; why=links[0][2]["s5"]
        else:
            acc=[l for l in passed if final(l[2]) in OK]
            if acc: cat="Accepted, but row lost or reworded (merge/consolidation)"; why=acc[0][3][:80]
            else:
                l=passed[0]; s=l[2]
                origin="Stage 7 addition" if s["new7"] else ("Stage 6 match" if s["s6"][0]=="EXCLUDE" else "Stage 6 validation (Agent 5 overturned)")
                if s["s6"][3] in OK and s["s7"][3]=="EXCLUDE": origin="Stage 7 re-review"
                cat="Excluded: "+origin; why=reason(l[6])
    rows.append((k,rid,st,cat,why))
pickle.dump(rows,open("classified.pkl","wb"))
c=collections.Counter(r[3] for r in rows); print(sum(c.values())); 
for x,n in c.most_common(): print(f"{n:4d}  {x}")
print()
c2=collections.Counter(r[4] for r in rows if r[3].startswith("Excluded")); print(c2.most_common())
print()
byref=collections.defaultdict(list)
for r in rows: byref[r[1]].append(r)
