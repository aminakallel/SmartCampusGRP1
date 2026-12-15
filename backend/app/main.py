"""FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
import time
from http import HTTPStatus
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.cors import CORSMiddleware

from app.api.routes.conversation_attachment import router as conversation_attachment_router
from app.api.routes.guest_sessions import router as guest_sessions_router
from app.api.routes.health import router as health_router
from app.api.v1.etablissements import router as etablissements_router
from app.api.v1.formations import criteria_router, router as formations_router
from app.auth.router import router as auth_router
from app.catalogue_consultation.router import router as catalogue_router
from app.conversation.router import router as conversation_router
from app.conversation_memory.router import router as memory_router
from app.core.config import Settings, get_settings
from app.core.errors import AppError, validation_message
from app.documents.router import router as documents_router
from app.llm.router import router as llm_router
from app.web_sources.router import (
    get_web_indexing_service,
    router as web_sources_router,
)
from app.web_sources.scheduler import WeeklyWebSourceScheduler

ERROR_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    500: "INTERNAL_SERVER_ERROR",
    502: "BAD_GATEWAY",
    503: "SERVICE_UNAVAILABLE",
    504: "GATEWAY_TIMEOUT",
}

CATALOGUE_ADMIN_PREFIXES = (
    "/api/v1/formations",
    "/api/v1/criteres",
    "/api/v1/etablissements",
)


def error_response(
    status_code: int,
    message: str,
    *,
    code: str | None = None,
    details: dict | list | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Return errors using the shared SA-5 JSON envelope."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code or ERROR_CODES.get(status_code, f"HTTP_{status_code}"),
                "message": message,
                "details": details if details is not None else {},
            }
        },
        headers=headers,
    )
def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the unified FastAPI application and wire all domain routers."""
    app_settings = settings or get_settings()
    logging.basicConfig(level=app_settings.log_level.upper())

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        scheduler = None
        try:
            if app_settings.web_index_scheduler_active:
                scheduler = WeeklyWebSourceScheduler(
                    app_settings,
                    service_factory=get_web_indexing_service,
                )
                application.state.web_source_scheduler = scheduler
                try:
                    scheduler.start()
                except Exception as error:
                    logging.getLogger(__name__).error(
                        "Could not start weekly web-source scheduler (%s).",
                        type(error).__name__,
                    )
                    raise
            else:
                application.state.web_source_scheduler = None
            yield
        finally:
            if scheduler is not None:
                await scheduler.shutdown()

    application = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        description="Backend unifié de la plateforme d'orientation SmartCampus AI.",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )
    application.dependency_overrides[get_settings] = lambda: app_settings

    # Santé & observabilité
    application.include_router(health_router)

    # Authentification, sessions visiteur & rattachement (SA-25, SA-28, SA-29)
    application.include_router(auth_router)
    application.include_router(guest_sessions_router)
    application.include_router(conversation_attachment_router)
    application.include_router(documents_router, prefix="/api/v1")
    application.include_router(web_sources_router, prefix="/api/v1")

    # Catalogue public & administration (SA-20, SA-21, SA-22)
    application.include_router(catalogue_router)
    application.include_router(formations_router, prefix="/api/v1")
    application.include_router(criteria_router, prefix="/api/v1")
    application.include_router(etablissements_router, prefix="/api/v1")

    # Conversation, mémoire temporaire & service LLM (SA-26, SA-36, SA-37)
    application.include_router(memory_router, prefix="/api/v1")
    application.include_router(conversation_router, prefix="/api/v1")
    application.include_router(llm_router, prefix="/api/v1")

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
        logging.getLogger("smartcampus.access").info(
            "%s %s -> %s (%.2f ms) [req=%s]",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            request_id,
        )
        return response

    if app_settings.allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.allowed_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Session-ID", "X-Role"],
        )

    @application.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        return error_response(exc.status_code, exc.message, code=exc.code)

    @application.exception_handler(StarletteHTTPException)
    async def http_error_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code >= 500 and exc.status_code != 503:
            message = "Internal server error"
        elif isinstance(exc.detail, str):
            message = exc.detail
        else:
            message = HTTPStatus(exc.status_code).phrase
        return error_response(exc.status_code, message, headers=exc.headers)

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Omit submitted input/context: validation errors can contain passwords or tokens.
        details = [
            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        message = "Request validation failed"
        if request.url.path.startswith(CATALOGUE_ADMIN_PREFIXES):
            message = "; ".join(
                ".".join(str(part) for part in err["loc"] if part != "body")
                + ": "
                + validation_message(err)
                for err in exc.errors()
            )
        return error_response(422, message, details=details)

    @application.exception_handler(Exception)
    async def unexpected_error_handler(_request: Request, exc: Exception) -> JSONResponse:
        # Do not log exception text or request URLs; either may contain user-supplied secrets.
        logging.getLogger(__name__).error("Unhandled request error (%s)", type(exc).__name__)
        return error_response(500, "Internal server error")

    return application


app = create_app()
