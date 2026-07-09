# Atlas

A modular, **local-first Windows AI assistant** (Jarvis-style) — voice, vision, an
agentic tool-calling brain, long-term memory, a glass desktop UI, and a plugin
system. Python 3.13. The core is cloud-optional: your data lives on your machine
(SQLite + a local vector store), and only the LLM/TTS calls you configure leave it.

> Proprietary software. See `ARCHITECTURE.md` for the design and `CLAUDE.md` for the
> working notes / conventions.

---

## Requirements

| | |
|---|---|
| **OS** | Windows 10/11 (the core is cross-platform; automation/voice/desktop extras are Windows-only) |
| **Python** | 3.13.x (3.14 is not supported yet) |
| **ffmpeg** | on `PATH` — needed for voice + media (Whisper STT, yt-dlp). `winget install Gyan.FFmpeg` |
| **git** | recommended (updates, `gh` integration) |

Check everything before installing:

```powershell
python scripts\check_deps.py
```

---

## Install

### Option A — one-shot script (recommended, no Poetry)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

It verifies prerequisites, creates `.venv`, installs the app + a sensible extra set,
prompts for API keys (written to `.env`), and runs a first-run smoke test. Useful flags:

```powershell
# choose features, add the browser engine, or use exact pinned versions
scripts\install.ps1 -Extras "voice,desktop,web" -Browser
scripts\install.ps1 -Pinned            # from requirements-full.txt
```

### Option B — pip + venv (non-Poetry)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt          # pinned core only (headless chat)
pip install -e ".[automation,vision,voice,desktop,web]"   # add the features you want
# or the full pinned set: pip install -r requirements-full.txt ; pip install -e . --no-deps
```

`requirements.txt` is the pinned **core**; `requirements-full.txt` is the pinned set with
**all extras** (heavy — includes `torch` via `voice-streaming`).

### Option C — Poetry (development)

```powershell
poetry install --with dev --extras "desktop web voice vision automation"
poetry run assistant --help
```

### Optional backends

- **Browser plugin:** `python -m playwright install chromium`
- **Faster wake word (lower idle CPU):** the `voice-streaming` extra + a free
  [Picovoice](https://picovoice.ai) key (`PICOVOICE_ACCESS_KEY`). The default wake engine
  (OpenWakeWord) needs no key.

---

## Feature extras

Install only what you need — every backend is lazy-imported, so a missing one degrades
gracefully instead of crashing.

| Extra | What it adds |
|---|---|
| `desktop` | PySide6 glass UI (`assistant desktop`) |
| `voice` | push-to-talk voice loop: local Whisper STT, mic/speaker, Cartesia TTS |
| `voice-streaming` | hands-free wake word + VAD + streaming TTS with barge-in (pulls `torch`) |
| `vision` | screen OCR (RapidOCR/ONNX), "describe my screen", PDF text |
| `automation` | Windows control: apps, windows, input, clipboard, volume, screenshots |
| `web` | search/news/wiki, weather, markets, YouTube, downloads, Playwright browser, research |
| `spotify` | Spotify playback plugin (`assistant spotify-login`) |
| `google-calendar` | Google Calendar plugin (`assistant gcal-login`) |

---

## Configuration

Precedence (low → high): **code defaults → `config/config.yaml` `defaults` → selected
profile → `.env` / environment → CLI flags**.

- **`config/config.yaml`** — profiles (`default`, `dev`, `quiet`, `restricted`), the default
  LLM provider, per-provider models, voice settings, security policy, and your
  `user.display_name` (used in the greeting). Select a profile with `--profile <name>`.
- **`.env`** — API keys and secrets (git-ignored). Environment variables use the
  `ASSISTANT_*` prefix, nested with `__` (e.g. `ASSISTANT_LLM__DEFAULT=groq`).
- **Encrypted secret store** — the secure alternative to `.env` for keys. Keys resolve
  env → `.env` → store:

  ```powershell
  assistant secrets set GROQ_API_KEY      # hidden prompt; needs a real terminal
  assistant secrets list
  ```

**API keys** (set the one(s) for the provider you use): `GROQ_API_KEY` (default LLM),
`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `CARTESIA_API_KEY` (TTS),
`PICOVOICE_ACCESS_KEY` (optional wake engine). `ollama` needs no key.

---

## Running

```powershell
assistant                 # start the service
assistant chat            # interactive terminal chat (--simple for the single-LLM loop)
assistant desktop         # glass desktop UI (needs the 'desktop' extra)
assistant listen          # push-to-talk / hands-free voice (needs 'voice' + ffmpeg)
assistant mic-test        # audio device diagnostic
assistant -p dev          # run with the 'dev' profile (--debug also available)
python scripts\check_deps.py   # prerequisite check ("doctor")
```

Integrations: `assistant spotify-login`, `assistant gcal-login` (one-time OAuth, tokens
stored in the encrypted secret store).

---

## Wake words

Voice runs in **streaming mode** by default (`voice.mode: streaming`) — hands-free: a wake
word starts a turn, VAD detects when you stop, and the reply streams to TTS with barge-in.
Set `voice.mode: simple` for plain push-to-talk.

- **Default engine: OpenWakeWord** — keyless. Ships **"jarvis"** (say *"hey jarvis"*).
  Configure active words under `voice.*` in `config/config.yaml`.
- **Optional engine: Picovoice Porcupine** — lower idle CPU, built-in "jarvis"/"computer";
  needs a free `PICOVOICE_ACCESS_KEY`.

If a wake/streaming backend is unavailable, voice **auto-falls back** to simple push-to-talk
rather than failing.

---

## Adding a new plugin

Plugins are auto-discovered — there is **no registration list**. Copy the template and drop
it in:

1. Copy **`PLUGIN_TEMPLATE.py`** → `src/assistant/plugins/builtin/<your_name>.py`
   (snake_case; a leading `_` is ignored). One plugin per module.
2. Fill in `metadata` (name/description/permissions/`risk`), the JSON-Schema `parameters`,
   and `async execute(arguments) -> str`. Keep the module-scope
   `create_plugin(services) -> Plugin` factory — the loader calls it.
3. Return expected failures as `"ERROR: ..."` strings (the model reacts to them); *raise*
   only for bugs. Never put secrets in the return value — it goes to the LLM.
4. Set `risk="confirm"`/`"dangerous"` for side effects beyond the app's own data; the
   confirmation gate enforces it. Need storage? add a migration + repository (never raw
   SQL). Notify the user asynchronously? publish a bus event.
5. Add `tests/plugins/test_<your_name>.py`. The shared harness
   (`tests/plugins/test_plugin_contract.py`) already contract-tests every discovered plugin
   for free.

Third-party **integrations** (Spotify, Google Calendar) live in their own package
`src/assistant/plugins/<service>/` with a `create_plugin` re-exported from `__init__` — the
loader discovers those too.

---

## Development

```powershell
poetry install --with dev --extras desktop
poetry run pytest                              # tests
poetry run pytest --cov=assistant              # with coverage
poetry run ruff check .                        # lint
poetry run ruff format .                       # format
poetry run mypy                                # strict type check
```

CI (GitHub Actions, `.github/workflows/ci.yml`) runs ruff + mypy + pytest with coverage on
every push. To regenerate the pinned requirements after changing dependencies:

```powershell
poetry lock
poetry export -f requirements.txt --output requirements.txt --without-hashes
poetry export -f requirements.txt --output requirements-full.txt --without-hashes --all-extras
```
