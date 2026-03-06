from playwright.async_api import async_playwright, BrowserContext, Page, Playwright
from config.settings import settings

class PlaywrightManager:
    async def start(self) -> tuple[Playwright, BrowserContext, Page]:
        """Launches a persistent Chromium context reusing the configured user profile."""
        pw = await async_playwright().start()
        browser = await pw.chromium.launch_persistent_context(
            user_data_dir=settings.CHROME_USER_DATA_DIR,
            headless=settings.HEADLESS
        )
        page = await browser.new_page()
        return pw, browser, page

    async def close(self, pw: Playwright, browser: BrowserContext) -> None:
        """Closes the browser context and stops the Playwright instance."""
        await browser.close()
        await pw.stop()