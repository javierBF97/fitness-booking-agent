import json
import datetime
from collections.abc import Callable, Awaitable
from typing import TYPE_CHECKING, Any
from loguru import logger
from playwright.async_api import Page, Locator
from config.constants import PlatformConstants
from config.settings import settings

if TYPE_CHECKING:
    from src.llm.llm_manager import LLMManager
    from src.agent.core.navigation_service import NavigationService


class QueryService:
    def __init__(self, page: Page, llm_manager: "LLMManager", navigation: "NavigationService") -> None:
        self.page = page
        self.llm_manager = llm_manager
        self.navigation = navigation

    async def _iterate_through_days(
        self, process_day_func: Callable[[str], Awaitable[list[dict[str, Any]]]]
    ) -> list[dict[str, Any]]:
        """Iterates through all training days and applies a processing function to each."""
        try:
            all_results = []
            days, day_names = PlatformConstants.get_training_days()

            for i, day_code in enumerate(days):
                day_name = day_names[i]
                logger.info(f"Processing {day_name} ({day_code})...")

                success = await self.navigation.navigate_to_day(day_code)
                if not success:
                    logger.warning(f"Could not navigate to {day_name}")
                    continue

                day_results = await process_day_func(day_name)
                all_results.extend(day_results)
                logger.info(f"{day_name}: {len(day_results)} items processed")

            return all_results

        except Exception as e:
            logger.error(f"Error iterating through days: {e}")
            return []

    async def get_current_bookings(self) -> list[dict[str, Any]]:
        """Returns all currently booked classes for the week."""
        logger.info("Querying current bookings...")

        results = await self._iterate_through_days(self._ai_extract_booked_classes)

        logger.info(f"Query completed: {len(results)} total bookings")
        return results

    async def get_current_bookings_with_wods(self) -> list[dict[str, Any]]:
        """Returns all currently booked classes with their WODs."""
        logger.info("Querying current bookings with WODs...")

        results = await self._iterate_through_days(self._ai_extract_booked_classes_with_wods)

        logger.info(f"Query with WODs completed: {len(results)} total bookings")
        return results

    async def _ai_extract_booked_classes(self, day_name: str) -> list[dict[str, Any]]:
        """Reads the page text and asks the LLM to identify classes with a cancel button, indicating the user is enrolled."""
        try:
            await self.page.wait_for_timeout(settings.PAGE_WAIT_MS)
            page_text = await self.page.locator("body").inner_text()

            system_message = """
You are a detector of booked classes that EXPLAINS its reasoning.

MANDATORY CRITERION:
- MUST have a "Borrar", "Cancelar", "Remove", "Delete" button next to the class
- No delete button = NOT booked

RESPONSE FORMAT:
1. REASONING: Explain WHAT evidence you found for each class
2. JSON: Final list of booked classes

EXAMPLE:
REASONING:
- CrossFit 17:30: Found visible "Borrar" button → YES booked
- Yoga 19:00: Only see "Reservar" button → NOT booked
- HIIT 20:30: See asterisk but no delete button → NOT booked

JSON:
{"booked_classes": [{"hour": "17:30", "activity": "CrossFit"}]}
"""

            prompt = f"""
Day {day_name}:
{page_text}

Analyse each class and explain your reasoning, then provide the JSON:
"""

            response = await self.llm_manager.generate_response(prompt, system_message)

            response_clean = self._extract_json_from_response(response)

            try:
                ai_result = json.loads(response_clean)
                booked_classes = ai_result.get("booked_classes", [])

                formatted_bookings = []
                for booking in booked_classes:
                    if booking.get("hour") and booking.get("activity"):
                        formatted_bookings.append({
                            'day': day_name,
                            'hour': booking["hour"],
                            'activity': booking["activity"]
                        })

                logger.info(f"Result: {len(formatted_bookings)} classes detected for {day_name}")
                return formatted_bookings

            except json.JSONDecodeError:
                logger.error(f"Invalid JSON for {day_name}: {response_clean}")
                return []

        except Exception as e:
            logger.error(f"Error extracting booked classes for {day_name}: {e}")
            return []

    def _extract_json_from_response(self, response: str) -> str:
        """Extracts valid JSON from an LLM response."""
        try:
            response = response.strip()

            start = response.find('{')
            end = response.rfind('}') + 1

            if start != -1 and end > start:
                json_part = response[start:end]
                return json_part

            return response

        except Exception:
            return response

    async def _ai_extract_booked_classes_with_wods(self, day_name: str) -> list[dict[str, Any]]:
        """Extracts booked classes for the day, then opens each WOD modal to collect workout details."""
        try:
            await self.page.wait_for_timeout(settings.PAGE_WAIT_MS)

            booked_classes = await self._ai_extract_booked_classes(day_name)

            if not booked_classes:
                return []

            classes_with_wods = []

            for booking in booked_classes:
                logger.info(f"Extracting WOD for {booking['activity']} {booking['hour']}")

                wod_data = await self._ai_extract_wod_for_specific_class(booking)

                class_with_wod = {
                    'day': day_name,
                    'hour': booking['hour'],
                    'activity': booking['activity'],
                    'wod': wod_data
                }

                classes_with_wods.append(class_with_wod)

            return classes_with_wods

        except Exception as e:
            logger.error(f"Error extracting classes with WODs for {day_name}: {e}")
            return []

    async def _ai_extract_wod_for_specific_class(self, class_info: dict[str, Any]) -> dict[str, Any]:
        """Clicks the WOD button for the given class, extracts the workout content, then reloads the page."""
        try:
            logger.info(f"Looking for WOD: {class_info['activity']} {class_info['hour']}")

            target_button = await self._find_specific_wod_button(class_info)

            if not target_button:
                return {
                    'wod_text': f"No WOD button found for {class_info['activity']} {class_info['hour']}",
                    'extracted_successfully': False
                }

            await target_button.click()
            await self.page.wait_for_timeout(settings.PAGE_LOAD_WAIT_MS)

            wod_content = await self._ai_extract_wod_content()

            logger.info(f"WOD extracted for {class_info['activity']} {class_info['hour']}")
            return wod_content

        except Exception as e:
            logger.error(f"Error extracting WOD: {e}")
            return {
                'wod_text': f"Error: {str(e)}",
                'extracted_successfully': False
            }

    async def _find_specific_wod_button(self, class_info: dict[str, Any]) -> Locator | None:
        """Locates the WOD button in the DOM by matching the class hour and activity name."""
        try:
            logger.info(f"Searching WOD button: {class_info['activity']} {class_info['hour']}")

            class_divs = await self.page.locator("div.clase").all()

            for div in class_divs:
                try:
                    hour_element = div.locator(".hora")
                    activity_element = div.locator(".entrenamiento")

                    class_hour = (await hour_element.text_content() or "").strip()
                    class_activity = (await activity_element.text_content() or "").strip()

                    activity_match = self._flexible_activity_match(class_activity, class_info['activity'])
                    hour_match = (class_hour == class_info['hour'])

                    if activity_match and hour_match:
                        wod_button = div.locator(
                            "button:has-text('WOD'), button:has-text('Wod'), button:has-text('wod')").first

                        if await wod_button.is_visible():
                            logger.info(f"WOD button found for {class_activity} {class_hour}")
                            return wod_button
                        else:
                            logger.warning("Class div found but WOD button not visible")

                except Exception:
                    continue

            logger.error(f"No WOD button found for {class_info['activity']} {class_info['hour']}")
            return None

        except Exception as e:
            logger.error(f"Error searching for WOD button: {e}")
            return None

    def _flexible_activity_match(self, page_activity: str, target_activity: str) -> bool:
        """Flexible matching between activity names."""
        page_norm = page_activity.lower().replace('*', '').strip()
        target_norm = target_activity.lower().replace('*', '').strip()

        return (page_norm == target_norm or
                page_norm in target_norm or
                target_norm in page_norm)

    async def _ai_extract_wod_content(self) -> dict[str, Any]:
        """Reads the open WOD modal and asks the LLM to extract only the core workout details."""
        try:
            await self.page.wait_for_timeout(settings.PAGE_LOAD_WAIT_MS)
            current_content = await self.page.locator("body").inner_text()

            system_message = """
Extract ONLY the core workout.

INCLUDE:
- WOD name
- Rounds and exercises
- Weights/reps
- Time cap

EXCLUDE:
- "Additional notes"
- "Included movements"
- Technical descriptions
- Everything after "Notes:"

Reply with the clean, basic WOD.
"""

            prompt = f"Extract only the core WOD:\n{current_content}\n\nWOD:"

            wod_content = await self.llm_manager.generate_response(prompt, system_message)

            try:
                await self.page.reload()
                await self.page.wait_for_timeout(settings.PAGE_WAIT_MS)
            except Exception:
                pass

            return {
                'wod_text': wod_content.strip(),
                'extracted_successfully': True
            }

        except Exception as e:
            return {
                'wod_text': f"Error: {str(e)}",
                'extracted_successfully': False
            }

    def format_summary(self, bookings: list[dict[str, Any]]) -> str:
        """Formats a booking list without WODs."""
        if not bookings:
            return "You have no classes booked this week"

        lines = [f"You have {len(bookings)} classes booked:\n"]

        for booking in bookings:
            lines.append(f"• {booking['day'].capitalize()} {booking['hour']} - {booking['activity']}")

        return "\n".join(lines)

    def format_summary_with_wods(self, bookings: list[dict[str, Any]]) -> str:
        """Formats a booking list with WODs."""
        if not bookings:
            return "You have no classes booked this week"

        lines = [f"You have {len(bookings)} classes booked:\n"]

        for i, booking in enumerate(bookings, 1):
            lines.append(f"{i}. {booking['day'].capitalize()} {booking['hour']} - {booking['activity']}")

            if booking.get('wod') and booking['wod'].get('extracted_successfully'):
                wod_text = booking['wod']['wod_text']
                wod_lines = [line.strip() for line in wod_text.split('\n') if line.strip()]
                for line in wod_lines:
                    lines.append(f"   {line}")

            elif booking.get('wod'):
                lines.append(f"   Error: {booking['wod']['wod_text']}")
            else:
                lines.append("   WOD not retrieved")

            lines.append("")

        return "\n".join(lines)

    async def get_wod_for_specific_day(self, target_day: str) -> dict[str, Any]:
        """Returns the WOD for a specific day."""
        try:
            day_code = PlatformConstants.get_day_code(target_day)
            if not day_code:
                return {'error': True, 'message': f"Day '{target_day}' not recognised"}

            logger.info(f"Querying WOD for {target_day}...")

            success = await self.navigation.navigate_to_day(day_code)
            if not success:
                return {'error': True, 'message': f"Could not navigate to {target_day}"}

            day_classes = await self._ai_extract_booked_classes_with_wods(target_day)

            if not day_classes:
                return {
                    'error': False,
                    'message': f"You have no classes booked on {target_day}",
                    'day': target_day,
                    'classes': []
                }

            return {
                'error': False,
                'day': target_day,
                'classes': day_classes,
                'message': f"WODs found for {target_day}"
            }

        except Exception as e:
            logger.error(f"Error querying WOD for {target_day}: {e}")
            return {'error': True, 'message': f"Error querying {target_day}: {str(e)}"}

    def format_specific_day_wod(self, result: dict[str, Any]) -> str:
        """Formats the WOD result for a specific day."""
        if result['error']:
            return f"❌ {result['message']}"

        if not result['classes']:
            return f"📅 {result['message']}"

        day = result['day'].capitalize()
        lines = [f"📅 WOD for {day}:\n"]

        for class_info in result['classes']:
            lines.append(f"🗓️ {class_info['hour']} - {class_info['activity']}")

            if class_info['wod'] and class_info['wod']['extracted_successfully']:
                wod_text = class_info['wod']['wod_text']
                wod_lines = [line.strip() for line in wod_text.split('\n') if line.strip()]
                for line in wod_lines:
                    lines.append(f"   {line}")
            else:
                lines.append(f"   ❌ {class_info['wod']['wod_text']}")

            lines.append("")

        return "\n".join(lines)

    async def get_wods_for_specific_days_from_query(self, user_input: str) -> dict[str, Any]:
        """Extracts the day from a user query and returns the corresponding WOD."""
        try:
            from src.agent.services.intention_interpreter import IntentionInterpreter

            interpreter = IntentionInterpreter(self.llm_manager)
            target_day = await interpreter.extract_day_from_query(user_input)

            logger.info(f"WOD query for day: {target_day}")

            if target_day == "no_especificado":
                return {
                    'error': True,
                    'message': "I couldn't determine which day you meant. Try: 'what WOD do I have on Wednesday?'"
                }

            if target_day == "hoy":
                target_day = self._get_today_name()
            elif target_day == "mañana":
                target_day = self._get_tomorrow_name()

            return await self.get_wod_for_specific_day(target_day)

        except Exception as e:
            logger.error(f"Error processing day-specific WOD query: {e}")
            return {
                'error': True,
                'message': f"Error processing your query: {str(e)}"
            }

    def _get_today_name(self) -> str:
        """Returns the name of today's day."""
        days = ['lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo']
        today = datetime.datetime.now().weekday()
        return days[today]

    def _get_tomorrow_name(self) -> str:
        """Returns the name of tomorrow's day."""
        days = ['lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo']
        tomorrow = (datetime.datetime.now().weekday() + 1) % 7
        return days[tomorrow]

    # TODO: conectar estas funciones para soportar consultas multi-día
    #       ("¿qué WODs tengo el lunes y el miércoles?"). Requiere:
    #       1. Nueva intención en IntentionInterpreter + command_handler.py
    #       2. Que extract_day_from_query devuelva una lista en lugar de un solo día

    # async def get_wods_for_multiple_days(self, day_list: list[str]) -> dict[str, Any]:
    #     """Returns WODs for multiple specific days."""
    #     try:
    #         all_results = []
    #
    #         logger.info(f"Querying WODs for days: {day_list}")
    #
    #         for target_day in day_list:
    #             day_result = await self.get_wod_for_specific_day(target_day)
    #
    #             if not day_result.get('error') and day_result.get('classes'):
    #                 for class_info in day_result['classes']:
    #                     all_results.append(class_info)
    #
    #         return {
    #             'error': False,
    #             'results': all_results,
    #             'days_queried': day_list
    #         }
    #
    #     except Exception as e:
    #         logger.error(f"Error querying multiple days: {e}")
    #         return {
    #             'error': True,
    #             'message': f"Error querying days: {str(e)}"
    #         }

    # def format_multiple_days_wod(self, result: dict[str, Any]) -> str:
    #     """Formats WODs for multiple specific days."""
    #     if result.get('error'):
    #         return f"❌ {result['message']}"
    #
    #     if not result.get('results'):
    #         days_str = ", ".join(result.get('days_queried', []))
    #         return f"📅 No booked classes found for: {days_str}"
    #
    #     lines = ["📅 WODs found:\n"]
    #
    #     by_day: dict[str, list] = {}
    #     for class_info in result['results']:
    #         day = class_info['day']
    #         if day not in by_day:
    #             by_day[day] = []
    #         by_day[day].append(class_info)
    #
    #     for day, classes in by_day.items():
    #         lines.append(f"🗓️ {day.capitalize()}:")
    #
    #         for class_info in classes:
    #             lines.append(f"   {class_info['hour']} - {class_info['activity']}")
    #
    #             if class_info.get('wod') and class_info['wod'].get('extracted_successfully'):
    #                 wod_text = class_info['wod']['wod_text']
    #                 wod_lines = [line.strip() for line in wod_text.split('\n') if line.strip()]
    #                 for line in wod_lines:
    #                     lines.append(f"      {line}")
    #             else:
    #                 wod_msg = class_info.get('wod', {}).get('wod_text', 'WOD not available')
    #                 lines.append(f"      ❌ {wod_msg}")
    #
    #         lines.append("")
    #
    #     return "\n".join(lines)
