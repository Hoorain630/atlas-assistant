# Atlas — Manual Smoke-Test Checklist

A repeatable, by-hand pass for the parts that **cannot** be unit-tested: live audio
(wake word, barge-in, TTS), the GUI launch/expand flow, and real LLM provider calls.
The automated suite (`poetry run pytest`, 600+ tests) covers everything else — run it
first; this checklist is only for the hardware/GUI/network surface.

- Mark each row **PASS / FAIL / N-A** and note the build (`git rev-parse --short HEAD`).
- Date: __________  Build: __________  Tester: __________

---

## 0. Preconditions

| # | Check | Result |
|---|---|---|
| 0.1 | `python scripts\check_deps.py` — Python 3.13 OK, ffmpeg present (needed for voice) | ☐ |
| 0.2 | `.env` (or secret store) has a working `GROQ_API_KEY`; `CARTESIA_API_KEY` for TTS | ☐ |
| 0.3 | `poetry run pytest -q` (or `.venv` + `pytest`) is green | ☐ |

---

## 1. Install & CLI (from a clean checkout)

| # | Step | Expected | Result |
|---|---|---|---|
| 1.1 | `powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -NoKeys -Extras "desktop,web"` | venv created, install succeeds, smoke test prints "import + CLI OK" | ☐ |
| 1.2 | `.\.venv\Scripts\Activate.ps1` then `assistant --help` | subcommands listed (chat, desktop, listen, secrets, spotify-login, gcal-login…) | ☐ |
| 1.3 | `assistant secrets set GROQ_API_KEY` then `assistant secrets list` | key stored (hidden prompt), listed as present | ☐ |

---

## 2. Live LLM provider calls

Ask a trivial question and confirm a real answer (not an error). Repeat per provider.

| # | Command | Expected | Result |
|---|---|---|---|
| 2.1 | `assistant chat --provider groq` → "what is 2+2?" | answers "4" (default provider) | ☐ |
| 2.2 | `assistant chat --provider gemini` → "what is 2+2?" | answers; needs `GEMINI_API_KEY` | ☐ |
| 2.3 | `assistant chat --provider ollama` → "what is 2+2?" | answers via local Ollama (no key; `ollama serve` running + a pulled model) | ☐ |
| 2.4 | In chat, ask a tool question: "what's the weather in London?" | routes to a tool, returns real data (web extra) | ☐ |
| 2.5 | Ask "remember that my favourite colour is teal", then in a new turn "what's my favourite colour?" | stores + recalls (long-term memory) | ☐ |
| 2.6 | Wrong/blank key for a provider | clear error message, **no crash**, turn rolls back | ☐ |

---

## 3. GUI launch / expand flow (`desktop` extra)

| # | Step | Expected | Result |
|---|---|---|---|
| 3.1 | `assistant desktop` | boots to a floating **orb/bubble** on top of everything (no console errors) | ☐ |
| 3.2 | Click the bubble | expands to the **Home dashboard** — full-bleed atmosphere, greeting "Good {morning/…}, {name}.", centered orb, action row, Focus/Today cards top-right | ☐ |
| 3.3 | Only **one** window; the bubble hides on expand (no leftover/overlapping "previous UI") | one window, no duplicate orb/square | ☐ |
| 3.4 | Type in the top search bar → Enter | **Conversation panel** slides in; a real reply appears; **no** "routed to …" text shown to the user | ☐ |
| 3.5 | Dismiss the conversation (✕) | returns to the clean hero; shortcuts reappear | ☐ |
| 3.6 | Click an action shortcut (Write/Analyze/…) | primes the search bar with that verb, focus in the field | ☐ |
| 3.7 | Press **Ctrl+K** | command palette opens; typing filters; "Ask Atlas: …" fallthrough works | ☐ |
| 3.8 | Click the theme toggle (◐) | whole UI restyles to dark glass and back, live | ☐ |
| 3.9 | Sidebar → **Settings** | admin tabs render (Dashboard/Settings/Plugins/Memory/**Logs**); Logs shows the routing lines that are hidden from chat | ☐ |
| 3.10 | Window controls (– ▢ ✕, right-aligned) minimize / maximize / collapse | behave like Windows controls; ✕/Esc collapses to the bubble | ☐ |
| 3.11 | Cold start: Memory card briefly shows "…" then a number | no empty card grid; fast cards appear immediately | ☐ |

---

## 4. Voice — simple push-to-talk (`voice` extra + ffmpeg)

| # | Step | Expected | Result |
|---|---|---|---|
| 4.1 | `assistant mic-test` | detects a mic, shows input levels moving when you speak | ☐ |
| 4.2 | Set `voice.mode: simple`; `assistant listen`; hold the hotkey, speak, release | transcribes (Whisper), answers, **speaks the reply (TTS)** | ☐ |
| 4.3 | Very short/empty press | "(too short)" / "(didn't catch that)", no crash | ☐ |
| 4.4 | Reply audio is intelligible and not clipped | clean audio out | ☐ |

---

## 5. Voice — streaming / wake word (`voice-streaming` extra)

| # | Step | Expected | Result |
|---|---|---|---|
| 5.1 | `voice.mode: streaming`; `assistant listen` | starts hands-free, idle, waiting for the wake word | ☐ |
| 5.2 | Say **"hey jarvis"** (OpenWakeWord, keyless default) | wakes, starts listening (state → listening) | ☐ |
| 5.3 | Speak a request, then stop talking | VAD ends the turn; partial transcript → answer → streaming TTS | ☐ |
| 5.4 | **Barge-in:** while it is speaking, start talking over it | TTS stops ~immediately (AEC + VAD on cleaned signal); it listens to you | ☐ |
| 5.5 | Confirm it does **not** self-interrupt on its own TTS (AEC working) | keeps speaking its full reply when you're silent | ☐ |
| 5.6 | Remove/disable the AEC backend | falls back to `barge_in: false` with a clear log, **no crash** | ☐ |
| 5.7 | Optional: Porcupine engine + `PICOVOICE_ACCESS_KEY` | wakes on built-in "jarvis"/"computer" | ☐ |
| 5.8 | **Desktop voice:** `assistant desktop` (voice-streaming extra + ffmpeg + Cartesia key installed) | "Voice ready — say *hey jarvis*" notification appears after model load | ☐ |
| 5.9 | With the window open, say "hey jarvis", then a request | transcript + reply appear in the chat panel; the reply is spoken; the **orb ring moves with the actual TTS audio** | ☐ |
| 5.10 | Without the voice extras installed, `assistant desktop` | "Voice unavailable" notification; app runs text-only, no crash | ☐ |

---

## 6. Integrations & safety (optional)

| # | Step | Expected | Result |
|---|---|---|---|
| 6.1 | `assistant spotify-login` (after storing client id/secret) | browser OAuth, refresh token stored; "play/pause/next" works (Premium + active device) | ☐ |
| 6.2 | `assistant gcal-login` | browser OAuth; "what's on my calendar" / "sync my calendar" works | ☐ |
| 6.3 | Ask the assistant to delete a file / shut down (console) | **confirmation gate** prompts y/n; anything but yes blocks it | ☐ |
| 6.4 | Same request in `assistant desktop` | an **approval dialog** appears (risk badge, argument preview); Deny/Esc/close blocks; Allow runs it | ☐ |
| 6.5 | Ignore the GUI dialog until the timeout | the action is **denied automatically** (fail-closed), dialog disappears, app keeps working | ☐ |

---

### Notes / defects found

_(record anything that failed, with the exact step and observed behavior)_
