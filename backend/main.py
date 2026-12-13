"""FastAPI entrypoint for the RenewIQ Procurement Intelligence Backend (Phase 3)."""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Header, Path as PathParam, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from renewal_solver_hardened import RenewalValidationError  # noqa: E402

from backend.app.config import (  # noqa: E402
    ADMIN_DEMO_SCOPE_HEADER,
    ADMIN_DEMO_SCOPE_VALUE,
    ALLOWED_ADMIN_CLIENT_HOSTS,
    APP_NAME,
    APP_VERSION,
    CORS_ALLOW_ORIGINS,
    DEFAULT_HOST,
    DEFAULT_PORT,
)
from backend.app.registry import (  # noqa: E402
    AuthorizationDeniedError,
    DatasetSelectionError,
    EngineRegistry,
    QuestionNotFoundError,
)
from backend.app.schemas import (  # noqa: E402
    ActionDraftResponse,
    AdminViewerListResponse,
    DatasetListResponse,
    ErrorResponse,
    EventEnvelopeRequest,
    EventIngestResponse,
    EvidenceResponse,
    ExplainResponse,
    HealthResponse,
    QuestionDetailResponse,
    QuestionListResponse,
    SummaryResponse,
    TimelineResponse,
    ViewerSessionResponse,
)
from backend.app.services import (  # noqa: E402
    draft_service,
    engine_service,
    evidence_service,
    summary_service,
)

logger = logging.getLogger("renewiq.api")


def create_app(registry: EngineRegistry | None = None) -> FastAPI:
    """Create and configure the FastAPI application with an isolated EngineRegistry."""
    active_registry = registry if registry is not None else EngineRegistry()

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description=(
            "Offline FastAPI backend exposing RenewIQ's verified deterministic "
            "HardenedRenewalEngine and pipeline_runner v1.0 event ingestion."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    app.state.registry = active_registry

    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ALLOW_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept", ADMIN_DEMO_SCOPE_HEADER],
    )

    @app.middleware("http")
    async def _ensure_utf8_json_charset(request: Request, call_next):
        response = await call_next(request)
        ctype = response.headers.get("content-type", "")
        if ctype.startswith("application/json") and "charset=" not in ctype.lower():
            response.headers["content-type"] = "application/json; charset=utf-8"
        return response

    @app.exception_handler(DatasetSelectionError)
    async def _handle_invalid_dataset(_: Request, exc: DatasetSelectionError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=ErrorResponse(
                error="invalid_dataset",
                detail=str(exc),
                code="INVALID_DATASET",
            ).model_dump(),
        )

    @app.exception_handler(QuestionNotFoundError)
    async def _handle_missing_question(_: Request, exc: QuestionNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content=ErrorResponse(
                error="question_not_found",
                detail=str(exc),
                code="QUESTION_NOT_FOUND",
            ).model_dump(),
        )

    @app.exception_handler(AuthorizationDeniedError)
    async def _handle_access_denied(_: Request, exc: AuthorizationDeniedError) -> JSONResponse:
        return JSONResponse(
            status_code=403,
            content=ErrorResponse(
                error="access_denied",
                detail=str(exc),
                code="ACCESS_DENIED",
            ).model_dump(),
        )

    @app.exception_handler(engine_service.EventRejectionError)
    async def _handle_event_rejected(
        _: Request, exc: engine_service.EventRejectionError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                error="event_rejected",
                detail=str(exc),
                code="EVENT_REJECTED",
            ).model_dump(),
        )

    @app.exception_handler(RenewalValidationError)
    async def _handle_validation_error(_: Request, exc: RenewalValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                error="validation_error",
                detail=str(exc),
                code="VALIDATION_ERROR",
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Format concise error messages without leaking internal code paths.
        parts = []
        for err in exc.errors():
            loc = ".".join(str(x) for x in err.get("loc", ()))
            parts.append(f"{loc}: {err.get('msg')}")
        detail = "; ".join(parts) if parts else "Invalid request parameters"
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                error="request_validation_error",
                detail=detail,
                code="REQUEST_VALIDATION_ERROR",
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled backend error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=ErrorResponse(
                error="internal_server_error",
                detail="An internal error occurred while processing the request.",
                code="INTERNAL_ERROR",
            ).model_dump(),
        )

    @app.get(
        "/api/health",
        response_model=HealthResponse,
        tags=["System"],
        summary="Backend readiness and loaded dataset status",
    )
    def health() -> dict:
        return engine_service.get_health(app.state.registry)

    @app.get(
        "/api/datasets",
        response_model=DatasetListResponse,
        tags=["Datasets"],
        summary="List allowlisted datasets and actual record/question counts",
    )
    def datasets() -> dict:
        return engine_service.list_datasets(app.state.registry)

    @app.get(
        "/api/summary",
        response_model=SummaryResponse,
        tags=["Procurement"],
        summary="Viewer- and organization-scoped procurement metrics from authorized snapshots",
        responses={400: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    )
    def summary(
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
        org: Annotated[
            str | None,
            Query(min_length=1, max_length=64, description="Required caller organization ID"),
        ] = None,
        viewer: Annotated[
            str | None,
            Query(min_length=1, max_length=64, description="Required caller viewer staff ID"),
        ] = None,
    ) -> dict:
        if org is None or not org.strip() or viewer is None or not viewer.strip():
            raise AuthorizationDeniedError(
                "Ordinary user summary requires explicit 'org' and 'viewer' parameters."
            )
        return summary_service.get_viewer_summary(
            app.state.registry,
            dataset,
            org=org.strip(),
            viewer=viewer.strip(),
        )

    def _require_admin_operator(request: Request, x_renewiq_admin_scope: str | None) -> None:
        client_host = request.client.host if request.client else None
        if client_host is not None and client_host not in ALLOWED_ADMIN_CLIENT_HOSTS:
            raise AuthorizationDeniedError(
                "Administrative endpoint is restricted to local loopback operators."
            )
        if x_renewiq_admin_scope != ADMIN_DEMO_SCOPE_VALUE:
            raise AuthorizationDeniedError(
                f"Administrative endpoint requires explicit {ADMIN_DEMO_SCOPE_HEADER} header."
            )

    @app.get(
        "/api/viewer/context",
        response_model=ViewerSessionResponse,
        tags=["Procurement"],
        summary="Single active ordinary viewer session context (never exposes other users)",
        responses={400: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    )
    def viewer_context(
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
        org: Annotated[
            str | None,
            Query(min_length=1, max_length=64, description="Optional caller organization ID"),
        ] = None,
        viewer: Annotated[
            str | None,
            Query(min_length=1, max_length=64, description="Optional caller viewer staff ID"),
        ] = None,
    ) -> dict:
        return engine_service.get_viewer_context(
            app.state.registry,
            dataset,
            org=org.strip() if org else None,
            viewer=viewer.strip() if viewer else None,
        )

    @app.get(
        "/api/admin/summary",
        response_model=SummaryResponse,
        tags=["Demo Admin"],
        summary="Local hackathon operator aggregate across authorized dataset snapshots",
        responses={400: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    )
    def admin_summary(
        request: Request,
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
        x_renewiq_admin_scope: Annotated[
            str | None,
            Header(
                alias=ADMIN_DEMO_SCOPE_HEADER,
                description="Explicit local operator boundary header required for admin summary",
            ),
        ] = None,
    ) -> dict:
        _require_admin_operator(request, x_renewiq_admin_scope)
        return summary_service.get_admin_summary(app.state.registry, dataset)

    @app.get(
        "/api/admin/viewers",
        response_model=AdminViewerListResponse,
        tags=["Demo Admin"],
        summary="Paginated full viewer directory restricted strictly to local demo operators",
        responses={400: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    )
    def admin_viewers(
        request: Request,
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
        limit: Annotated[int, Query(ge=1, le=200, description="Viewers per page")] = 50,
        offset: Annotated[int, Query(ge=0, description="Zero-based viewer page offset")] = 0,
        org: Annotated[
            str | None, Query(min_length=1, max_length=64, description="Optional org isolation filter")
        ] = None,
        search: Annotated[
            str | None, Query(min_length=1, max_length=64, description="Optional viewer/name/role search")
        ] = None,
        x_renewiq_admin_scope: Annotated[
            str | None,
            Header(
                alias=ADMIN_DEMO_SCOPE_HEADER,
                description="Explicit local operator boundary header required for viewer directory",
            ),
        ] = None,
    ) -> dict:
        _require_admin_operator(request, x_renewiq_admin_scope)
        return engine_service.list_admin_viewers(
            app.state.registry,
            dataset,
            limit=limit,
            offset=offset,
            org=org.strip() if org else None,
            search=search,
        )

    @app.get(
        "/api/questions",
        response_model=QuestionListResponse,
        tags=["Questions"],
        summary="Dataset-wide filtered, stably sorted, paginated question listing",
        responses={400: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    )
    def questions(
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
        limit: Annotated[int, Query(ge=1, le=500, description="Maximum questions per page")] = 50,
        offset: Annotated[int, Query(ge=0, description="Zero-based page offset")] = 0,
        task: Annotated[
            str | None, Query(min_length=1, max_length=64, description="Optional task ID filter")
        ] = None,
        org: Annotated[
            str | None, Query(min_length=1, max_length=64, description="Optional caller organization scope")
        ] = None,
        viewer: Annotated[
            str | None, Query(min_length=1, max_length=64, description="Optional caller viewer scope")
        ] = None,
        action: Annotated[
            Literal["request_hold", "review_price", "pause_contact", "escalate", "closed"] | None,
            Query(description="Filter by engine next.action"),
        ] = None,
        state: Annotated[
            Literal["open", "late", "overdue", "reserved", "expired"] | None,
            Query(description="Filter by engine followup.state"),
        ] = None,
        risk: Annotated[
            Literal["over_limit", "within_limit", "missing_price_or_policy"] | None,
            Query(description="Filter by engine financial risk"),
        ] = None,
        authorized: Annotated[
            bool | None, Query(description="Filter by viewer room authorization")
        ] = None,
        search: Annotated[
            str | None, Query(min_length=1, max_length=120, description="Search authorized prompt/ID/task/owner")
        ] = None,
        sort_by: Annotated[
            Literal["default", "at", "id", "task", "action", "state", "risk", "authorized"],
            Query(description="Stable sort field"),
        ] = "default",
        sort_dir: Annotated[Literal["asc", "desc"], Query(description="Sort direction")] = "asc",
    ) -> dict:
        return engine_service.list_questions(
            app.state.registry,
            dataset,
            limit=limit,
            offset=offset,
            task_id=task,
            org=org.strip() if org else None,
            viewer=viewer.strip() if viewer else None,
            action=action,
            state=state,
            risk=risk,
            authorized_only=authorized,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )

    @app.get(
        "/api/questions/{question_id}",
        response_model=QuestionDetailResponse,
        tags=["Questions"],
        summary="Individual five-group decision from HardenedRenewalEngine",
        responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def question_detail(
        question_id: Annotated[str, PathParam(min_length=1, max_length=64)],
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
    ) -> dict:
        return engine_service.get_question_decision(app.state.registry, dataset, question_id)

    @app.get(
        "/api/questions/{question_id}/evidence",
        response_model=EvidenceResponse,
        tags=["Questions"],
        summary="Authorized source records and shared solver explanation claims",
        responses={
            400: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
        },
    )
    def question_evidence(
        question_id: Annotated[str, PathParam(min_length=1, max_length=64)],
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
    ) -> dict:
        return evidence_service.get_question_evidence(app.state.registry, dataset, question_id)

    @app.get(
        "/api/questions/{question_id}/explain",
        response_model=ExplainResponse,
        tags=["Questions"],
        summary="Structured solver decision trace with qualifying and rejected candidates",
        responses={
            400: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
        },
    )
    def question_explain(
        question_id: Annotated[str, PathParam(min_length=1, max_length=64)],
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
    ) -> dict:
        return evidence_service.get_question_explain(app.state.registry, dataset, question_id)

    @app.get(
        "/api/questions/{question_id}/draft",
        response_model=ActionDraftResponse,
        tags=["Questions"],
        summary="Deterministic non-binding action preview and safe supplier draft",
        responses={
            400: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
        },
    )
    def question_draft(
        question_id: Annotated[str, PathParam(min_length=1, max_length=64)],
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
    ) -> dict:
        return draft_service.get_action_draft(app.state.registry, dataset, question_id)

    @app.get(
        "/api/questions/{question_id}/timeline",
        response_model=TimelineResponse,
        tags=["Questions"],
        summary="Chronological task/room timeline annotated relative to question time",
        responses={
            400: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
        },
    )
    def question_timeline(
        question_id: Annotated[str, PathParam(min_length=1, max_length=64)],
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
    ) -> dict:
        return evidence_service.get_question_timeline(app.state.registry, dataset, question_id)

    @app.post(
        "/api/events",
        response_model=EventIngestResponse,
        tags=["Events"],
        summary="Atomically ingest a pipeline_runner v1.0 event envelope in memory",
        responses={400: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    )
    def post_event(
        envelope: EventEnvelopeRequest,
        dataset: Annotated[
            str, Query(min_length=1, max_length=32, description="Dataset preset: 'pilot' or 'rollout'")
        ] = "pilot",
    ) -> dict:
        return engine_service.ingest_event(
            app.state.registry,
            dataset,
            envelope.model_dump(exclude_none=False),
        )

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host=DEFAULT_HOST, port=DEFAULT_PORT, reload=False)
