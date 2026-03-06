import json
from typing import TYPE_CHECKING, Any
from loguru import logger
from playwright.async_api import Page, Locator
from config.constants import PlatformConstants
from config.settings import settings

if TYPE_CHECKING:
    from src.llm.llm_manager import LLMManager
    from src.agent.core.navigation_service import NavigationService


class CancellationService:
    def __init__(self, page: Page, llm_manager: "LLMManager", navigation: "NavigationService") -> None:
        self.page = page
        self.llm_manager = llm_manager
        self.navigation = navigation

    async def parse_cancellations_from_text(self, instruction_text: str) -> list[dict[str, Any]]:
        """Parses cancellation instructions from natural language input."""
        try:
            system_message = """
You are an assistant that interprets instructions for cancelling sports classes.

STRICT RULES:
- Days in Spanish: lunes, martes, miercoles, jueves, viernes, sabado, domingo
- Times in HH:MM format (24-hour clock) or null if not specified
- Exact activity names: CrossFit, Rookies, Open Box, etc. or null if not specified
- If a field is not explicitly mentioned by the user, set it to null. NEVER invent or assume values.

MANDATORY RESPONSE (JSON only):
{
  "cancellations": [
    {"day": "lunes", "hour": null, "activity": null}
  ]
}

Do NOT add explanations, JSON only.
"""

            prompt = f'Instruction: "{instruction_text}"\n\nCancellations JSON:'
            response = await self.llm_manager.generate_response(prompt, system_message)

            response_clean = self._extract_json_from_response(response)
            cancellations_data = json.loads(response_clean)

            logger.info(f"Cancellations extracted: {cancellations_data}")
            return cancellations_data.get("cancellations", [])

        except Exception as e:
            logger.error(f"Error parsing cancellation instructions: {e}")
            return []

    def _extract_json_from_response(self, response: str) -> str:
        """Extracts valid JSON from an LLM response."""
        try:
            response = response.strip()
            start = response.find('{')
            end = response.rfind('}') + 1

            if start != -1 and end > start:
                return response[start:end]
            return response
        except Exception:
            return response

    async def make_multiple_cancellations(self, instruction_text: str) -> list[dict[str, Any]]:
        """Cancels multiple classes from a natural language instruction."""
        try:
            cancellations = await self.parse_cancellations_from_text(instruction_text)

            if not cancellations:
                logger.error("No cancellations could be extracted")
                return []

            # day is the only required field — hour and activity are optional hints
            for cancellation in cancellations:
                if not cancellation.get("day"):
                    logger.warning("Cancellation is missing the day")
                    return [{"clarification_needed": True, "missing": ["day (e.g. lunes, martes...)"]}]

            logger.info(f"Processing {len(cancellations)} cancellations")
            results = []

            for i, cancellation in enumerate(cancellations):
                day = cancellation.get("day")
                hour = cancellation.get("hour")
                activity = cancellation.get("activity")

                logger.info(
                    f"Cancellation {i + 1}/{len(cancellations)}: {day} {hour or 'any time'} {activity or 'any activity'}")

                cancel_result = await self._ai_cancel_specific_class(day, hour, activity)

                if cancel_result.get("success"):
                    real_cancelled_class = cancel_result.get("cancelled_class", {})
                    result = {
                        "cancellation": real_cancelled_class,
                        "success": True
                    }
                    logger.info(
                        f"Cancellation {i + 1} completed: {real_cancelled_class.get('day')} {real_cancelled_class.get('hour')} {real_cancelled_class.get('activity')}")
                else:
                    result = {
                        "cancellation": cancellation,
                        "success": False
                    }
                    logger.error(f"Cancellation {i + 1} failed")

                results.append(result)

                if i < len(cancellations) - 1:
                    await self.page.wait_for_timeout(settings.CANCEL_DELAY_MS)

            successful = sum(1 for r in results if r["success"])
            logger.info(f"Summary: {successful}/{len(cancellations)} cancellations completed successfully")

            return results

        except Exception as e:
            logger.error(f"Error processing multiple cancellations: {e}")
            return []

    async def _ai_cancel_specific_class(self, target_day: str, target_time: str | None, target_activity: str | None) -> dict[str, Any]:
        """Navigates to the target day, finds the matching booked class, and clicks its cancel button."""
        try:
            logger.info(
                f"Cancelling: {target_day} {target_time or 'any time'} {target_activity or 'any activity'}")

            day_code = self.navigation.get_day_code(target_day)
            success = await self.navigation.navigate_to_day(day_code)
            if not success:
                logger.error(f"Could not navigate to {target_day}")
                return {"success": False}

            cancellable_classes = await self._ai_extract_cancellable_classes(target_day)
            if not cancellable_classes:
                logger.error(f"No cancellable classes found for {target_day}")
                return {"success": False}

            target_class = await self._ai_select_class_to_cancel(
                cancellable_classes, target_time, target_activity
            )
            if not target_class:
                logger.error("Could not match a class to cancel")
                return {"success": False}

            cancel_button = await self._ai_find_cancel_button_for_class(target_class)
            if not cancel_button:
                logger.error("Could not find the cancel button")
                return {"success": False}

            await cancel_button.click()
            await self.page.wait_for_timeout(settings.PAGE_WAIT_MS)

            logger.info(f"Cancelled: {target_day} {target_class.get('hour')} {target_class.get('activity')}")

            return {
                "success": True,
                "cancelled_class": {
                    "day": target_day,
                    "hour": target_class.get('hour'),
                    "activity": target_class.get('activity')
                }
            }

        except Exception as e:
            logger.error(f"Error cancelling class: {e}")
            return {"success": False}

    async def _ai_extract_cancellable_classes(self, day_name: str) -> list[dict[str, Any]]:
        """Reads the page text and asks the LLM to identify classes that have a cancel button."""
        try:
            await self.page.wait_for_timeout(settings.PAGE_WAIT_MS)
            page_text = await self.page.locator("body").inner_text()

            system_message = """
You are a detector of CANCELLABLE classes on sports booking pages.

SINGLE CRITERION:
- MUST have a visible "Borrar", "Cancelar", "Remove", "Delete" button
- No delete button = NOT cancellable

MANDATORY RESPONSE (JSON only):
{
  "cancellable_classes": [
    {"hour": "17:30", "activity": "CrossFit"}
  ]
}

If no cancellable classes: {"cancellable_classes": []}
"""

            prompt = f"""
Page for {day_name}:
{page_text}

Which classes have a BORRAR/CANCELAR button? JSON only:
"""

            response = await self.llm_manager.generate_response(prompt, system_message)
            response_clean = self._extract_json_from_response(response)

            try:
                ai_result = json.loads(response_clean)
                cancellable_classes = ai_result.get("cancellable_classes", [])

                formatted_classes = []
                for clase in cancellable_classes:
                    if clase.get("hour") and clase.get("activity"):
                        formatted_classes.append({
                            'day': day_name,
                            'hour': clase["hour"],
                            'activity': clase["activity"]
                        })

                logger.info(f"Found {len(formatted_classes)} cancellable classes for {day_name}")
                return formatted_classes

            except json.JSONDecodeError:
                logger.error(f"Invalid JSON for cancellable classes: {response_clean}")
                return []

        except Exception as e:
            logger.error(f"Error extracting cancellable classes: {e}")
            return []

    async def _ai_select_class_to_cancel(self, available_classes: list[dict[str, Any]], target_time: str | None, target_activity: str | None) -> dict[str, Any] | None:
        """Asks the LLM to pick the best match from cancellable classes; hour and activity are optional hints."""
        try:
            if len(available_classes) == 1:
                selected = available_classes[0]
                logger.info(f"Only one class available: {selected['hour']} {selected['activity']}")
                return selected

            system_message = """
You are an expert class selector for cancellations.

MATCHING RULES:
- Exact time has the highest priority
- Exact activity has high priority
- If no time specified, pick the most likely one
- If tied, pick the first

Reply with ONLY the index (0, 1, 2, etc.) of the best option.
"""

            classes_info = []
            for i, clase in enumerate(available_classes):
                classes_info.append({
                    'index': i,
                    'hour': clase['hour'],
                    'activity': clase['activity']
                })

            prompt = f"""
User wants to cancel:
- Time: {target_time or 'not specified'}
- Activity: {target_activity or 'not specified'}

Available classes:
{json.dumps(classes_info, indent=2)}

Which index to select?
"""

            response = await self.llm_manager.generate_response(prompt, system_message)
            selected_index = response.strip()

            try:
                index = int(selected_index)
                if 0 <= index < len(available_classes):
                    selected = available_classes[index]
                    logger.info(f"Selected: {selected['hour']} {selected['activity']}")
                    return selected
                else:
                    logger.error(f"Index out of range: {index}")
                    return None

            except ValueError:
                logger.error(f"LLM returned invalid index: {selected_index}")
                return None

        except Exception as e:
            logger.error(f"Error selecting class to cancel: {e}")
            return None

    async def _ai_find_cancel_button_for_class(self, target_class: dict[str, Any]) -> Locator | None:
        """Locates the cancel button in the DOM by matching the class hour and activity name."""
        try:
            logger.info(f"Looking for cancel button: {target_class['activity']} {target_class['hour']}")

            class_divs = await self.page.locator("div.clase").all()

            for div in class_divs:
                try:
                    hour_element = div.locator(".hora")
                    activity_element = div.locator(".entrenamiento")

                    class_hour = (await hour_element.text_content() or "").strip()
                    class_activity = (await activity_element.text_content() or "").strip()

                    activity_match = self._flexible_activity_match(class_activity, target_class['activity'])
                    hour_match = (class_hour == target_class['hour'])

                    if activity_match and hour_match:
                        cancel_button = div.locator(
                            "button.borrar, button:has-text('Borrar'), button:has-text('Cancelar'), button:has-text('Delete')"
                        ).first

                        if await cancel_button.is_visible():
                            logger.info(f"Cancel button found for {class_activity} {class_hour}")
                            return cancel_button

                except Exception:
                    continue

            logger.error(f"No cancel button found for {target_class['activity']} {target_class['hour']}")
            return None

        except Exception as e:
            logger.error(f"Error finding cancel button: {e}")
            return None

    def _flexible_activity_match(self, page_activity: str, target_activity: str) -> bool:
        """Case-insensitive substring match between the page activity name and the target, ignoring asterisks."""
        page_norm = page_activity.lower().replace('*', '').strip()
        target_norm = target_activity.lower().replace('*', '').strip()

        return (page_norm == target_norm or
                page_norm in target_norm or
                target_norm in page_norm)
