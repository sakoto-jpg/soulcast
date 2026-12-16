import json
import re
from collections.abc import AsyncIterator
from typing import Any
from openai import AsyncOpenAI


class LLMAdapter:
    def __init__(self, base_url: str, api_key: str, model: str, temperature: float = 0.85):
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self._client: AsyncOpenAI | None = None

    def update_config(
        self,
        base_url: str,
        api_key: str,
        model: str,
        temperature: float,
    ) -> None:
        if base_url != self.base_url or api_key != self.api_key:
            self._client = None
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.temperature = temperature

    def _get_client(self) -> AsyncOpenAI:
        if not self.api_key:
            raise RuntimeError("LLM_API_KEY 未配置，请在 .env 中填入你的 DeepSeek / OpenAI API Key。")
        if self._client is None:
            self._client = AsyncOpenAI(base_url=self.base_url, api_key=self.api_key)
        return self._client

    async def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float | None = None,
        max_tokens: int = 512,
    ) -> str:
        client = self._get_client()
        resp = await client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=max_tokens,
        )
        content = resp.choices[0].message.content or ""
        return content.strip()

    async def chat_stream(
        self,
        messages: list[dict[str, str]],
        temperature: float | None = None,
        max_tokens: int = 512,
    ) -> AsyncIterator[str]:
        client = self._get_client()
        stream = await client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    async def chat_json(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> dict[str, Any]:
        raw = await self.chat(messages=messages, temperature=temperature, max_tokens=max_tokens)
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
            if match:
                return json.loads(match.group(0))
            raise
