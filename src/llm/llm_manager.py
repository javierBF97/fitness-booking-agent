from config.settings import settings
from src.llm.openai_client import OpenAIClient
from src.llm.perplexity_client import PerplexityClient
from src.llm.claude_client import ClaudeClient
from loguru import logger

_CLIENT_FACTORIES = {
    "openai": OpenAIClient,
    "perplexity": PerplexityClient,
    "claude": ClaudeClient,
}


class LLMManager:
    def __init__(self) -> None:
        self.active = settings.ACTIVE_LLM.lower()
        if self.active not in _CLIENT_FACTORIES:
            raise ValueError(f"Invalid ACTIVE_LLM: '{self.active}'. Options: {', '.join(_CLIENT_FACTORIES)}")
        self._clients = {self.active: _CLIENT_FACTORIES[self.active]()}
        logger.info(f"Active LLM: {self.active}")

    def switch_llm(self, llm_name: str) -> None:
        """Switches the active LLM, instantiating its client lazily if not yet used."""
        llm_name = llm_name.lower()
        if llm_name not in _CLIENT_FACTORIES:
            raise ValueError(f"LLM must be one of: {', '.join(_CLIENT_FACTORIES)}")
        if llm_name not in self._clients:
            self._clients[llm_name] = _CLIENT_FACTORIES[llm_name]()
        self.active = llm_name
        logger.info(f"Switched LLM to {self.active}")

    async def generate_response(self, prompt: str, system_message: str | None = None) -> str:
        """Forwards the prompt to the active LLM client and returns its response."""
        return await self._clients[self.active].generate_response(prompt, system_message)
