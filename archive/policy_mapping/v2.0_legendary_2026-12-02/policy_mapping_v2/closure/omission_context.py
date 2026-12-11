"""Deterministic global candidate index plus full page-relevant source evidence."""
from collections import Counter
from copy import deepcopy
import math
import re

from policy_mapping_v2.workflow.storage import digest

STATES={'outcome','decision','validated_outcome','roadmap_action_number',
    'second_roadmap_action_number','error_codes','failed_gates'}


def factual_ledger(rows):
    result=deepcopy(rows)
    for row in result:
        for name in ('match','validation'):
            if row.get(name):
                row[name]={key:value for key,value in row[name].items() if key in STATES}
    return result


def numeric_fragments(text):
    words=list(re.finditer(r'\S+',text))
    spans=[]
    for index,word in enumerate(words):
        if not re.search(r'\d',word[0]): continue
        start,end=max(0,index-6),min(len(words),index+7)
        if spans and start<=spans[-1][1]: spans[-1][1]=max(end,spans[-1][1])
        else: spans.append([start,end])
    return [text[words[start].start():words[end-1].end()] for start,end in spans]


def terms(text):
    return set(re.findall(r'\w{3,}',text.casefold()))


class FocusedLedger:
    def __init__(self,rows):
        self.rows=factual_ledger(rows)
        common=dict(self.rows[0].get('source_details',{})) if self.rows else {}
        for row in self.rows:
            common={key:value for key,value in common.items() if row.get('source_details',{}).get(key)!=None
                and key in row.get('source_details',{}) and row['source_details'][key]==value}
        detail_columns=sorted({key for row in self.rows for key in row.get('source_details',{}) if key not in common})
        frequencies=Counter(value for row in self.rows for key,value in row.get('source_details',{}).items()
            if key not in common and isinstance(value,str))
        strings=sorted(value for value,count in frequencies.items() if count>1 and len(value)>12)
        string_ids={value:index for index,value in enumerate(strings)}
        def value_cell(value):
            return {'v':string_ids[value]} if isinstance(value,str) and value in string_ids else value
        matrix=[]
        self.row_terms=[]
        counts=Counter()
        for row in self.rows:
            match,validation=row.get('match') or {},row.get('validation') or {}
            matrix.append([row['candidate_id'],row.get('candidate_type'),row.get('page_ids',[]),row.get('wording',''),
                None if row.get('atomic_measure')==row.get('wording') else row.get('atomic_measure'),
                [value_cell(row.get('source_details',{}).get(key)) for key in detail_columns],
                [match.get('outcome'),validation.get('decision'),validation.get('validated_outcome')],
                numeric_fragments(row.get('evidence_quote',''))])
            tokens=terms(' '.join(str(row.get(key,'')) for key in ('wording','atomic_measure','evidence_quote')))
            self.row_terms.append(tokens);counts.update(tokens)
        self.weights={token:math.log(1+len(self.rows)/count) for token,count in counts.items()}
        self.header={'view':'complete_global_candidate_index_v1','full_factual_ledger_sha256':digest(self.rows),
            'candidate_count':len(self.rows),'common_source_details':common,
            'columns':['candidate_id','candidate_type','page_ids','wording','atomic_measure_if_different',
                'source_detail_values','decision_state','verbatim_numeric_quote_fragments'],
            'source_detail_columns':detail_columns,'source_value_strings':strings,
            'decision_state_columns':['match_outcome','validation_decision','validated_outcome'],
            'atomic_measure_default':'When null, atomic_measure equals wording.',
            'source_details_default':'Merge common_source_details with source_detail_values paired with source_detail_columns. Null means absent. A cell {"v":N} is the exact string at source_value_strings[N]. Numbers including zero remain literal.',
            'evidence_scope':'Every candidate appears in rows. Following full records include all candidates from assigned/context pages and related candidates elsewhere. Other full quotes remain in the saved complete ledger; do not claim to have read them. Numeric fragments are verbatim source excerpts, not inferred facts. Do not report a paraphrase or an already indexed quantity as a new omission.',
            'rows':matrix}

    def for_chunk(self,chunk):
        pages=set(chunk.primary_unit_ids+chunk.context_unit_ids)
        selected={index for index,row in enumerate(self.rows) if pages.intersection(row.get('page_ids',[]))}
        units=[*chunk.primary_units,*chunk.context_before,*chunk.context_after]
        source_terms=terms(' '.join(unit.text for unit in units))
        ranked=[]
        for index,tokens in enumerate(self.row_terms):
            if index in selected: continue
            overlap=tokens & source_terms
            score=sum(self.weights[token] for token in overlap)
            if score>0: ranked.append((-score,self.rows[index]['candidate_id'],index))
        selected.update(index for _,_,index in sorted(ranked)[:24])
        return [self.header,*[self.rows[index] for index in sorted(selected)]]


def ledger_free_request(request):
    """Return exact non-ledger request bytes/objects and its logical ledger."""
    stripped=deepcopy(request)
    ledgers=[]
    for name in ('logical','wire'):
        found=[]
        for message in stripped.get(name,{}).get('input',[]):
            for part in message.get('content',[]):
                text=part.get('text','')
                marker='\nCurrent ledger summary:\n'
                if marker in text:
                    import json
                    before,raw=text.split(marker,1)
                    found.append(json.loads(raw))
                    part['text']=before+marker+'[SOURCE_BOUND_LEDGER_CONTEXT]'
        if len(found)!=1: return None,None
        ledgers.append(found[0])
    if ledgers[0]!=ledgers[1]: return None,None
    return stripped,ledgers[0]


def broader_review_matches(old_request,new_request):
    """Only context projection may differ; prove every source fact/index binding."""
    before,old=ledger_free_request(old_request)
    after,new=ledger_free_request(new_request)
    if before is None or before!=after or not new or not isinstance(new[0],dict): return False
    if new[0].get('view')!='complete_global_candidate_index_v1': return False
    if old and old[0].get('view')=='complete_global_candidate_index_v1':
        # A different focused view is not automatically a broader review.
        return False
    expected=FocusedLedger(old)
    if expected.header!=new[0]: return False
    lookup={row['candidate_id']:row for row in expected.rows}
    return all(row.get('candidate_id') in lookup and row==lookup[row['candidate_id']] for row in new[1:])
