import re,yaml,json,os,sys
L=getattr(yaml,"CSafeLoader",yaml.SafeLoader)
OUT=os.path.expanduser("~/mnt/AI Agent Policy Mapping Tool/policy_mapping_v2/outputs")
RUNS={"R1":"2026-11-24_11-28-54_gpt-6-luna","R2":"2026-11-24_13-37-30_gpt-6-luna+docling-local","R3":"2026-11-24_14-48-57_gpt-6-luna","R4":"2026-11-24_15-43-01_gpt-6-luna+docling-local","R5":"2026-11-24_17-07-19_gpt-6-luna"}
def load(run,stage):
    p=f"{OUT}/{run}/stages/{stage}/attempt-0001/output.md"
    s=open(p).read(); return yaml.load(re.search(r"```yaml\n(.*)\n```",s,re.S).group(1),Loader=L)["documents"][0]
def build(key):
    run=RUNS[key]; led={}
    a=load(run,"actions")
    flat=[x for o in a["outputs"] for x in (o.get("output") or {}).get("actions",[])]
    rej3=[x for o in a["outputs"] for x in (o.get("output") or {}).get("rejected_candidates",[])]
    e=load(run,"evidence")["extraction"]
    ev={x["candidate_id"]:x for x in e["actions"]}
    evrej={x["candidate_id"]:x for x in e["extraction_decisions"] if x.get("candidate_type")=="policy_action"}
    for i,x in enumerate(flat,1):
        cid=f"D001-A{i:05d}"
        led[cid]=dict(id=cid,s3=True,desc=x.get("policy_action"),loc=x.get("page_or_section"),quote=x.get("evidence_quote"))
    for cid,x in ev.items():
        r=led.setdefault(cid,dict(id=cid,s3=False))
        r.update(s5="pass",desc5=x.get("policy_action"),loc5=x.get("page_or_section"),quote5=x.get("evidence_quote"))
    for cid,x in evrej.items():
        led.setdefault(cid,dict(id=cid,s3=False)).update(s5="reject:"+",".join(x.get("error_codes") or []))
    def mapped(stage,tag):
        m=load(run,stage)["mapping"]
        acts={x["candidate_id"]:x for x in m["extraction"]["actions"]}
        mt={x["candidate_id"]:x for x in m["action_matches"]}
        va={x["candidate_id"]:x for x in m["mapping_validations"]}
        for cid in set(acts)|set(mt)|set(va):
            r=led.setdefault(cid,dict(id=cid,s3=False,new_in=tag))
            x=acts.get(cid,{})
            if "desc" not in r: r.update(desc=x.get("policy_action"),loc=x.get("page_or_section"),quote=x.get("evidence_quote"))
            M=mt.get(cid,{}); V=va.get(cid,{})
            r[tag]=dict(outcome=M.get("outcome"),code=M.get("roadmap_action_number"),opts=[o.get("roadmap_action_number") for o in M.get("evaluated_options") or []],
                        mexpl=(M.get("explanation") or "")[:400],vdec=V.get("decision"),vout=V.get("validated_outcome"),vcode=V.get("roadmap_action_number"),
                        gates=V.get("failed_gates"),errs=V.get("error_codes"),vexpl=(V.get("explanation") or "")[:400])
        return {(r.get("policy_action") or ""):r for r in m["action_rows"]}
    mapped("mapping","s6"); rows7=mapped("closure","s7")
    json.dump(dict(ledger=led,rej3=rej3,n3=len(flat)),open(os.path.expanduser(f"~/bench/ledger_{key}.json"),"w"),default=str)
    # sanity: does id order match?
    mism=sum(1 for cid,r in led.items() if r.get("s3") and r.get("s5")=="pass" and (r.get("desc")!=r.get("desc5")))
    print(key,"stage3",len(flat),"s3 rejects",len(rej3),"s5 pass",len(ev),"s5 rej",len(evrej),"total",len(led),"desc mismatch s3 vs s5:",mism)
for k in (sys.argv[1:] or RUNS): build(k)
