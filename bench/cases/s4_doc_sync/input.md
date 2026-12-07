# Free Workers — Provider Status

## Overview

Free Workers routes tasks to free-tier AI providers based on privacy level,
quota availability, and provider health.

## Supported Providers

The following providers are currently enabled:

- **Groq** — API provider, llama3-8b-8192, 1000 req/day, 30 req/min
- **Copilot** — CLI provider, scarce (5 req/day), P2 only
- **Kiro** — CLI provider, scarce (5 req/day), P2 only

## Disabled Providers

- SambaNova — returned HTTP 402; not a free tier
- OpenRouter — all :free models return null content
- Codex — requires paid OPENAI_API_KEY
- Gemini — not yet verified; needs account ID
- Cloudflare — needs CLOUDFLARE_ACCOUNT_ID from dashboard

## Configuration

Provider settings are in config/providers.toml. Keys are stored in .env.
Never commit .env to the repository.
