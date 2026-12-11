"""FastAPI interface returning the complete versioned delivery ZIP."""

from __future__ import annotations

from io import BytesIO
import os
from pathlib import Path
import tempfile

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from artifacts import create_export_artifacts
from corpus_repository import CountryCorpusRepository
from incremental_diff import apply_incremental_counts
from config import (
    AgentModelConfiguration,
    ALLOWED_UPLOAD_EXTENSIONS,
    DEFAULT_AGENT_MODELS,
    MAX_UPLOAD_MB,
    OUTPUT_DIRECTORY,
    RULES_VERSION,
)
from orchestrator import FiveAgentPolicyMappingPipeline

app = FastAPI(title="FAO Global Roadmap Policy Mapping API", version=RULES_VERSION)


def resolve_api_key(header_key: str | None) -> str:
    key = (header_key or os.getenv("OPENAI_API_KEY", "")).strip()
    if not key:
        raise HTTPException(status_code=400, detail="OpenAI API key is required.")
    return key


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "rules_version": RULES_VERSION}


@app.post("/map")
async def map_documents(
    country: str = Form(...),
    files: list[UploadFile] = File(...),
    fresh_corpus: bool = Form(False),
    agent_1_model: str = Form(DEFAULT_AGENT_MODELS.agent_1_model),
    agent_1_reasoning: str = Form(DEFAULT_AGENT_MODELS.agent_1_reasoning),
    agent_2_model: str = Form(DEFAULT_AGENT_MODELS.agent_2_model),
    agent_2_reasoning: str = Form(DEFAULT_AGENT_MODELS.agent_2_reasoning),
    agent_3_model: str = Form(DEFAULT_AGENT_MODELS.agent_3_model),
    agent_3_reasoning: str = Form(DEFAULT_AGENT_MODELS.agent_3_reasoning),
    agent_4_model: str = Form(DEFAULT_AGENT_MODELS.agent_4_model),
    agent_4_reasoning: str = Form(DEFAULT_AGENT_MODELS.agent_4_reasoning),
    agent_5_model: str = Form(DEFAULT_AGENT_MODELS.agent_5_model),
    agent_5_reasoning: str = Form(DEFAULT_AGENT_MODELS.agent_5_reasoning),
    x_openai_api_key: str | None = Header(default=None),
):
    if not country.strip():
        raise HTTPException(status_code=400, detail="Country is required.")
    if not files:
        raise HTTPException(status_code=400, detail="At least one policy document is required.")
    api_key = resolve_api_key(x_openai_api_key)
    try:
        model_configuration = AgentModelConfiguration(
            agent_1_model=agent_1_model,
            agent_1_reasoning=agent_1_reasoning,
            agent_2_model=agent_2_model,
            agent_2_reasoning=agent_2_reasoning,
            agent_3_model=agent_3_model,
            agent_3_reasoning=agent_3_reasoning,
            agent_4_model=agent_4_model,
            agent_4_reasoning=agent_4_reasoning,
            agent_5_model=agent_5_model,
            agent_5_reasoning=agent_5_reasoning,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        with tempfile.TemporaryDirectory(prefix="policy-mapping-api-") as temporary:
            paths: list[Path] = []
            for index, upload in enumerate(files, start=1):
                filename = Path(upload.filename or f"document-{index}").name
                suffix = Path(filename).suffix.lower()
                if suffix not in ALLOWED_UPLOAD_EXTENSIONS:
                    raise HTTPException(status_code=400, detail=f"Unsupported file: {filename}")
                content = await upload.read()
                if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
                    raise HTTPException(
                        status_code=413,
                        detail=f"{filename} exceeds the {MAX_UPLOAD_MB} MB per-file limit.",
                    )
                document_dir = Path(temporary) / f"document_{index:04d}"
                document_dir.mkdir(parents=True, exist_ok=False)
                path = document_dir / filename
                path.write_bytes(content)
                paths.append(path)
            registration = CountryCorpusRepository().register(
                country=country.strip(),
                new_paths=paths,
                fresh_corpus=fresh_corpus,
            )
            def run_pipeline():
                result = FiveAgentPolicyMappingPipeline(
                    api_key=api_key,
                    model_configuration=model_configuration,
                ).process_documents(
                    policy_files=registration.corpus_paths,
                    country=country.strip(),
                )
                apply_incremental_counts(result, registration.previous_workbook)
                artifacts = create_export_artifacts(
                    result,
                    output_directory=OUTPUT_DIRECTORY,
                )
                return artifacts

            artifacts = await run_in_threadpool(run_pipeline)
        return StreamingResponse(
            BytesIO(artifacts.package_bytes),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{artifacts.package_filename}"'},
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
