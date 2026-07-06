# News Podcast AI 🎙️

Automated AI pipeline that ingests news from configured sources, summarizes them into a podcast script, and generates an MP3 audio file using text-to-speech.

Built with **PydanticAI** + **OpenRouter**, real web search via **Serper**, the built-in PydanticAI **`web_fetch`** tool for content retrieval, per-run **token/cost tracking**, and **Pydantic Logfire** instrumentation.

## Architecture

```
┌──────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐
│  SEARCH  │────▶│  FETCH   │────▶│SUMMARIZE │────▶│   TTS    │
│ rss/     │     │web_fetch │     │  Agent   │     │  Client  │
│ scrape/  │     └──────────┘     └──────────┘     └──────────┘
│ serper   │           │                 │                 │
└──────────┘           ▼                 ▼                 ▼
     │           FetchedArticles   PodcastScript      MP3 File
     ▼                                                 (output/)
 SearchResults

- SEARCH    → per source: RSS feed → page scrape → Serper Google News
              (deterministic, real URLs, no hallucination)
- FETCH     → PydanticAI built-in `web_fetch` tool (client-side fetch → markdown)
- SUMMARIZE → PydanticAI Agent (script writing)
- TTS       → OpenRouter audio/speech REST client (or Replicate)

Every input/output that crosses a step boundary is validated by the Pydantic
schemas in `schema.py`. Conditional routing: if any step finds nothing,
downstream steps are skipped. Every LLM/TTS call is metered for tokens +
estimated cost and traced with Logfire.
```

## Quick Start

### 1. Install

Requires [uv](https://docs.astral.sh/uv/) (the fast Python package manager).

```bash
cd news_podcast
uv sync
```

### 2. Configure API Keys

Add your keys to `.env`:

```bash
OPENROUTER_API_KEY=sk-or-v1-your-key-here   # https://openrouter.ai/keys
SERPER_API_KEY=your-serper-key              # https://serper.dev
# LOGFIRE_TOKEN=your-logfire-token          # optional, https://logfire.pydantic.dev
```

`.env` is loaded automatically on startup.

### 3. Model IDs

Models are configured in `config.yaml` (or overridden via env vars). Web search no longer uses an LLM — it goes through Serper — so only `fetch`, `summarize`, and `tts` matter:

```bash
# .env — optional overrides:
NEWS_PODCAST_MODEL_FETCH=google/gemini-2.5-flash
NEWS_PODCAST_MODEL_SUMMARIZE=anthropic/claude-sonnet-4.6
NEWS_PODCAST_MODEL_TTS=microsoft/mai-voice-2
NEWS_PODCAST_MODEL_TTS_VOICE=en-US-Harper:MAI-Voice-2
```

**Recommended models:**
| Step | Model | Why |
|------|-------|-----|
| `fetch` | `google/gemini-2.5-flash` | Fast, cheap; drives the `web_fetch` tool |
| `summarize` | `anthropic/claude-sonnet-4.6` | Strong writing quality for podcast scripts |
| `tts` | `microsoft/mai-voice-2` | TTS via OpenRouter's `/audio/speech` endpoint |

> TTS model IDs and voices must match OpenRouter's speech catalog. List them with:
> `curl -H "Authorization: Bearer $OPENROUTER_API_KEY" "https://openrouter.ai/api/v1/models?output_modalities=speech"`

### 4. Run

```bash
# One-off run
uv run news-podcast run

# Filter to specific sources
uv run news-podcast run --sources "The Rundown AI" --sources "Hacker News"

# Start the scheduler (runs on cron schedule)
uv run news-podcast schedule
```

## Project Structure

```
src/news_podcast/
├── main.py              # CLI (typer): run + schedule commands; loads .env
├── config.py            # YAML config loading + env var overrides
├── schema.py            # Pydantic v2 schemas — data validation for every step
├── state.py             # PipelineState — immutable state dataclass + usage
├── pipeline.py          # Orchestrator with conditional routing + retries
├── scheduler.py         # Cron-based scheduler loop
├── cost.py              # Pricing table + token/cost estimation
├── history.py           # Cross-run dedupe store (JSONL)
├── observability.py     # Pydantic Logfire instrumentation
├── logging_config.py    # Structured JSON/console logging
├── report.py            # Self-contained HTML report (steps, cost, traces)
├── agents/
│   ├── __init__.py      # PipelineDeps + agent exports
│   ├── search_agent.py  # Step 1: discover articles (rss/scrape/serper, no LLM)
│   ├── fetch_agent.py   # Step 2: built-in web_fetch tool
│   ├── summarize_agent.py # Step 3: summarize + script (PydanticAI Agent)
│   └── tts_agent.py     # Step 4: TTS wrapper (direct REST call)
├── tools/
│   ├── rss.py           # RSS/Atom feed parser
│   ├── scrape.py        # HTML link scraper (newsletters without a feed)
│   └── serper.py        # Serper.dev Google Search client
└── audio/
    ├── tts_client.py            # OpenRouter TTS REST client
    └── replicate_tts_client.py  # Replicate TTS REST client
```

## Configuration Reference

### `config.yaml`

| Section | Key | Description |
|---------|-----|-------------|
| `news_sources` | `name` | Human-readable source name |
| | `url` | News page URL |
| | `rss_url` | Optional RSS/Atom feed (preferred discovery method) |
| | `scrape_url` | Optional page to scrape for links (newsletters w/o a feed) |
| | `search_query` | Serper search query (fallback when no rss/scrape URL) |
| `model_ids` | `fetch` | Model that drives the `web_fetch` tool |
| | `summarize` | Model for Step 3 (script writing) |
| | `tts` | Model for Step 4 (speech generation) |
| | `tts_voice` | TTS voice name |
| `search` | `max_results_per_source` | Serper results per source |
| `fetch` | `max_content_length` | Max chars of page content sent to the model |
| `pricing` | `models` / `default` | Per-1M-token USD prices for cost estimation |
| | `tts_per_million_chars` | Per-1M-character USD TTS prices |
| `observability` | `logfire_enabled` | Enable Logfire instrumentation |
| | `send_to_logfire` | `if-token-present`, `true`, or `false` |
| `retry` | `max_retries` | Max retry attempts per step |
| | `backoff_base_seconds` | Exponential backoff base |
| `schedule` | `cron_expression` | When to run (cron syntax) |
| | `enabled` | Enable/disable scheduler |
| `output` | `directory` | Where MP3 files are saved |
| | `filename_pattern` | Naming pattern (`{date}` = YYYY-MM-DD) |
| `logging` | `level` | DEBUG, INFO, WARNING, ERROR |
| | `format` | "json" or "console" |
| | `file` | Optional log file path |

## Cost Tracking & Observability

Every run records token usage (and TTS characters) per step and estimates the
USD cost using the `pricing` table in `config.yaml`. The totals are:

- printed to the console after a run (`💰 Est. cost: $...`),
- logged (`Run cost summary`),
- and rendered in the HTML report's **Cost & Usage** table (`output/report_{date}.html`).

To get real-time traces of every model call, tool call, and HTTP request, set
`LOGFIRE_TOKEN` in `.env`. With no token, instrumentation stays local and sends
nothing (`send_to_logfire: if-token-present`).

## Adding More News Sources

Edit `config.yaml` and add entries under `news_sources`. Each source needs at
least one discovery method; they are tried in priority order (`rss_url` →
`scrape_url` → `search_query`):

```yaml
news_sources:
  # Preferred: a real RSS/Atom feed
  - name: "My Feed Source"
    url: "https://example.com/"
    rss_url: "https://example.com/feed/"

  # Newsletter without a feed: scrape the page for article links
  - name: "My Newsletter"
    url: "https://newsletter.example.com/"
    scrape_url: "https://newsletter.example.com/"

  # Fallback: Serper Google Search
  - name: "My Search Source"
    url: "https://example.com/news"
    search_query: "site:example.com/news recent updates"
```

## Development

```bash
# Lint (ruff)
uv run ruff check .

# Run tests
uv run pytest tests/ -v
```

## License

MIT
