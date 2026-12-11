"""Repair quoted table evidence against uniquely anchored source cells.

The source is never edited. Repairs remain proposals until the normal independent
source-image audit and provenance gates approve the changed candidate.
"""
from collections import Counter
import re
import unicodedata

from policy_mapping_v2.evidence.table_routing import tables, visual_proof
from policy_mapping_v2.core.deterministic_validator import normalize_text, original_evidence_part


def signature(text):
    # A semicolon introduced between source lines is formatting. Numeric decimal
    # separators, signs, percentages and all source words remain significant.
    return re.sub(r'[\s;]+','',unicodedata.normalize('NFKC',text).casefold())


def numeric_signature(text):
    return Counter(re.sub(r'\s+','',m.group(0)).replace(',','')
                   for m in re.finditer(r'[-+]?\d[\d,]*(?:\.\d+)?\s*%?',text))


def scales(text):
    values=re.findall(r'\b(?:thousand|million|billion|trillion|millons|billons)s?\b',text.casefold())
    return [v.rstrip('s').replace('millon','million').replace('billon','billion') for v in values]


def exact_source_span(piece,text):
    """Find an exact word-bounded span, allowing formatting and NFKC only."""
    wanted=signature(piece)
    if len(wanted)<12 or len(re.findall('[A-Za-z]{3,}',piece))<2:return None
    characters=[];indices=[]
    for index,char in enumerate(text):
        for normalized in unicodedata.normalize('NFKC',char).casefold():
            if normalized.isspace() or normalized==';':continue
            characters.append(normalized);indices.append(index)
    normalized=''.join(characters);offset=normalized.find(wanted)
    spans=[]
    while offset>=0:
        start,end=indices[offset],indices[offset+len(wanted)-1]+1
        left=start>0 and text[start-1].isalnum() and text[start].isalnum()
        right=end<len(text) and text[end-1].isalnum() and text[end].isalnum()
        if not left and not right:spans.append(text[start:end])
        offset=normalized.find(wanted,offset+1)
    unique=set(spans)
    return next(iter(unique)) if len(unique)==1 else None


def spelling_equivalent(left,right):
    if numeric_signature(left)!=numeric_signature(right) or scales(left)!=scales(right):return False
    a=re.findall(r'[a-z]+',left.casefold());b=re.findall(r'[a-z]+',right.casefold())
    if len(a)!=len(b):return False
    different=[(x,y) for x,y in zip(a,b) if x!=y]
    if len(different)!=1:return False
    x,y=different[0]
    # Only a one-character insertion/deletion in a long word, anchored to a
    # unique table row. Unit substitutions and arbitrary fuzzy passages fail.
    if min(len(x),len(y))<6 or abs(len(x)-len(y))!=1:return False
    shorter,longer=(x,y) if len(x)<len(y) else (y,x)
    return any(longer[:i]+longer[i+1:]==shorter for i in range(len(longer)))


def _repair_clipped_activity(candidate, context):
    """Restore one clipped final word from a uniquely bound native activity cell."""
    if not context or "indicator" not in context:
        return None
    quote = candidate.evidence_quote
    original = original_evidence_part(quote)
    parts = [part.strip() for part in original.split("|")]
    if len(parts) != 4 or not all(parts):
        return None
    source_values = [context["indicator"], context["baseline"], context["target"]]
    if not all(source and signature(source) == signature(part)
               for part, source in zip(parts[1:], source_values)):
        return None
    source_activity = context["activity"]
    activity = " ".join(re.sub(r"-\s*\n\s*", "-", source_activity).split())
    prefix, separator, last_word = activity.rpartition(" ")
    if not separator or not re.fullmatch(r"[^\W\d_]{4,}[.]?", last_word):
        return None
    if signature(prefix) != signature(parts[0]) or scales(activity) != scales(parts[0]):
        return None
    repaired = quote.replace(original, " | ".join([activity, *parts[1:]]), 1)
    if numeric_signature(quote) != numeric_signature(repaired):
        return None
    return {
        "before": quote, "after": repaired, "source_unit_ids": candidate.source_unit_ids,
        "source_pdf_sha256": context["source_pdf_sha256"],
        "original_table_cells": [{
            "kind": "clipped_native_activity_cell", "pdf_page_number": context["pdf_page_number"],
            "commitment_id": context["commitment_id"], "original_activity": source_activity,
            "indicator": context["indicator"], "baseline": context["baseline"], "target": context["target"],
            "independent_visual_audit_required": True,
        }],
    }


def propose_quote_repair(candidate,unit_lookup):
    quote=candidate.evidence_quote
    if '|' not in quote:return None
    identities=candidate.source_unit_ids
    if len(identities)!=1:return None
    unit=unit_lookup.get(identities[0])
    if unit is None or not unit.metadata.get('table_image_primary'):return None
    source_tables=tables(unit.metadata)
    if not source_tables:return None
    parts=[s.strip() for s in re.split(r'[|\n]+',quote) if s.strip()]
    cells=[(ti,ci,cell) for ti,t in enumerate(source_tables) for ci,cell in enumerate(t.get('cells',[]))]
    replacements={};refs=[]
    native=normalize_text(unit.text.split('\n\n[Independently verified source-image quote]')[0])
    for index,part in enumerate(parts):
        matches=[(ti,ci,c) for ti,ci,c in cells if signature(c['text'])==signature(part)]
        texts={c['text'] for _,_,c in matches}
        if len(texts)==1:
            text=next(iter(texts))
            if normalize_text(text)!=normalize_text(part):
                replacements[index]=text
                refs.append({'piece':index,'table':matches[0][0],'cell':matches[0][1],'kind':'cell_formatting'})
        elif not matches and normalize_text(part) not in native:
            chains=[]
            for ti,t in enumerate(source_tables):
                columns={c.get('column') for c in t.get('cells',[]) if not c.get('is_header')}
                for col in columns:
                    column=[(ci,c) for ci,c in enumerate(t['cells']) if c.get('column')==col and not c.get('is_header')]
                    column.sort(key=lambda x:x[1]['row'])
                    for start in range(len(column)):
                        chain=[];end=column[start][1]['row']
                        for ci,c in column[start:start+8]:
                            if c['row']>end:break
                            chain.append((ci,c));end=max(end,c['row']+c.get('row_span',1))
                            text='\n'.join(c['text'] for _,c in chain)
                            recovered=exact_source_span(part,text)
                            if recovered is not None:
                                chains.append((ti,[ci for ci,_ in chain],recovered))
            texts={v[2] for v in chains}
            if len(texts)==1:
                replacements[index]=next(iter(texts))
                refs.append({'piece':index,'table':chains[0][0],'cells':chains[0][1],
                             'kind':'contiguous_source_cell_fragments','independent_visual_audit_required':True})
    # A misspelled quantity can only be recovered from one exact indicator row
    # with an independent matching quantity anchor. Never search another page.
    unresolved=[i for i,p in enumerate(parts) if i not in replacements and normalize_text(p) not in native
                and not any(signature(c['text'])==signature(p) for _,_,c in cells)]
    if unresolved:
        row_matches=[]
        for ti,table in enumerate(source_tables):
            for row in range(table.get('row_count',0)):
                owned=[(ci,c) for ci,c in enumerate(table.get('cells',[])) if not c.get('is_header')
                       and c['row']<=row<c['row']+c.get('row_span',1)]
                indicator=any(c.get('column',0)>0 and re.search('[A-Za-z]{5}',c['text'])
                    and any(signature(p)==signature(c['text']) for p in parts) for _,c in owned)
                quantity=any(re.search(r'\d',c['text']) and any(signature(p)==signature(c['text']) for p in parts)
                             for _,c in owned)
                if indicator and quantity:row_matches.append((ti,row,owned))
        if len(row_matches)!=1:return None
        ti,row,owned=row_matches[0]
        for index in unresolved:
            matches=[(ci,c) for ci,c in owned if spelling_equivalent(parts[index],c['text'])]
            texts={c['text'] for _,c in matches}
            if len(texts)==1:
                replacements[index]=next(iter(texts))
                refs.append({'piece':index,'table':ti,'row':row,'cell':matches[0][0],
                             'kind':'unique_row_source_spelling','independent_visual_audit_required':True})
                continue
            # Docling may split one original merged activity into non-overlapping
            # adjacent row spans. Only exact text of a contiguous column-0 chain
            # containing the anchored KPI row can recover that quoted activity.
            column=[(ci,c) for ci,c in enumerate(source_tables[ti]['cells'])
                    if c.get('column')==0 and not c.get('is_header')]
            column.sort(key=lambda x:x[1]['row'])
            groups=[]
            for start in range(len(column)):
                chain=[];end=column[start][1]['row']
                for ci,cell in column[start:start+8]:
                    if cell['row']>end:break
                    chain.append((ci,cell));end=max(end,cell['row']+cell.get('row_span',1))
                    text='\n'.join(c['text'] for _,c in chain)
                    if (column[start][1]['row']<=row<end and signature(text)==signature(parts[index])):
                        groups.append((text,[ci for ci,_ in chain]))
            if len(groups)!=1:return None
            replacements[index]=groups[0][0]
            refs.append({'piece':index,'table':ti,'row':row,'cells':groups[0][1],
                         'kind':'contiguous_activity_fragments','independent_visual_audit_required':True})
    if not replacements:return None
    repaired=' | '.join(replacements.get(i,p) for i,p in enumerate(parts))
    # Formatting/spelling proposals cannot change any quoted numeric value.
    if numeric_signature(quote)!=numeric_signature(repaired):return None
    return {'before':quote,'after':repaired,'source_unit_ids':identities,
            'original_table_cells':refs,'source_pdf_sha256':unit.metadata.get('pdf_sha256')}


def repair_candidate_quotes(runtime,candidates,logger,*,table_contexts=None):
    repaired=[]
    table_contexts = table_contexts or {}
    for candidate in candidates:
        if visual_proof(candidate,runtime.unit_lookup) is True:continue
        context = table_contexts.get(candidate.candidate_id)
        unit = runtime.unit_lookup.get(candidate.source_unit_ids[0]) if len(candidate.source_unit_ids) == 1 else None
        proposal = _repair_clipped_activity(candidate, context) if unit and unit.metadata.get("table_image_primary") else None
        if proposal is None:
            proposal=propose_quote_repair(candidate,runtime.unit_lookup)
        if proposal is None:continue
        before=candidate.model_dump(mode='json')
        candidate.evidence_quote=proposal['after']
        logger.log_candidate_transition(candidate_id=candidate.candidate_id,
            candidate_type='policy_target' if hasattr(candidate,'target_numeric_value') else 'policy_action',
            source_id=candidate.source_id,page_ids=candidate.source_unit_ids,
            changed_by='Python source-cell recovery',pipeline_stage='workflow_evidence',change_type='REVISED',
            state_before={'candidate':before},state_after={'candidate':candidate.model_dump(mode='json')},
            reason='Source-bound quote proposal; original cells retained and independent image audit still required.',
            supporting_evidence=proposal)
        repaired.append(candidate.candidate_id)
    return repaired
