"""FastAPI application entry point."""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes.health import router as health_router
from app.api.v1.etablissements import router as etablissements_router
from app.api.v1.formations import criteria_router, router as formations_router
from app.auth.router import router as auth_router
from app.catalogue_consultation.router import router as catalogue_consultation_router
from app.conversation.router import router as conversation_router
from app.conversation_memory.router import router as memory_router
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.llm.router import router as llm_router


ERROR_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API using explicit settings and a restrictive CORS policy."""
    app_settings = settings or get_settings()
    logging.basicConfig(level=app_settings.log_level.upper())

    application = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        description="Backend for the SmartCampus AI orientation platform.",
        docs_url="/docs",
        redoc_url="/redoc",
    )
    application.dependency_overrides[get_settings] = lambda: app_settings

    application.include_router(health_router)
    application.include_router(catalogue_consultation_router)
    application.include_router(formations_router, prefix="/api/v1")
    application.include_router(criteria_router, prefix="/api/v1")
    application.include_router(etablissements_router, prefix="/api/v1")
    application.include_router(memory_router, prefix="/api/v1")
    application.include_router(llm_router, prefix="/api/v1")
    application.include_router(conversation_router, prefix="/api/v1")
    application.include_router(auth_router)
    register_error_handlers(application)

    @application.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if not request.url.path.startswith("/api/v1/auth"):
            return JSONResponse(
                status_code=exc.status_code,
                content={"detail": exc.detail},
                headers=exc.headers,
            )
        message = (
            "Internal server error"
            if exc.status_code >= 500
            else str(exc.detail)
            if isinstance(exc.detail, str)
            else HTTPStatus(exc.status_code).phrase
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": ERROR_CODES.get(
                        exc.status_code, f"HTTP_{exc.status_code}"
                    ),
                    "message": message,
                }
            },
            headers=exc.headers,
        )

    if app_settings.allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.allowed_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Role", "X-Session-ID"],
        )

    @application.exception_handler(Exception)
    async def unexpected_error_handler(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        logging.getLogger(__name__).error(
            "Unhandled request error (%s)", type(exc).__name__
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    return application


app = create_app()
