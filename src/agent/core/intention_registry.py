from typing import Any, Callable
from loguru import logger


class IntentionRegistry:
    """Centralised registry for dynamic intention dispatch with descriptions."""

    _registry: dict[str, tuple[Callable, str]] = {}

    @classmethod
    def register(cls, intention_name: str, description: str | None = None) -> Callable:
        """Decorator that registers an intention handler with an optional description."""

        def decorator(handler_func: Callable) -> Callable:
            desc = description or handler_func.__doc__ or intention_name.replace("_", " ").title()
            cls._registry[intention_name] = (handler_func, desc)
            logger.info(f"Intention registered: {intention_name} - {desc}")
            return handler_func

        return decorator

    @classmethod
    async def handle(cls, intention: str, services: dict[str, Any], user_input: str) -> str:
        """Dispatches to the handler registered for the given intention."""
        entry = cls._registry.get(intention)
        if not entry:
            logger.warning(f"No handler for intention: {intention}")
            return f"Don't know how to handle intention: {intention}"

        handler, description = entry
        try:
            logger.info(f"Executing handler for: {intention}")
            return await handler(services, user_input)
        except Exception as e:
            logger.error(f"Error in handler {intention}: {e}")
            return f"Error processing {intention}: {str(e)}"

    @classmethod
    def get_registered_intentions(cls) -> list[str]:
        """Returns the list of registered intention names."""
        return list(cls._registry.keys())

    @classmethod
    def get_intentions_with_descriptions(cls) -> dict[str, str]:
        """Returns a dict of intention names mapped to their descriptions."""
        return {intention: desc for intention, (handler, desc) in cls._registry.items()}

    @classmethod
    def is_registered(cls, intention: str) -> bool:
        """Returns True if the intention has a registered handler."""
        return intention in cls._registry

    @classmethod
    def clear_registry(cls) -> None:
        """Clears all registered intentions (useful for testing)."""
        cls._registry.clear()
        logger.info("Registry cleared")
