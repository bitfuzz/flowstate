# FocusFlow

A local AI-powered focus assistant that tracks your intent, monitors active applications, and delivers intelligent nudges when attention drifts. Uses Qwen 0.6B running locally via Ollama for 100% privacy.

## Prerequisites

- Python 3.11+
- [Ollama](https://ollama.ai) installed and running
- Qwen model pulled: `ollama pull qwen3:0.6b`

## Install

```bash
cd focusflow
pip install -r requirements.txt
```

## Run

1. Start Ollama in a separate terminal:
   ```bash
   ollama serve
   ```

2. Launch FocusFlow:
   ```bash
   cd focusflow
   python -m backend.main
   ```

3. Enter your focus intention when prompted (e.g., `Learn Rust for 50 minutes`).

4. Switch between windows — real-time classifications appear in the terminal.

5. Press `Ctrl+C` to stop.

## API

While running, a local API is available at `http://127.0.0.1:8765`:

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/intent` | Create a new focus session |
| GET | `/status` | Current intent, activity, and classification |
| POST | `/tab_change` | Receive browser tab events (Phase 2) |
| POST | `/nudge_response` | Log user response to a nudge |
