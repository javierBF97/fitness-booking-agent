from typing import TYPE_CHECKING, Any, TypedDict
from loguru import logger
from src.agent.core.intention_registry import IntentionRegistry

if TYPE_CHECKING:
    from src.agent.core.navigation_service import NavigationService
    from src.agent.services.booking_service import BookingService
    from src.agent.services.cancellation_service import CancellationService
    from src.agent.services.intention_interpreter import IntentionInterpreter
    from src.agent.services.query_service import QueryService


class AgentServices(TypedDict):
    navigation: "NavigationService"
    booking: "BookingService"
    query: "QueryService"
    cancellation: "CancellationService"
    intention: "IntentionInterpreter"


class CommandHandler:
    """
    Container for intention handlers. Each handler is registered at import time
    via @IntentionRegistry.register and dispatched automatically by IntentionRegistry.

    To add a new command, add a new function here with the decorator:
        @IntentionRegistry.register("intention_name", "Description shown to user")
        async def handle_something(services: AgentServices, user_input: str) -> str:
            ...
    """

    @IntentionRegistry.register("consultar", "Check your booked classes")
    async def handle_query(services: AgentServices, user_input: str) -> str:
        """Returns a formatted list of all classes the user has booked this week."""
        try:
            logger.info("Processing booking query...")
            bookings = await services['query'].get_current_bookings()
            return services['query'].format_summary(bookings)
        except Exception as e:
            logger.error(f"Error handling query: {e}")
            return "Could not retrieve your bookings."

    @IntentionRegistry.register("consultar_wods", "View weekly WODs and workouts")
    async def handle_wods_query(services: AgentServices, user_input: str) -> str:
        """Returns booked classes for the full week together with their WOD details."""
        try:
            logger.info("Processing WOD query...")
            bookings_with_wods = await services['query'].get_current_bookings_with_wods()
            return services['query'].format_summary_with_wods(bookings_with_wods)
        except Exception as e:
            logger.error(f"Error handling WOD query: {e}")
            return "Could not retrieve your WODs."

    @IntentionRegistry.register("consultar_wod_dia", "View WOD for specific day")
    async def handle_specific_day_wod(services: AgentServices, user_input: str) -> str:
        """Extracts the target day from the user's message and returns its WOD."""
        try:
            logger.info("Processing specific day WOD query...")
            result = await services['query'].get_wods_for_specific_days_from_query(user_input)

            if result.get('error'):
                return result['message']

            return services['query'].format_specific_day_wod(result)

        except Exception as e:
            logger.error(f"Error handling specific day WOD query: {e}")
            return "Could not process your WOD query."

    @IntentionRegistry.register("reservar", "Book new classes")
    async def handle_booking(services: AgentServices, user_input: str) -> str:
        """Parses the booking request and attempts to reserve the specified class."""
        try:
            logger.info("Processing booking...")
            results = await services['booking'].make_multiple_bookings(user_input)
            return CommandHandler._format_booking_results(results)
        except Exception as e:
            logger.error(f"Error handling booking: {e}")
            return "Could not process your booking."

    @IntentionRegistry.register("cancelar", "Cancel existing bookings")
    async def handle_cancellation(services: AgentServices, user_input: str) -> str:
        """Parses the cancellation request and attempts to cancel the specified class."""
        try:
            logger.info("Processing cancellation...")
            results = await services['cancellation'].make_multiple_cancellations(user_input)
            return CommandHandler._format_cancellation_results(results)
        except Exception as e:
            logger.error(f"Error handling cancellation: {e}")
            return "Could not process your cancellation."

    @IntentionRegistry.register("terminar", "End our conversation")
    async def handle_termination(services: AgentServices, user_input: str) -> str:
        """Handles conversation termination."""
        logger.info("User requested termination")
        return "Goodbye! Thanks for using the booking assistant."

    @IntentionRegistry.register("unknown", "Handle unknown requests")
    async def handle_unknown(services: AgentServices, user_input: str) -> str:
        """Handles unrecognised intentions."""
        logger.warning(f"Unrecognised intention: {user_input}")
        return "I didn't understand that. Try asking about your bookings, making reservations, or canceling classes."

    @staticmethod
    def _format_booking_results(results: list[dict[str, Any]]) -> str:
        """Formats the results of a booking operation."""
        if not results:
            return "❌ No bookings could be processed."

        if results[0].get("clarification_needed"):
            booking = results[0].get("booking", {})
            missing = results[0].get("missing", [])
            context = f" for {booking['day']}" if booking.get("day") else ""
            missing_str = " and ".join(missing)
            return f"ℹ️ To book a class{context} I need a bit more information: {missing_str}."

        successful = sum(1 for r in results if r.get("success"))
        total = len(results)

        summary = f"📅 Booking summary: {successful}/{total} successful\n\n"

        for i, result in enumerate(results, 1):
            booking = result.get("booking", {})
            status = "✅ SUCCESS" if result.get("success") else "❌ FAILED"
            summary += f"{i}. {booking.get('day', 'Unknown')} {booking.get('hour', 'Unknown')} {booking.get('activity', 'Unknown')} - {status}\n"

        return summary

    @staticmethod
    def _format_cancellation_results(results: list[dict[str, Any]]) -> str:
        """Formats the results of a cancellation operation."""
        if not results:
            return "❌ No cancellations could be processed."

        if results[0].get("clarification_needed"):
            missing = results[0].get("missing", [])
            missing_str = " and ".join(missing)
            return f"ℹ️ To cancel a class I need a bit more information: {missing_str}."

        successful = sum(1 for r in results if r.get("success"))
        total = len(results)

        summary = f"❌ Cancellation summary: {successful}/{total} successful\n\n"

        for i, result in enumerate(results, 1):
            cancellation = result.get("cancellation", {})
            status = "✅ CANCELLED" if result.get("success") else "❌ FAILED"
            summary += f"{i}. {cancellation.get('day', 'Unknown')} {cancellation.get('hour', 'Unknown')} {cancellation.get('activity', 'Unknown')} - {status}\n"

        return summary
