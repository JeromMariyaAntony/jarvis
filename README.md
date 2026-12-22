# J.A.R.V.I.S. — voice-controlled computer assistant

Talk to your computer and watch it work. Say **"Jarvis"** or **"Hey Jarvis"**, ask for
anything, and JARVIS sees your screen, then clicks, types, opens apps, runs commands,
searches the web or hands whole coding projects to Claude Code, telling you what it did
out loud. It works like ChatGPT's *Skydive* and runs on your own Windows PC, powered by Claude.

**Live UI:** https://jerommariyaantony.github.io/jarvis/ (also installs on your phone as an app)

```
"Jarvis, open Spotify and play some focus music."
"Hey Jarvis, what's on my screen right now?"
"Jarvis, search YouTube for the latest SpaceX launch."
"Jarvis, how much battery and disk space do I have?"
"Jarvis, build me a portfolio website in my projects folder."   → runs Claude Code in the background
"Jarvis, stop."
```

## What it does

| | |
|---|---|
| **Hands-free** | Starts when you sign in to Windows, comes back after the laptop wakes up, and is listening right away. Closed the window? Say "Jarvis" and it opens again: while no JARVIS window is open, Windows' built-in offline speech recognizer listens for the name only (nothing is recorded or sent). |
| **Sees and acts in real time** | Every command carries a live screenshot. JARVIS drives the mouse and keyboard with Claude's computer-use toolset, and the HUD shows what it sees and each action as it happens. |
| **Fast paths** | Launches apps, opens sites and runs PowerShell directly instead of clicking around, so common requests finish in seconds. |
| **Claude Code jobs** | Coding and project work (apps, websites, scripts, bug fixes, refactors) goes to Claude Code running headless in the background. JARVIS stays free and announces the result when it's done. |
| **Web knowledge** | Web search and page reading for news, weather, prices and scores. |
| **Talks like Claude** | Warm, natural replies in a neural voice (Edge's "Natural" voices on Windows). It stays active: everything you say is a command, with no wake word needed, until you say "stop". Then it pauses until you say "Jarvis" again. It waits until you've finished a sentence (longer if you trail off on "and" or "because") and sends it as one request. Talk over it and it stops talking at once and listens, and the rest of that answer stays on screen. "Stop" (or "cancel", "never mind") also stops the work it's doing. It tells its own voice from yours by comparing words loosely ("4:30" and "four thirty" count as the same), so it doesn't answer itself. |
| **Shows its work** | While JARVIS operates your computer, the screen edges glow, the pointer glides visibly to each target, a ring marks every click, a sweep shows when it reads the screen, a frame marks what it zooms into, and captions show each step, what it says and what you say. The overlay ignores the mouse and is hidden from screenshots, so JARVIS never sees it. Preview: `python agent/overlay.py --demo`. |
| **Phone** | Use JARVIS on your phone, either on its own (browser mode) or as a remote control for your laptop through a secure tunnel. |

## How it works

```mermaid
flowchart LR
    subgraph Browser["JARVIS window (local or GitHub Pages) / phone"]
        Mic[Web Speech<br>wake word + dictation] --> UI[HUD: orb, conversation,<br>live vision, action timeline]
        UI --> TTS[Speech synthesis]
    end
    subgraph PC["Your PC — agent/ (Python, 127.0.0.1:8765)"]
        Loop[Claude agent loop<br>streaming, interruptible]
        Loop --> Computer[computer.py<br>screenshots, mouse, keyboard]
        Loop --> Tools[pc_tools.py<br>open app/url, PowerShell]
        Loop --> Jobs[jobs.py<br>Claude Code in background]
    end
    UI <-- "WebSocket + pair code" --> Loop
    Loop <-- "Messages API" --> Claude[(Claude Opus 5.5<br>computer use · web search)]
    Phone[Phone] -. "optional Cloudflare tunnel" .-> Loop
```

- **Voice runs in the browser.** It uses the Web Speech API (Chrome and Edge) for the wake word and dictation, and the browser's voices for speech. Edge's "Natural" voices sound best.
- **The agent runs on your PC.** It holds the conversation and calls Claude (`claude-opus-5-5`) with the `computer_toolset_20260801` toolset, web search and fetch, and its own tools. It executes every action locally.
- **The UI is static** (`web/`). GitHub Pages hosts it from the `gh-pages` branch (run `deploy-web.bat` after changing it), and the agent also serves its own copy at `http://localhost:8765`.

## Quick start (Windows)

1. **Install Python 3.10+** from [python.org](https://www.python.org/downloads/) and tick "Add to PATH". Microsoft Edge or Google Chrome is needed for voice.
2. **Choose how JARVIS thinks:**
   - **No API key (Claude Code mode):** if the [Claude Code CLI](https://code.claude.com) is installed and signed in, JARVIS uses it automatically. There's no extra cost; usage counts toward your Claude plan. See [Claude Code mode](#claude-code-mode-no-api-key).
   - **Fastest (Claude API):** get an API key at [platform.claude.com → API keys](https://platform.claude.com/settings/keys). This needs a Claude Console account with credits, which is separate from a claude.ai subscription.
3. **Get the code:**
   ```bash
   git clone https://github.com/JeromMariyaAntony/jarvis.git
   ```
4. **Double-click `start-jarvis.bat`.** The first run installs everything, then the JARVIS window opens.
5. **API key only:** paste it into the box in the conversation panel and click **Connect**. JARVIS checks it with Anthropic and saves it to `agent\.env` on your PC, with no restart needed. (The box only appears when neither Claude Code nor a key is available.)
6. **Allow the microphone** when asked, then say **"Hey Jarvis, what can you do?"**

### Make it fully hands-free

Double-click **`install-autostart.bat`**. From then on JARVIS starts silently when you sign in, reopens its window after the laptop wakes from sleep, and is always listening for "Jarvis". It also appears in the Start menu as *JARVIS*.

- `stop-jarvis.bat` stops it.
- `uninstall-autostart.bat` removes the auto-start.

## Claude Code mode (no API key)

Without an API key, JARVIS runs each command through Claude Code (`claude -p`) on the login Claude Code already uses. Usage counts toward your Claude plan's limits, with no API billing.

- **Capabilities:** it can do everything Claude Code can: PowerShell, files, coding and web search. It sees and operates the screen through `agent/screen.py` (screenshot, click, type, scroll, focus a window), so the Vision panel and action timeline still work.
- **Speed:** one Claude Code session stays open with JARVIS's own screen tools loaded (`agent/screen_mcp.py`): it does several steps in one go and gets the new screenshot back in the same step, and replies are spoken as they're written. Chat starts talking in about a second; clicking 12 × 9 on Calculator takes about 9 seconds. It runs on Claude Opus 5.5. **Balanced** (the default) thinks things through; **Quick** answers faster with less thinking. If you've connected Gmail or Google Calendar to your Claude account, JARVIS uses them for email and calendar questions instead of reading the screen.
- **Memory:** the conversation continues across commands and starts fresh after 30 idle minutes, or when you press reset.
- **Switching:** add an API key at any time and JARVIS switches to the API automatically. Set `JARVIS_BRAIN` to force one mode.

## On your phone

**Option A — JARVIS on its own (browser mode, needs a paid API key).** Open https://jerommariyaantony.github.io/jarvis/ in Chrome (Android) or Safari (iPhone) and choose *Add to Home Screen*. In ⚙ Settings, add your Anthropic API key; it stays on the phone. Tap the orb and talk. It can chat, search the web, open links and set timers.

**Option B (free) — talk to JARVIS on your laptop from anywhere.** It runs on your laptop's Claude Code login, so the phone needs no key.
1. On the laptop, run **`setup-phone.bat`**. It installs Cloudflare's tunnel tool and turns on `JARVIS_REMOTE`. Then restart JARVIS.
2. On the laptop, open ⚙ Settings in the JARVIS window and **scan the QR code** with your phone.
3. Your phone is now paired. Talk to it and JARVIS works on your laptop while the Vision panel shows you its screen.

The QR code contains your pair code: anyone who has it can control your PC, so keep it private. The tunnel address changes each time JARVIS restarts; scan again when it does.

> A web app can't operate other apps on the phone itself. On phones, tap the orb to talk: always-on listening needs the page open in the foreground, and Android beeps each time listening restarts.

## Coding and project work (Claude Code)

If the [Claude Code CLI](https://code.claude.com) is installed and signed in, JARVIS gets a `claude_code` tool. Ask for real work:

> "Jarvis, create a Flask to-do app with SQLite in a folder called todo-app and run its tests."

JARVIS starts `claude -p` in the background (new projects go in `~/JarvisProjects`), says it's on it, and stays available. When the job finishes you hear a summary. You can also ask "Jarvis, how's the coding job going?" or "cancel job 2".

Jobs run with `--permission-mode auto` by default: Claude Code's safety classifier approves routine actions and blocks risky ones. Change it with `JARVIS_CLAUDE_CODE_PERMISSION_MODE`.

## Safety

JARVIS operates your real computer with your permissions. Built-in guardrails:

- **Emergency stop:** say "stop", press **Esc** in the JARVIS window, or slam the mouse into any screen corner.
- **Asks before acting** on anything irreversible or outward-facing: sending messages, purchases, deleting files, posting, installing software, shutting down.
- **Ignores instructions found on screen**, in web pages or in documents (prompt-injection defence). It only takes orders from you.
- **Locked-down agent:** it listens on `127.0.0.1` only. Browser connections are accepted only from its own page and your GitHub Pages site, and every client must present the pair code.
- **Privacy:** screenshots of your screen are sent to the Anthropic API to decide each action. Close anything sensitive first, or set `JARVIS_AUTO_SCREENSHOT=false` so it only looks when it needs to. Voice recognition uses your browser's speech service (Google for Chrome, Microsoft for Edge).
- Set `JARVIS_ALLOW_SHELL=false` to disable PowerShell access.

## Configuration (`agent/.env`)

| Setting | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Your API key. The JARVIS window fills this in when you paste a key; you can also edit it here. |
| `JARVIS_LOCATION` | — | Your city, for weather and local answers. |
| `JARVIS_SPEED` | `balanced` | `quick` (low effort), `balanced` (medium), `turbo` (fast mode: quicker, 2× token price). Also switchable in the UI. |
| `JARVIS_OPEN_UI` | `local` | Window opened at start: `local`, `online` or `none`. |
| `JARVIS_REOPEN_ON_WAKE` | `true` | Reopen the window after the laptop wakes. |
| `JARVIS_REMOTE` | `false` | Phone access through a Cloudflare tunnel. |
| `JARVIS_ALLOW_SHELL` | `true` | Allow PowerShell commands. |
| `JARVIS_AUTO_SCREENSHOT` | `true` | Attach a screenshot to every command. |
| `JARVIS_WORKSPACE` | `~/JarvisProjects` | Where Claude Code jobs create new projects. |
| `JARVIS_CLAUDE_CODE_PERMISSION_MODE` | `auto` | `auto`, `acceptEdits` or `bypassPermissions`. |
| `JARVIS_BRAIN` | `auto` | `auto` (the API when a key or sign-in exists, otherwise Claude Code), `api` or `claude_code`. |
| `JARVIS_MODEL` | `claude-opus-5-5` | Claude model for the API mode. |
| `JARVIS_CC_MODEL` | `claude-opus-5-5` | Model for Claude Code mode (empty: Claude Code's default for your plan). |
| `JARVIS_CC_CHROME` | `true` | Let Claude Code use Claude in Chrome, so JARVIS reads and works websites in your own signed-in Chrome as text (much faster and more accurate than screenshots). |
| `JARVIS_WAKE_LISTENER` | `true` | While no JARVIS window is open, listen for "Jarvis" (offline, Windows only) and open the window. |
| `JARVIS_OVERLAY` | `true` | Show JARVIS's work on screen (glow, pointer, click rings, captions). Windows only. |
| `JARVIS_CURSOR_GLIDE` | `0.3` | Longest pointer glide in seconds, so you can follow it. `0` jumps instantly. |
| `JARVIS_PORT` | `8765` | Local port. |

JARVIS keeps notes about you (which inbox "my university email" means, words the speech recognizer usually gets wrong) in `CLAUDE.md` in its workspace folder (`~/JarvisProjects`). Claude Code loads it at the start of every session, and JARVIS adds to it as it learns. It stays on your computer and isn't part of this repo.

**Cost:** JARVIS uses Claude Opus 5.5 ($4 input / $20 output per million tokens; cached input is much cheaper). Each screenshot is about 1,400 input tokens, so a simple command costs a cent or two and a long multi-step task more. Turbo mode doubles the token price. Claude Code mode and Claude Code jobs use your Claude plan instead, with no API charges.

## Troubleshooting

- **The pill says "Agent offline".** JARVIS isn't running: start `start-jarvis.bat`. To read its log, open `agent\jarvis.log`.
- **It doesn't hear me.** Check the mic button is lit (cyan) and the browser has microphone permission. Voice needs Chrome or Edge, and recognition needs internet.
- **No voice.** Click anywhere in the window once if a banner asks. Pick a different voice in ⚙ Settings; Edge "Natural" voices sound best.
- **The online page can't reach the agent.** Chrome or Edge may ask to let the site "access other apps and services on this device". Allow it. Otherwise use the local window at `http://localhost:8765`.
- **Clicks land in the wrong place.** Use your main monitor. JARVIS works on the primary display, and display scaling is handled automatically.

## Project layout

```
agent/            Python desktop agent
  jarvis_agent.py   server, Claude agent loop, UI launcher, wake-from-sleep
  computer.py       computer-use actions (screenshots, mouse, keyboard, zoom)
  pc_tools.py       open apps / URLs, PowerShell
  jobs.py           background Claude Code jobs
  remote.py         optional phone tunnel + QR code
  cc_brain.py       Claude Code mode (no API key)
  screen.py         screen helper used in Claude Code mode
  overlay.py        on-screen overlay that shows JARVIS at work
  screen_mcp.py     screen tools (look, act) for the Claude Code session
  wake.py, wake_listener.ps1   opens the window when you say "Jarvis" with it closed
web/              Static HUD (GitHub Pages + served locally)
  index.html, styles.css, app.js   voice, orb, live vision, agent link
  brain-browser.js                 browser mode (no agent)
scripts/          PowerShell helpers behind the .bat files
*.bat             start / stop / autostart / phone setup / deploy-web
```

## License

MIT. See [LICENSE](LICENSE).
