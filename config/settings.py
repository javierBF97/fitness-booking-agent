from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Only the key for the active LLM is required; the others can be left blank
    OPENAI_API_KEY: str = ""
    PERPLEXITY_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    ACTIVE_LLM: str = "openai"
    OPENAI_MODEL: str = "gpt-4.1-mini"
    PERPLEXITY_MODEL: str = "sonar"
    CLAUDE_MODEL: str = "claude-sonnet-4-6"

    HEADLESS: bool = True
    CHROME_USER_DATA_DIR: str = ""
    PLATFORM_URL: str

    PAGE_WAIT_MS: int = 2000       # after a generic page interaction
    PAGE_LOAD_WAIT_MS: int = 3000  # after navigation or modal open
    NAV_CLICK_WAIT_MS: int = 1500  # after clicking a day tab

    CANCEL_DELAY_MS: int = 1500
    BOOKING_DELAY_S: int = 60      # platform-enforced cooldown between bookings

    LOG_LEVEL: str = "INFO"

    @model_validator(mode="after")
    def check_active_llm_key(self) -> "Settings":
        required = {
            "openai": self.OPENAI_API_KEY,
            "claude": self.ANTHROPIC_API_KEY,
            "perplexity": self.PERPLEXITY_API_KEY,
        }
        if not required.get(self.ACTIVE_LLM):
            raise ValueError(
                f"ACTIVE_LLM='{self.ACTIVE_LLM}' but the corresponding API key is not set in .env"
            )
        if not self.CHROME_USER_DATA_DIR:
            raise ValueError(
                "CHROME_USER_DATA_DIR is not set in .env.\n"
                "Set it to the path of your Chromium profile directory:\n"
                "  Windows: C:\\Users\\<user>\\AppData\\Local\\Chromium\\User Data\\Default\n"
                "  macOS:   /Users/<user>/Library/Application Support/Chromium/Default\n"
                "  Linux:   /home/<user>/.config/chromium/Default\n"
                "The browser must be closed before running the agent."
            )
        return self

    class Config:
        env_file = ".env"


settings = Settings()
