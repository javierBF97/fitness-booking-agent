import json
from typing import TYPE_CHECKING
from loguru import logger
from src.agent.core.intention_registry import IntentionRegistry

if TYPE_CHECKING:
    from src.llm.llm_manager import LLMManager


class IntentionInterpreter:
    def __init__(self, llm_manager: "LLMManager") -> None:
        self.llm_manager = llm_manager

    async def interpret(self, user_input: str) -> str:
        """Classifies user input into a registered intention using the LLM."""
        try:
            valid_intentions = IntentionRegistry.get_registered_intentions()

            # Fallback if registry is empty
            if not valid_intentions:
                valid_intentions = ["reservar", "consultar", "consultar_wods", "consultar_wod_dia", "cancelar", "terminar", "unknown"]
                logger.warning("Registry empty, using fallback intentions")

            system_message = f"""
You are an intention classifier for a sports class booking system.

CRITICAL INSTRUCTION: Reply with ONLY one of these exact words:
{' | '.join(valid_intentions)}

AVAILABLE INTENTIONS:
- reservar: User wants to book new classes
- consultar: User wants to see ALL their booked classes (basic info only)
- consultar_wods: User wants to see ALL their booked classes AND their WODs/workouts
- consultar_wod_dia: User wants to see the WOD for ONE SPECIFIC DAY
- cancelar: User wants to cancel already booked classes
- terminar: User wants to exit the program

KEY RULE FOR consultar_wod_dia:
- If a specific day is mentioned along with wod/workout
- "what wod do I have on Wednesday", "Thursday's wod", "today's workout", "what's on Monday"

EXAMPLES:
"I want to see my classes this week" → consultar
"show me my classes" → consultar
"what workouts do I have" → consultar_wods
"what wod do I have on Wednesday" → consultar_wod_dia
"Thursday's wod" → consultar_wod_dia
"book crossfit" → reservar

Reply with ONLY the exact intention from the available list.
"""

            prompt = f'User: "{user_input}"'
            response = await self.llm_manager.generate_response(prompt, system_message)

            intention = response.strip().lower()

            if intention not in valid_intentions:
                logger.warning(f"Invalid intention from LLM: '{intention}'. Falling back to 'unknown'")
                intention = "unknown"

            logger.info(f"Intention: {intention} (registry has {len(valid_intentions)} intentions)")
            return intention

        except Exception as e:
            logger.error(f"Error interpreting intention: {e}")
            return "unknown"

    async def extract_day_from_query(self, user_input: str) -> str:
        """Extracts a specific day name from a user query."""
        try:
            system_message = """
Extract ONLY the day of the week name.

VALID RESPONSES: lunes, martes, miercoles, jueves, viernes, sabado, domingo, hoy, mañana, no_especificado

CRITICAL INSTRUCTION:
- Reply with ONE SINGLE WORD
- Do NOT use uppercase
- Do NOT add explanations
- Do NOT use phrases
- Do NOT use asterisks or bold

EXAMPLES:
"what wod do I have on Wednesday" → miercoles
"Thursday's wod" → jueves
"today's workout" → hoy
"what's tomorrow" → mañana
"I want to see workouts" → no_especificado
"""

            prompt = f"""User says: "{user_input}"

Which specific day is mentioned?"""

            response = await self.llm_manager.generate_response(prompt, system_message)
            day = response.strip().lower()

            logger.info(f"Day extracted: {day}")
            return day

        except Exception as e:
            logger.error(f"Error extracting day: {e}")
            return "no_especificado"
