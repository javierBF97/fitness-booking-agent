# AI Booking Agent

A conversational AI agent that automates gym class reservations. It combines Playwright browser automation with LLM-powered decision making to handle natural language instructions end-to-end.

## How it works

The agent applies AI at four distinct layers on every user message:

1. **Intent classification** — an LLM maps the user's message to a registered action (`book`, `cancel`, `query`, `wod`, etc.)
2. **Adaptive navigation** — rather than hardcoding which element represents each day of the week, the agent scans all clickable elements on the page at runtime, sends the candidates to the LLM, and lets it identify the day tabs. The mapping is cached for the session.
3. **Page understanding** — the agent reads the page's full visible text and asks the LLM to identify which classes are bookable, already reserved, or cancellable — without parsing the DOM structure.
4. **Action execution** — Playwright clicks the appropriate elements based on the LLM's output.

## Features

- **Query** booked classes for the week
- **View WODs** (workouts) for booked classes
- **Book** new classes by natural language description
- **Cancel** existing bookings
- **Multi-turn context** — if a booking request is missing details (e.g. no time specified), the agent asks for clarification and remembers the partial context for the next message
- **Multi-LLM** support — switch between OpenAI, Anthropic, and Perplexity via config

## Requirements

- Python 3.12+
- Chromium with an active session on your booking platform (see [Session setup](#session-setup) below)
- An API key for at least one supported LLM (OpenAI, Anthropic, or Perplexity)

## Installation

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

## Session setup

The agent reuses your existing Chromium profile so it can access your gym's booking platform without having to handle login flows. You need to authenticate once manually before running the agent.

1. Find the path to your Chromium profile:

   | OS      | Default path |
   |---------|--------------|
   | Windows | `C:\Users\<user>\AppData\Local\Chromium\User Data\Default` |
   | macOS   | `/Users/<user>/Library/Application Support/Chromium/Default` |
   | Linux   | `/home/<user>/.config/chromium/Default` |

2. Open Chromium using that profile, navigate to your gym's booking page, and log in.

3. Close Chromium completely before running the agent. The agent and Chromium cannot share the same profile at the same time.

4. Set `CHROME_USER_DATA_DIR` in your `.env` to the path from step 1.

> **Note:** You only need to do this once. As long as your session cookie is still valid, the agent will remain logged in across runs.

## Configuration

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env   # Linux / macOS
copy .env.example .env  # Windows
```

Then open `.env` and set the following:

**Required:**

| Variable | Description |
|---|---|
| `PLATFORM_URL` | Full URL of the booking page on your gym's platform |
| `CHROME_USER_DATA_DIR` | Path to the Chromium profile with an active session (see above) |
| `ACTIVE_LLM` | LLM to use: `openai`, `claude`, or `perplexity` |
| `OPENAI_API_KEY` | Required if `ACTIVE_LLM=openai` |
| `ANTHROPIC_API_KEY` | Required if `ACTIVE_LLM=claude` |
| `PERPLEXITY_API_KEY` | Required if `ACTIVE_LLM=perplexity` |

You only need the API key for the LLM you intend to use. The application will fail at startup if the key for the active LLM is missing.

## Usage

```bash
python main.py
```

The agent opens the browser, navigates to the booking platform, and waits for instructions:

```
🤖 Hello! I'm your Fitness booking assistant.
You can ask me to:
   • Check your booked classes
   • View weekly WODs and workouts
   • View WOD for specific day
   • Book new classes
   • Cancel existing bookings

👤 What do you need?
```

### Example commands

```
book crossfit on monday at 17:30
cancel my thursday class
what classes do I have this week?
what WOD do I have on wednesday?
show me all my workouts for the week
exit
```

## Advanced configuration

All values have sensible defaults and can be overridden in `.env`:

| Variable | Description | Default |
|---|---|---|
| `OPENAI_MODEL` | OpenAI model name | `gpt-4.1-mini` |
| `CLAUDE_MODEL` | Anthropic model name | `claude-sonnet-4-6` |
| `PERPLEXITY_MODEL` | Perplexity model name | `sonar` |
| `HEADLESS` | Run browser without a window | `true` |
| `LOG_LEVEL` | Logging level (`DEBUG`, `INFO`, `WARNING`) | `INFO` |
| `PAGE_WAIT_MS` | Standard wait after page interaction (ms) | `2000` |
| `PAGE_LOAD_WAIT_MS` | Wait after navigation or modal open (ms) | `3000` |
| `NAV_CLICK_WAIT_MS` | Wait after day navigation click (ms) | `1500` |
| `BOOKING_DELAY_S` | Pause between consecutive bookings (s) | `60` |
| `CANCEL_DELAY_MS` | Pause between consecutive cancellations (ms) | `1500` |

## Architecture

```
main.py
└─ BookingAgent                # Main orchestrator
   ├─ IntentionInterpreter     # Classifies user intent via LLM
   ├─ IntentionRegistry        # Decorator-based handler dispatch
   ├─ CommandHandler           # Registers all intention handlers at import time
   ├─ NavigationService        # AI-driven day navigation
   ├─ BookingService           # Books classes (LLM + Playwright)
   ├─ CancellationService      # Cancels classes (LLM + Playwright)
   ├─ QueryService             # Queries bookings and WODs (LLM + Playwright)
   └─ LLMManager               # Multi-LLM router (lazy instantiation)
```

### Adding a new command

To add a new intent (e.g. a `stats` command), add a function to `src/agent/handlers/command_handler.py`:

```python
@IntentionRegistry.register("stats", "View your training stats")
async def handle_stats(services: dict[str, Any], user_input: str) -> str:
    ...
```

Then add the new intent to the system prompt in `IntentionInterpreter.interpret` so the LLM knows it exists.
