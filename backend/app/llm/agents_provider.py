
import httpx

from app.llm.providers import LLMMessage, LLMProvider


class AgentsServiceProvider(LLMProvider):
    """Provider qui communique avec le service Agents via HTTP."""

    supports_structured_messages = True

    def __init__(
        self,
        base_url: str,
        endpoint: str = "/agent/chat",
        timeout_seconds: float = 90.0,
        context_window_tokens: int = 2048,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.url = f"{base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        self.timeout_seconds = timeout_seconds
        self.context_window_tokens = context_window_tokens
        self.transport = transport

    async def generate(self, prompt: str) -> str:
        return await self._post({"prompt": prompt})

    async def generate_messages(self, messages: list[LLMMessage]) -> str:
        return await self._post({"messages": messages})

    async def _post(self, payload: dict) -> str:
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self.transport,
        ) as client:
            response = await client.post(
                self.url,
                json=payload,
            )
            response.raise_for_status()

        data = response.json()
        result = data.get("response")

        if not isinstance(result, str):
            raise ValueError("Invalid response from Agents Service")

        return result
