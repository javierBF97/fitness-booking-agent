import asyncio
from typing import TYPE_CHECKING, Any
from loguru import logger
from config.settings import settings
from src.agent.handlers.command_handler import CommandHandler
from src.agent.core.intention_registry import IntentionRegistry

if TYPE_CHECKING:
    from src.browser.playwright_manager import PlaywrightManager
    from src.llm.llm_manager import LLMManager


class BookingAgent:
    def __init__(self, playwright_manager: "PlaywrightManager", llm_manager: "LLMManager") -> None:
        self.playwright_manager = playwright_manager
        self.llm_manager = llm_manager
        self.page = None
        self.browser = None
        self.pw = None

        self.services: dict[str, Any] = {}

    async def start(self) -> None:
        """Launches the browser and initialises all services."""
        self.pw, self.browser, page = await self.playwright_manager.start()
        self.page = page

        self._initialize_services()

        await page.goto(settings.PLATFORM_URL)
        await page.wait_for_timeout(settings.PAGE_LOAD_WAIT_MS)

    def _initialize_services(self) -> None:
        """Instantiates all agent services."""
        from src.agent.core.navigation_service import NavigationService
        from src.agent.services.booking_service import BookingService
        from src.agent.services.query_service import QueryService
        from src.agent.services.cancellation_service import CancellationService
        from src.agent.services.intention_interpreter import IntentionInterpreter

        navigation = NavigationService(self.page, self.llm_manager)

        self.services = {
            'navigation': navigation,
            'booking': BookingService(self.page, self.llm_manager, navigation),
            'query': QueryService(self.page, self.llm_manager, navigation),
            'cancellation': CancellationService(self.page, self.llm_manager, navigation),
            'intention': IntentionInterpreter(self.llm_manager)
        }

    async def run_conversation_loop(self) -> None:
        """Reads user input in a loop, dispatches each message, and prints the response until the session ends."""
        self._show_dynamic_welcome_message()

        while True:
            user_input = input("👤 What do you need? ").strip()

            if not user_input:
                continue

            print("🤖 Processing...")

            response = await self.process_user_request(user_input)

            print(f"🤖 {response}\n")

            if self._should_terminate(response):
                break

    async def process_user_request(self, user_input: str) -> str:
        """Classifies the user's intent and dispatches to the appropriate handler."""
        try:
            intention = await self.services['intention'].interpret(user_input)
            return await IntentionRegistry.handle(intention, self.services, user_input)

        except Exception as e:
            logger.error(f"Error processing request: {e}")
            return "Sorry, I encountered an error processing your request."

    def _show_dynamic_welcome_message(self) -> None:
        """Prints a welcome message listing all registered intentions."""
        print("🤖 Hello! I'm your Fitness booking assistant.")

        intentions_with_descriptions = IntentionRegistry.get_intentions_with_descriptions()

        if intentions_with_descriptions:
            print("You can ask me to:")
            for intention, description in intentions_with_descriptions.items():
                if intention != 'unknown':
                    print(f"   • {description}")
        else:
            print("   • Ask me anything about fitness bookings!")

        print()

    def _should_terminate(self, response: str) -> bool:
        """Returns True if the response signals the end of the conversation."""
        return "Goodbye" in response or "See you later" in response

    async def shutdown(self) -> None:
        """Closes the browser cleanly."""
        if self.playwright_manager and self.pw and self.browser:
            await self.playwright_manager.close(self.pw, self.browser)
