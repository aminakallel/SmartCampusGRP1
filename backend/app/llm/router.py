from functools import lru_cache

from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.llm.agents_provider import AgentsServiceProvider
from app.llm.mock_provider import MockLLMProvider
from app.llm.ollama_provider import OllamaLLMProvider
from app.llm.schemas import LLMGenerateRequest, LLMGenerateResponse
from app.llm.service import LLMService

router = APIRouter(
    prefix="/llm",
    tags=["LLM"],
)


@lru_cache
def get_llm_service() -> LLMService:
    """Fournir une instance partagée du service LLM selon LLM_PROVIDER."""
    settings = get_settings()

    if settings.llm_provider == "agents":
        provider = AgentsServiceProvider(
            base_url=settings.agents_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
            context_window_tokens=settings.llm_context_window_tokens,
        )
    elif settings.llm_provider == "ollama":
        provider = OllamaLLMProvider(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.llm_timeout_seconds,
            num_ctx=settings.llm_context_window_tokens,
        )
    elif settings.llm_provider == "mock":
        provider = MockLLMProvider()
    else:
        raise ValueError("LLM_PROVIDER must be 'mock', 'agents', or 'ollama'")

    return LLMService(
        provider=provider,
        timeout_seconds=settings.llm_timeout_seconds,
        tokenizer_name=settings.llm_tokenizer_name,
        context_window_tokens=settings.llm_context_window_tokens,
    )


@router.post(
    "/generate",
    response_model=LLMGenerateResponse,
    summary="Generate a response using the LLM",
)
async def generate_response(
    request: LLMGenerateRequest,
    service: LLMService = Depends(get_llm_service),
) -> LLMGenerateResponse:
    response = await service.generate_response(request.prompt)
    return LLMGenerateResponse(response=response)
