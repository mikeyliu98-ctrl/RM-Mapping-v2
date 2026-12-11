"""Per-candidate reviews bound to original provider receipts and source pixels.

Only actual recorded assessments may be reused. Missing judgments are never
invented, and a successful HTTP/schema response alone is not a complete review.
"""
from copy import deepcopy
import json
from pathlib import Path
import threading

from policy_mapping_v2.workflow.storage import saved_path, saved_records, atomic_record, digest, read_json


def request_candidates(request, *, include_source_table=False, include_origin=False):
    """Decode both the previous shared-catalogue request and the new singleton."""
    shared = {}
    for message in request.get('logical',{}).get('input',[]):
        for part in message.get('content',[]):
            text=part.get('text','')
            if not text:continue
            marker='\nShared complete Roadmap criteria:\n'
            if marker in text:
                text,tail=text.split(marker,1)
                parsed_shared,_=json.JSONDecoder().raw_decode(tail)
                if isinstance(parsed_shared, dict):
                    shared.update(parsed_shared)
            for i,char in enumerate(text):
                if char not in '[{':continue
                try:value,_=json.JSONDecoder().raw_decode(text[i:])
                except ValueError:continue
                values=value if isinstance(value,list) else [value]
                if not values or not all(isinstance(v,dict) and 'candidate' in v for v in values):continue
                result=[]
                for item in values:
                    options=item.get('roadmap_options')
                    if options is None:
                        options=[shared[n] for n in item.get('roadmap_option_numbers',[])]
                    entry = (item['candidate'], options)
                    if include_source_table:
                        entry = (*entry, item.get('source_table_commitment') or item.get('source_clause_context'))
                    if include_origin:
                        entry = (*entry, item.get('original_response_sha256'))
                    result.append(entry)
                return result
    raise ValueError('Saved matching request has no source-bound candidate inventory')


def canonical_review(raw, options, target=False):
    """Recover container/order errors only when every actual judgment exists."""
    from policy_mapping_v2.matching.matching_v28 import ActionReview, TargetReview, SpecificTest, check_review
    value=deepcopy(raw)
    # New canonical multi-Other reviews are already explicit; never reconstruct
    # a missing alternative from an older single-Other receipt.
    if value.get('other_tests'):
        cls=TargetReview if target else ActionReview
        review=cls.model_validate(value)
        check_review(review,options)
        return review
    expected={r['roadmap_action_number'] for r in options if not r.get('domain_other_action')}
    other=next(r['roadmap_action_number'] for r in options if r.get('domain_other_action'))
    tests=value['specific_tests']
    if isinstance(tests,dict):
        tests=[{'roadmap_action_number':n.removeprefix('rm_'),**v} for n,v in tests.items()]
    known={}
    for test in tests:
        n=test['roadmap_action_number']
        if n in known and known[n]!=test:
            raise ValueError('Conflicting duplicate assessments in saved response')
        known[n]=test
    assigned=expected|{other}
    if set(known)-assigned:
        raise ValueError('Saved review assessed unassigned Roadmap Actions')
    if not expected<=set(known):
        raise ValueError('Saved response lacks required specific judgments')
    fallback=value.get('other_test')
    if other in known:
        if fallback is not None and fallback!=known[other]:
            raise ValueError('Conflicting saved Other assessments')
        fallback=known[other]
    survivors={n for n in expected if known[n]['survives']}
    if survivors:
        # A rejected Other assessment was unnecessary; no supporting decision is
        # changed. A surviving Other competes with specifics and is not reusable.
        if fallback is not None and fallback['survives']:
            raise ValueError('Saved Other contradicts surviving specific judgments')
        fallback=None
    cls=TargetReview if target else ActionReview
    ordered=[r['roadmap_action_number'] for r in options if not r.get('domain_other_action')]
    review=cls(decision=value['decision'],specific_tests=[known[n] for n in ordered],other_test=fallback)
    check_review(review,options)
    return review


class MatchingCheckpoints:
    def __init__(self,factory):
        self.factory=factory
        self.root=Path(factory.run_dir).resolve()
        self.directory=self.root/'checkpoints/matching'
        self.lock=threading.RLock()
        self._index=None

    def signature(self,candidate,options,target,source_id,*,source_table=None):
        from policy_mapping_v2.extraction.table_context import header_links
        from policy_mapping_v2.evidence.table_routing import tables, table_mode
        ids = set(candidate.source_unit_ids) | set(candidate.document_context_page_ids)
        with self.factory._lock:
            catalogue = self.factory.pages
            for page_id in candidate.source_unit_ids:
                if page_id not in catalogue:
                    raise ValueError('Matching source page unavailable')
                ids.update(link['context_page_id'] for link in header_links(catalogue[page_id]['metadata']))
            pages = {page_id: deepcopy(catalogue.get(page_id)) for page_id in ids}
        evidence=[]
        for identity in sorted(ids):
            page=pages.get(identity)
            if not page or page.get('source_id')!=source_id:
                raise ValueError('Matching checkpoint context belongs to another source')
            metadata=page['metadata']; image=page.get('image_path')
            pixels=digest(Path(image).read_bytes()) if image else None
            expected=metadata.get('table_image_sha256') or metadata.get('policy_image_sha256')
            if expected and pixels!=expected:
                raise ValueError('Matching checkpoint source pixels changed')
            evidence.append({'page_id':identity,'pdf_page':page['actual_pdf_page'],
                'pdf_sha256':metadata.get('pdf_sha256'),'image_sha256':pixels,
                'text_sha256':None if table_mode(self.factory.settings) and tables(metadata)
                    else digest(page.get('source_text','')),
                'headers':header_links(metadata)})
        return digest({'version':'single-v3','candidate':candidate.model_dump(mode='json'),
            'options':options,'target':target,'source_id':source_id,'evidence':evidence,
            **({'source_clause_context': source_table}
               if source_table and source_table.get('kind') in {'legislative_clause', 'prose_programme'} else {}),
            'profile_sha256':self.factory.profile['sha256'],
            'parameters':self.factory.settings['agents']['agent4' if target else 'agent3']})

    def _bound(self,path,candidate,options,target,source_id,*,source_table=None,historical=False,
               incomplete=False, original=None):
        from policy_mapping_v2.workflow.policy_cache import parse_saved_response
        from policy_mapping_v2.matching.matching_v28 import (
            DomainActionMatchingOutput,
            DomainTargetMatchingOutput,
            as_review,
            assessment_repair_model,
            check_review,
            complete_assessments,
            single_review_model,
        )
        path=Path(path).resolve()
        if self.root not in path.parents:
            raise ValueError('Matching receipt escaped its workflow')
        call=read_json(path)
        if call.get('status')!='succeeded' or call.get('source_id')!=source_id:
            raise ValueError('Saved review is not a successful same-source receipt')
        params=self.factory.settings['agents']['agent4' if target else 'agent3']
        if call.get('profile_sha256')!=self.factory.profile['sha256'] or call.get('parameters')!=params:
            raise ValueError('Saved matching profile or model parameters differ')
        base=path.parent.parent
        input_path=(base/call['input_file']).resolve()
        if base not in input_path.parents:
            raise ValueError('Matching input escaped its frozen history')
        request=read_json(input_path)
        if digest(request)!=call['input_sha256']:
            raise ValueError('Saved matching input changed')
        wanted=candidate.model_dump(mode='json')
        payload=request_candidates(request, include_source_table=True, include_origin=True)
        entry=next((item for item in payload if item[0].get('candidate_id')==candidate.candidate_id),None)
        if entry is None or digest(entry[0])!=digest(wanted):
            raise ValueError('Saved matching candidate fields differ')
        expected_options = options
        origin_proof = None
        if original is not None:
            review, origin_proof = self._bound(original,candidate,options,target,source_id,
                source_table=source_table,historical=True,incomplete=True)
            missing = check_review(review, options, check_components=False)
            expected_options = [item for item in options if item['roadmap_action_number'] in missing]
            if entry[3] != origin_proof['response_sha256']:
                raise ValueError('Focused assessment does not bind to the original response')
        if entry[1]!=expected_options:
            raise ValueError('Saved matching criteria inventory differs')
        if entry[2] != source_table:
            raise ValueError('Saved matching source context differs')
        if historical or original is not None:
            self._verify_historical_evidence(request, candidate, source_id)
        name=call.get('schema_name','')
        if original is not None:
            model = assessment_repair_model(candidate.candidate_id, missing)
            if model.__name__ != name:
                raise ValueError('Focused assessment has a different scope')
            parsed = parse_saved_response(call, model)
            if parsed is None:
                raise ValueError('Focused assessment response could not be reparsed')
            review = complete_assessments(review, parsed[0], options)
        elif name in {'DomainActionMatchingOutput','DomainTargetMatchingOutput'} and not incomplete:
            model=DomainTargetMatchingOutput if target else DomainActionMatchingOutput
            parsed=parse_saved_response(call,model)
            if parsed is None:raise ValueError('Original provider response could not be reparsed')
            reviews=[r.model_dump(mode='json') for r in parsed[0].reviews
                     if r.decision.candidate_id==candidate.candidate_id]
            if len(reviews)!=1:raise ValueError('Saved review candidate inventory is ambiguous')
            review = canonical_review(reviews[0], options, target)
        elif name.startswith('SingleTargetMatching_' if target else 'SingleActionMatching_'):
            for revision in (8, 7, 6, 5, 4, 3, 2):
                try:
                    model = single_review_model(candidate.candidate_id, options, target, revision=revision)
                except ValueError:
                    continue
                if name == model.__name__:
                    break
            else:
                raise ValueError('Unrecognized saved singleton matching schema')
            parsed=parse_saved_response(call,model)
            if parsed is None:raise ValueError('Original singleton response could not be reparsed')
            if incomplete:
                if revision != 4:
                    raise ValueError('Focused repair requires a legacy singleton review')
                review = as_review(parsed[0], target)
                if not check_review(review, options, check_components=False):
                    raise ValueError('Saved review has no missing component assessment')
            elif revision == 2:
                review = canonical_review(parsed[0].model_dump(mode='json'), options, target)
            else:
                review=as_review(parsed[0],target)
                check_review(review, options, allow_other_secondary=(revision >= 7),
                             expected_candidate_id=candidate.candidate_id)
        else:
            raise ValueError('Receipt is not a supported matching review')
        proof = {
            'call_file':str(path),'call_sha256':digest(path.read_bytes()),
            'input_sha256':call['input_sha256'],'response_sha256':digest(call['response'])}
        if origin_proof is not None:
            proof['original_review'] = origin_proof
        return review, proof

    def _verify_historical_evidence(self, request, candidate, source_id):
        """Require the same contextual text, header links and original image bytes."""
        def evidence(messages):
            prefixes = ('Complete same-document source pages', 'Same-document table-header evidence.',
                        'Verified document publication or adoption year', 'Locked document status.')
            return [part for message in messages for part in message.get('content', [])
                    if part.get('type') == 'input_image' or part.get('text', '').startswith(prefixes)]

        saved = evidence(request['logical']['input'])
        current = evidence(self.factory._prepare_input([], {
            'source_id': source_id, 'page_ids': candidate.source_unit_ids,
            'state_before': candidate.model_dump(mode='json'),
        }))
        if not saved or saved != current:
            raise ValueError('Historical matching source text, headers or images differ')

    def _history(self):
        if self._index is None:
            index={}
            history=self.root/'inputs/policy-recovery'
            records = [(path, read_json(path)) for path in saved_records(history, 'calls/*.json', recursive=True)]
            for path, call in sorted(records,key=lambda item:item[1].get('started_at',''),reverse=True):
                if call.get('stage') not in {'agent_3_action_matching','agent_4_target_matching'}:continue
                if call.get('status')!='succeeded':continue
                parsed = call.get('parsed_response') or {}
                for review in parsed.get('reviews', [parsed] if 'decision' in parsed else []):
                    identity=review.get('decision',{}).get('candidate_id')
                    if identity:index.setdefault(identity,[]).append(path)
            self._index=index
        return self._index

    def find(self,candidate,options,target,source_id,*,source_table=None):
        signature=self.signature(candidate,options,target,source_id,source_table=source_table)
        path = saved_path(self.directory / (signature + '.json'))
        if path.is_file():
            record=read_json(path)
            if record.get('signature')!=signature:
                raise ValueError('Matching checkpoint signature changed')
            proof=record['receipt']
            if digest(Path(proof['call_file']).read_bytes())!=proof['call_sha256']:
                raise ValueError('Matching receipt changed after checkpointing')
            origin = proof.get('original_review', {}).get('call_file')
            review,bound=self._bound(proof['call_file'],candidate,options,target,source_id,
                                     source_table=source_table,original=origin)
            if bound!=proof or digest(review.model_dump(mode='json'))!=record['review_sha256']:
                raise ValueError('Matching checkpoint no longer matches its provider receipt')
            self._reused(candidate,source_id,bound,'same-run checkpoint')
            return review
        with self.lock:
            paths=list(self._history().get(candidate.candidate_id,[]))
        for historical in paths:
            try:review,proof=self._bound(historical,candidate,options,target,source_id,
                                        source_table=source_table,historical=True)
            except ValueError:continue
            self._write(signature,review,proof)
            self._reused(candidate,source_id,proof,'frozen historical candidate review')
            return review
        return None

    def incomplete(self,candidate,options,target,source_id,*,source_table=None):
        with self.lock:
            paths = list(self._history().get(candidate.candidate_id, []))
        for path in paths:
            try:
                return self._bound(path,candidate,options,target,source_id,
                    source_table=source_table,historical=True,incomplete=True)
            except ValueError:
                continue
        return None

    def _write(self,signature,review,receipt):
        atomic_record(self.directory/(signature+'.md'),{'version':'single-v3','signature':signature,
            'review_sha256':digest(review.model_dump(mode='json')),'receipt':receipt})

    def save(self,candidate,options,target,source_id,review,receipt,*,source_table=None,original=None):
        bound,proof=self._bound(receipt['call_file'],candidate,options,target,source_id,
                               source_table=source_table,original=original)
        if bound.model_dump(mode='json')!=review.model_dump(mode='json'):
            raise ValueError('Matching checkpoint differs from its original model response')
        self._write(self.signature(candidate,options,target,source_id,source_table=source_table),bound,proof)

    def _reused(self,candidate,source_id,proof,kind):
        self.factory.logger.log_event(pipeline_stage='roadmap_retrieval',event_type='MATCH_REVIEW_REUSED',
            status='REUSED',source_id=source_id,candidate_ids=[candidate.candidate_id],
            summary='Reused one fully verified candidate review without a provider request.',
            payload={'kind':kind,'receipt':proof,'new_api_calls':0})
