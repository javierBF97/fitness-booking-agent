import sys
import asyncio
from loguru import logger
from config.settings import settings
from src.browser.playwright_manager import PlaywrightManager
from src.llm.llm_manager import LLMManager
from src.agent.web_agent import BookingAgent

logger.remove()
logger.add(sys.stderr, level=settings.LOG_LEVEL)


async def main() -> None:
    playwright_manager = PlaywrightManager()
    llm_manager = LLMManager()

    agent = BookingAgent(playwright_manager, llm_manager)

    try:
        await agent.start()
        await agent.run_conversation_loop()

    except KeyboardInterrupt:
        print("\n🤖 Program interrupted. See you later!")
    except Exception as e:
        logger.exception(e)
        print(f"❌ Error: {e}")
    finally:
        await agent.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
