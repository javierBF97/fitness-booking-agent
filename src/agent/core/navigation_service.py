import json
from typing import TYPE_CHECKING, Any
from loguru import logger
from playwright.async_api import Page, Locator

from config.constants import PlatformConstants
from config.settings import settings

if TYPE_CHECKING:
    from src.llm.llm_manager import LLMManager


class NavigationService:
    """AI-driven day tab navigator for the booking platform."""

    def __init__(self, page: Page, llm_manager: "LLMManager") -> None:
        self.page = page
        self.llm_manager = llm_manager

        # Cache mapping day codes (L,M,X,J,V,S) to Playwright locators
        self._day_cache: dict[str, Locator] = {}
        self._cache_initialized = False
        self._current_day: str | None = None

    async def _ensure_cache_initialized(self) -> bool:
        """Initialises the cache on first use (lazy loading)."""
        if self._cache_initialized:
            return True

        logger.info("Initialising AI navigation cache...")
        return await self._initialize_cache()

    async def _initialize_cache(self) -> bool:
        """Scans all clickable page elements, asks the LLM to identify day tabs, and caches the resulting locators."""
        try:
            all_elements = await self._get_all_clickable_elements()

            if not all_elements:
                logger.error("No clickable elements found on the page")
                return False

            day_elements = await self._ai_identify_navigation_days(all_elements)

            self._day_cache = day_elements
            self._cache_initialized = True

            logger.info(f"AI identified days: {list(self._day_cache.keys())}")
            return True

        except Exception as e:
            logger.error(f"Error initialising navigation cache: {e}")
            return False

    async def _get_all_clickable_elements(self) -> list[dict[str, Any]]:
        """Scrapes all potentially clickable elements using broad selectors and deduplicates by text content."""
        try:
            await self.page.wait_for_timeout(settings.PAGE_WAIT_MS)

            broad_selectors = [
                "a", "button", "span", "div", "li", "td", "th",
                "[onclick]", "[href]", "[role='button']", "[tabindex]"
            ]

            all_elements = []

            for selector in broad_selectors:
                try:
                    elements = await self.page.locator(selector).all()
                    for element in elements:
                        try:
                            text = await element.text_content()
                            if text and text.strip():
                                all_elements.append({
                                    "text": text.strip(),
                                    "element": element,
                                    "selector": selector
                                })
                        except Exception:
                            continue
                except Exception:
                    continue

            unique_elements = {}
            for elem in all_elements:
                if elem["text"] not in unique_elements:
                    unique_elements[elem["text"]] = elem

            logger.info(f"Elements extracted for AI analysis: {len(unique_elements)}")
            return list(unique_elements.values())

        except Exception as e:
            logger.error(f"Error extracting clickable elements: {e}")
            return []

    async def _ai_identify_navigation_days(self, all_elements: list[dict[str, Any]]) -> dict[str, Locator]:
        """Sends candidate page elements to the LLM and maps each day tab text to its standard code (L, M, X, J, V, S)."""
        try:
            # Limit to top 50 shortest-text elements (most likely to be day tabs)
            sorted_elements = sorted(all_elements, key=lambda x: len(x["text"]))[:50]

            elements_info = []
            for elem in sorted_elements:
                elements_info.append({
                    "text": elem["text"],
                    "selector": elem["selector"]
                })

            system_message = """
You are an intelligent agent specialised in web interfaces.
You analyse a sports booking page and must identify the day navigation elements.

YOUR GOAL: Find elements that allow navigation between days of the week.

POSSIBLE FORMATS (be flexible):
- Codes: L, M, X, J, V, S, D
- With numbers: L25, M26, X27, J28, V29, S30, D31
- Full names: Lunes, Martes, Miércoles, Jueves, Viernes, Sábado, Domingo
- Abbreviations: Lun, Mar, Mié, Jue, Vie, Sáb, Dom
- In English: Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday
- English abbrev: Mon, Tue, Wed, Thu, Fri, Sat, Sun
- Any other format that represents days

PRINCIPLES:
1. Be VERY flexible — there may be formats not listed here
2. Look for temporal navigation patterns (consecutive days)
3. Prioritise elements that look like navigation buttons or links
4. If numbers are mixed in, focus on the day part

RESPOND with JSON mapping each found day element to its standard code:
{
  "L25": "L",
  "Lunes": "L",
  "Monday": "L",
  "M26": "M",
  "Martes": "M",
  "Tuesday": "M"
}
Return clean JSON without markdown or ```.
When in doubt, INCLUDE the element — more is better than less.
"""

            prompt = f"""
Page elements (analyse ALL of them):
{json.dumps(elements_info, indent=2)}

Which ones allow navigation between days? Map each to its standard code (L,M,X,J,V,S,D):
"""

            response = await self.llm_manager.generate_response(prompt, system_message)

            try:
                day_mapping = json.loads(response.strip())
                logger.info(f"AI day mapping: {day_mapping}")
            except json.JSONDecodeError as e:
                logger.error(f"AI returned invalid JSON: {response}")
                logger.error(f"Parse error: {e}")
                return {}

            day_cache = {}
            for elem in all_elements:
                if elem["text"] in day_mapping:
                    standard_day = day_mapping[elem["text"]]
                    # filter(has_text) re-queries by content at click time, avoiding nth(i) index drift
                    day_cache[standard_day] = self.page.locator(elem['selector']).filter(
                        has_text=elem['text']
                    ).first
                    logger.info(f"Mapped: '{elem['text']}' → '{standard_day}'")

            return day_cache

        except Exception as e:
            logger.error(f"Error in AI navigation analysis: {e}")
            return {}

    async def navigate_to_day(self, target_day_code: str) -> bool:
        """Navigates to the specified day tab using the cached locator."""
        try:
            cache_ready = await self._ensure_cache_initialized()
            if not cache_ready:
                logger.error("Navigation cache could not be initialised")
                return False

            if target_day_code not in self._day_cache:
                logger.error(f"Day {target_day_code} not found in cache: {list(self._day_cache.keys())}")
                return False

            element = self._day_cache[target_day_code]
            await element.click()
            await self.page.wait_for_timeout(settings.NAV_CLICK_WAIT_MS)

            logger.info(f"Navigated to day: {target_day_code}")
            return True

        except Exception as e:
            logger.error(f"Error navigating to day: {e}")
            return False

    async def get_available_days(self) -> list[str]:
        """Returns the list of day codes found by AI."""
        cache_ready = await self._ensure_cache_initialized()
        if not cache_ready:
            return []
        return list(self._day_cache.keys())

    def invalidate_cache(self) -> None:
        """Clears the navigation cache so it will be rebuilt on next use."""
        logger.info("Navigation cache invalidated — will rebuild on next use")
        self._day_cache = {}
        self._cache_initialized = False

    async def refresh_cache(self) -> bool:
        """Forces a cache rebuild."""
        self.invalidate_cache()
        return await self._initialize_cache()

    def get_day_code(self, day_name: str) -> str | None:
        """Converts a full day name to its platform navigation code."""
        return PlatformConstants.get_day_code(day_name)
