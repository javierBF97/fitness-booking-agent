import asyncio
import json
from typing import TYPE_CHECKING, Any
from loguru import logger
from playwright.async_api import Page, Locator
from config.constants import PlatformConstants
from config.settings import settings

if TYPE_CHECKING:
    from src.llm.llm_manager import LLMManager
    from src.agent.core.navigation_service import NavigationService


class BookingService:
    def __init__(self, page: Page, llm_manager: "LLMManager", navigation: "NavigationService") -> None:
        self.page = page
        self.llm_manager = llm_manager
        self.navigation = navigation
        self._pending_context: dict | None = None

    async def parse_bookings_from_text(self, instruction_text: str) -> list[dict[str, Any]]:
        """Parses booking instructions from natural language input."""
        try:
            system_message = """
You are an assistant that interprets instructions for booking sports classes.

STRICT RULES:
- Days in Spanish: lunes, martes, miercoles, jueves, viernes, sabado, domingo
- Times in HH:MM format (24-hour clock)
- Exact activity names: CrossFit, Rookies, Open Box, etc.
- If a field is not explicitly mentioned by the user, set it to null. NEVER invent or assume values.

MANDATORY RESPONSE (JSON only):
{
  "bookings": [
    {"day": "lunes", "hour": null, "activity": null}
  ]
}

Do NOT add explanations, JSON only.
"""

            prompt = f'Instruction: "{instruction_text}"\n\nBookings JSON:'

            response = await self.llm_manager.generate_response(prompt, system_message)
            response_clean = self._extract_json_from_response(response)

            bookings_data = json.loads(response_clean)
            logger.info(f"Bookings extracted: {bookings_data}")

            return bookings_data.get("bookings", [])

        except Exception as e:
            logger.error(f"Error parsing booking instructions: {e}")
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

    async def make_multiple_bookings(self, instruction_text: str) -> list[dict[str, Any]]:
        """Books multiple classes from a natural language instruction."""
        try:
            # Enrich instruction with pending context from previous turn
            enriched_instruction = instruction_text
            if self._pending_context:
                known = {k: v for k, v in self._pending_context.items() if v}
                if known:
                    context_parts = [f"{k}: {v}" for k, v in known.items()]
                    enriched_instruction = f"[Context from previous message — {', '.join(context_parts)}] {instruction_text}"
                    logger.info(f"Enriched with pending context: {known}")

            bookings = await self.parse_bookings_from_text(enriched_instruction)

            if not bookings:
                logger.error("No bookings could be extracted from the instructions")
                return []

            for booking in bookings:
                missing = []
                if not booking.get("hour"):
                    missing.append("time (e.g. 17:30)")
                if not booking.get("activity"):
                    missing.append("activity (e.g. CrossFit, Rookies...)")
                if missing:
                    context = f" for {booking['day']}" if booking.get("day") else ""
                    logger.warning(f"Booking{context} is missing: {missing}")
                    self._pending_context = booking
                    return [{"clarification_needed": True, "missing": missing, "booking": booking}]

            self._pending_context = None
            logger.info(f"Processing {len(bookings)} bookings")
            results = []

            for i, booking in enumerate(bookings):
                day = booking.get("day")
                hour = booking.get("hour")
                activity = booking.get("activity")

                logger.info(f"Booking {i + 1}/{len(bookings)}: {day} {hour} {activity}")

                booking_result = await self._ai_book_specific_class(day, hour, activity)

                if booking_result.get("success"):
                    real_booked_class = booking_result.get("booked_class", {})
                    result = {
                        "booking": real_booked_class,
                        "success": True
                    }
                    logger.info(
                        f"Booking {i + 1} completed: {real_booked_class.get('day')} {real_booked_class.get('hour')} {real_booked_class.get('activity')}")
                else:
                    result = {
                        "booking": booking,
                        "success": False
                    }
                    logger.error(f"Booking {i + 1} failed")

                results.append(result)

                if i < len(bookings) - 1 and booking_result.get("success"):
                    logger.info(f"Waiting {settings.BOOKING_DELAY_S}s before next booking...")
                    await asyncio.sleep(settings.BOOKING_DELAY_S)

            successful = sum(1 for r in results if r["success"])
            logger.info(f"Summary: {successful}/{len(bookings)} bookings completed successfully")

            return results

        except Exception as e:
            logger.error(f"Error processing multiple bookings: {e}")
            return []

    async def _ai_book_specific_class(self, target_day: str, target_time: str, target_activity: str) -> dict[str, Any]:
        """Navigates to the target day, finds the best matching bookable class, and clicks its booking button."""
        try:
            logger.info(f"Booking: {target_day} {target_time} {target_activity}")

            day_code = self.navigation.get_day_code(target_day)
            success = await self.navigation.navigate_to_day(day_code)
            if not success:
                logger.error(f"Could not navigate to {target_day}")
                return {"success": False}

            bookable_classes = await self._ai_extract_bookable_classes(target_day)
            if not bookable_classes:
                logger.error(f"No bookable classes found for {target_day}")
                return {"success": False}

            target_class = await self._ai_select_class_to_book(
                bookable_classes, target_time, target_activity
            )
            if not target_class:
                logger.error("Could not match a class to book")
                return {"success": False}

            booking_button = await self._ai_find_booking_button_for_class(target_class)
            if not booking_button:
                logger.error("Could not find the booking button")
                return {"success": False}

            await booking_button.click()
            await self.page.wait_for_timeout(settings.PAGE_LOAD_WAIT_MS)

            logger.info(f"Booked: {target_day} {target_class.get('hour')} {target_class.get('activity')}")

            return {
                "success": True,
                "booked_class": {
                    "day": target_day,
                    "hour": target_class.get('hour'),
                    "activity": target_class.get('activity')
                }
            }

        except Exception as e:
            logger.error(f"Error booking class: {e}")
            return {"success": False}

    async def _ai_extract_bookable_classes(self, day_name: str) -> list[dict[str, Any]]:
        """Reads the page text and asks the LLM to identify classes with an open booking slot."""
        try:
            await self.page.wait_for_timeout(settings.PAGE_WAIT_MS)
            page_text = await self.page.locator("body").inner_text()

            system_message = """
You are a detector of BOOKABLE classes on sports booking pages.

CRITERIA FOR BOOKABLE CLASSES:
- MUST have a visible "Reservar", "Apuntarse", "Book", "Join" button
- MUST NOT be full ("Completo" or "Full")
- MUST NOT be on a waiting list
- MUST have available spots

EXCLUDE:
- Classes already booked by the user (with a "Borrar" button)
- Full classes or classes with no spots
- Past classes

MANDATORY RESPONSE (JSON only):
{
  "bookable_classes": [
    {"hour": "17:30", "activity": "CrossFit"}
  ]
}

If no classes are available: {"bookable_classes": []}
"""

            prompt = f"""
Page for {day_name}:
{page_text}

Which classes are AVAILABLE TO BOOK? JSON only:
"""

            response = await self.llm_manager.generate_response(prompt, system_message)
            response_clean = self._extract_json_from_response(response)

            try:
                ai_result = json.loads(response_clean)
                bookable_classes = ai_result.get("bookable_classes", [])

                formatted_classes = []
                for clase in bookable_classes:
                    if clase.get("hour") and clase.get("activity"):
                        formatted_classes.append({
                            'day': day_name,
                            'hour': clase["hour"],
                            'activity': clase["activity"]
                        })

                logger.info(f"Found {len(formatted_classes)} bookable classes for {day_name}")
                return formatted_classes

            except json.JSONDecodeError:
                logger.error(f"Invalid JSON for bookable classes: {response_clean}")
                return []

        except Exception as e:
            logger.error(f"Error extracting bookable classes: {e}")
            return []

    async def _ai_select_class_to_book(self, available_classes: list[dict[str, Any]], target_time: str, target_activity: str) -> dict[str, Any] | None:
        """Asks the LLM to pick the closest match to the requested time and activity from the available classes."""
        try:
            if len(available_classes) == 1:
                selected = available_classes[0]
                logger.info(f"Only one class available: {selected['hour']} {selected['activity']}")
                return selected

            system_message = """
You are an expert class selector for bookings.

Your goal: select the class that BEST matches the user's criteria.

MATCHING RULES:
- Exact time has the highest priority
- Exact activity has high priority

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
User wants to book:
- Time: {target_time}
- Activity: {target_activity}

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
            logger.error(f"Error selecting class: {e}")
            return None

    async def _ai_find_booking_button_for_class(self, target_class: dict[str, Any]) -> Locator | None:
        """Locates the booking button in the DOM by matching the class hour and activity name."""
        try:
            logger.info(f"Looking for booking button: {target_class['activity']} {target_class['hour']}")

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
                        booking_button = div.locator(
                            "button.entrenar, button:has-text('Reservar'), button:has-text('Apuntarse'), button:has-text('Book')"
                        ).first

                        if await booking_button.is_visible():
                            logger.info(f"Booking button found for {class_activity} {class_hour}")
                            return booking_button
                        else:
                            logger.warning("Class found but booking button not visible")

                except Exception:
                    continue

            logger.error(f"No booking button found for {target_class['activity']} {target_class['hour']}")
            return None

        except Exception as e:
            logger.error(f"Error finding booking button: {e}")
            return None

    def _flexible_activity_match(self, page_activity: str, target_activity: str) -> bool:
        """Case-insensitive substring match between the page activity name and the target, ignoring asterisks."""
        page_norm = page_activity.lower().replace('*', '').strip()
        target_norm = target_activity.lower().replace('*', '').strip()

        return (page_norm == target_norm or
                page_norm in target_norm or
                target_norm in page_norm)
