"""
Shared platform constants.
"""


class PlatformConstants:
    """Day codes and navigation constants for the booking platform."""

    # Training days (Sunday excluded)
    TRAINING_DAYS_CODES = ['L', 'M', 'X', 'J', 'V', 'S']

    TRAINING_DAYS_NAMES = [
        'lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado'
    ]

    DAY_MAPPING = {
        "lunes": "L",
        "martes": "M",
        "miercoles": "X",
        "miércoles": "X",  # accented variant
        "jueves": "J",
        "viernes": "V",
        "sabado": "S",
        "sábado": "S"  # accented variant
    }

    CODE_TO_DAY = {
        "L": "lunes",
        "M": "martes",
        "X": "miercoles",
        "J": "jueves",
        "V": "viernes",
        "S": "sabado"
    }

    @classmethod
    def get_training_days(cls) -> tuple[list[str], list[str]]:
        """Returns a (codes, names) tuple for all training days."""
        return cls.TRAINING_DAYS_CODES, cls.TRAINING_DAYS_NAMES

    @classmethod
    def get_day_code(cls, day_name: str) -> str | None:
        """Converts a day name to its platform navigation code."""
        return cls.DAY_MAPPING.get(day_name.lower())

    @classmethod
    def get_day_name(cls, day_code: str) -> str | None:
        """Converts a platform navigation code to its day name."""
        return cls.CODE_TO_DAY.get(day_code.upper())
