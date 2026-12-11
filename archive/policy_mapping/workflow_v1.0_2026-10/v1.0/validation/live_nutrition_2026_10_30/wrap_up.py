"""Export saved, adjudicated rows without further model calls; retain partial status."""
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from policy_mapping_workflow.storage import read_json,atomic_json,utc_now,file_digest
from policy_mapping_workflow.bridge import load_mapping
from schemas import PipelineAuditReport,PolicyMappingResult,OmissionAuditRecord,ChunkAuditRecord,ReconciliationAssertion
from artifacts import create_export_artifacts
from audit_logging import PipelineAuditLogger
from reconciliation import run_reconciliation
HERE=Path(__file__).resolve().parent
p=Path(read_json(HERE/'run-location.json')['directory'])
manifest=read_json(p/'manifest.json');config=read_json(p/'configuration.json')
checkpoint=p/'stages/closure/attempt-0001/artifacts/omission-checkpoints/D001/pass-03.json'
data=read_json(checkpoint);mapping=load_mapping(data['mapping'])
record=mapping.extraction.runtime.record;review=mapping.extraction.runtime.review
reason='User stopped further processing. Three complete omission-review rounds found additional candidates; stable omission closure remains unproven. Five PDF pages retain content-preparation uncertainty. This workbook contains only saved, adjudicated policy rows.'
assertions,coverage,_=run_reconciliation(manifest=[record],authoritative_count=1,
 action_rows=mapping.action_rows,target_rows=mapping.target_rows,document_reviews=[review],relationships={},
 extraction_validation_decisions=mapping.extraction.extraction_decisions,
 action_match_decisions=mapping.action_matches,target_match_decisions=mapping.target_matches,
 mapping_validation_decisions=mapping.mapping_validations)
assertions.append(ReconciliationAssertion(name='stable omission closure proven',passed=False,detail=reason))
logger=PipelineAuditLogger(run_id=manifest['run_id']+'-partial-export',started_at_utc=manifest['created_at'])
logger.log_event(pipeline_stage='artifact_export',event_type='SAVED_CHECKPOINT_PARTIAL_EXPORT',status='PARTIAL',summary=reason,
 payload={'source_checkpoint':str(checkpoint),'source_checkpoint_sha256':file_digest(checkpoint),
 'full_historical_journal':str(p/'logbook.jsonl'),'historical_request_receipts':str(p/'calls'),
 'original_run_manifest_unchanged':True,'new_api_requests':0})
report=PipelineAuditReport(run_id=logger.run_id,country='Ethiopia',rules_version=read_json(p/'profile/profile.json')['rules_version'],methodology_version=read_json(p/'profile/profile.json')['methodology_version'],
 model_configuration={key:str(value.get('model','')) for key,value in config['settings']['agents'].items()},
 terminology_service_mode='saved_same_document_and_versioned_cache',started_at_utc=manifest['created_at'],completed_at_utc=utc_now(),
 authoritative_in_scope_file_count=1,n_corpus=1,manifest_locked=True,complete_export=False,partial_reason=reason,
 manifest=[record],document_reviews=[review],candidate_ledger=[item.model_dump(mode='json') for item in [*mapping.extraction.actions,*mapping.extraction.targets]],
 chunk_audit=[ChunkAuditRecord.model_validate(row) for row in data['chunk_audit']],
 extraction_validation_decisions=mapping.extraction.extraction_decisions,action_match_decisions=mapping.action_matches,
 target_match_decisions=mapping.target_matches,mapping_validation_decisions=mapping.mapping_validations,
 omission_audits=[OmissionAuditRecord.model_validate(row) for row in data['omission_audits']],
 reconciliation_assertions=assertions,coverage=coverage,
 counts={'total_policy_documents':1,'policy_actions_rows':len(mapping.action_rows),'policy_targets_rows':len(mapping.target_rows)})
result=PolicyMappingResult(policy_actions=mapping.action_rows,policy_targets=mapping.target_rows,audit_report=report,system_audit_log=logger.snapshot())
out=p/'partial-delivery-final';artifacts=create_export_artifacts(result,output_directory=out)
atomic_json(out/'policy-mapping-result.json',result.model_dump(mode='json'))
summary={'status':'partial_stopped_by_user','reason':reason,'new_api_requests':0,
 'workbook':str(out/artifacts.workbook_filename),'package':str(out/artifacts.package_filename),
 'validated_counts':artifacts.validated_counts,'source_pages_screened':106,'omission_rounds':3,
 'checkpoint_sha256':file_digest(checkpoint),'completed_at':utc_now()}
atomic_json(HERE/'wrap-up.json',summary)
print(json.dumps(summary,indent=2),flush=True)
