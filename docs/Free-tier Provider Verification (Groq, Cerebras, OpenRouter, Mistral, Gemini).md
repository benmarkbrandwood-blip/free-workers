# Free-tier provider verification for `config/providers.toml`

Checked: 5 December 2026 (AEDT). Sources are official docs or terms pages unless noted otherwise. All accessed 5 Dec 2026.

Scope: Groq, Cerebras, OpenRouter (`:free` models), Mistral (free tier) and Google AI Studio (Gemini API). It's one account per provider, with automation clearly identified as automation, on Linux, through OpenAI-compatible endpoints.

## Summary

| Provider | Current free allowance | Free tier trains on data? | API automation permitted by terms? | Verdict |
|---|---|---|---|---|
| Groq | Free plan: 1K requests/day and 200K tokens/day on `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b` (30 RPM, 8K TPM) | **No** | **Yes, explicitly** | **Verified** |
| Cerebras | **No free tier.** A one-time $5 trial credit, only after adding a payment method, expiring in 30 days | Not checked (dropped) | Not checked (dropped) | **Drop** |
| OpenRouter `:free` | 50 requests/day and 20 RPM (accounts with under 10 credits bought) | **Unclear.** It depends on the provider and is controlled by an account toggle | **Yes** (API access is the service); bans multiple accounts used to get around limits | **Disabled (2026-12-06): free models return null content; re-enable when a working `:free` model is confirmed** |
| Mistral | **No free API usage.** Free mode covers only Vibe and the Studio playground | Not checked (no API) | Not applicable | **Drop** |
| Gemini API | A free tier exists for many models, but per-model daily limits for text models aren't published in the docs, only in AI Studio | **Yes** (and human review; Australia not exempt) | Yes, through the API; no getting around limits; "professional or business purposes, not for consumer use" | **Unverified: check before use**, public content only |

None of the five has terms that ban API automation as such. Cerebras and Mistral are dropped because they no longer have a free tier you can use through the API, not because of automation rules.

## Groq

**Allowance (verified, with one ambiguity).**
- The rate-limits page has tabs, labelled "Free Plan Limits" and "Developer Plan Limits".
- The first table in the page's embedded data gives the free-plan figures:
  - `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`: 30 RPM, 1K RPD, 8K TPM, 200K TPD.
  - `openai/gpt-oss-safeguard-20b`: 3 RPM, 1K RPD, 2K TPM, 200K TPD.
  - Whisper models: 20 RPM, 2K RPD.
- The second table gives the Developer figures, for example 1K RPM and 250K TPM for `gpt-oss-120b` ([Groq Rate Limits](https://console.groq.com/docs/rate-limits), accessed 5 Dec 2026).
- **Ambiguity:** The page's prose says "the limits shown below are the base limits for the Developer plan", which conflicts with the tab labels. It also says the table is a summary and that your account's Limits page is authoritative ([Groq Rate Limits](https://console.groq.com/docs/rate-limits), accessed 5 Dec 2026). Read the real limits from that page, or from the `x-ratelimit-*` response headers, before setting quotas.

**Card.** Groq requires a payment method only "to upgrade from the Free tier to the Developer tier". The page doesn't say in so many words that Free needs no card ([Groq Billing FAQs](https://console.groq.com/docs/billing-faqs), accessed 5 Dec 2026). The billing page lists Free at $0 ([Groq Billing Plans](https://console.groq.com/settings/billing/plans), accessed 5 Dec 2026).

**Training: No.**
- Section 4.2 of the Services Agreement: "Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless explicitly granted permission or instructed by Customer" ([Groq Services Agreement](https://console.groq.com/docs/legal/services-agreement), last modified 22 June 2026, accessed 5 Dec 2026).
- By default Groq doesn't keep inference data.
- Logs for reliability and abuse checks are kept for up to 30 days.
- Zero Data Retention can be switched on in Data Controls ([Groq Your Data](https://console.groq.com/docs/your-data), accessed 5 Dec 2026).

**Automation: explicitly permitted.**
- Section 3.1 grants "the right to use Groq's APIs to integrate the Cloud Services and AI Model Services into your Customer Application" ([Groq Services Agreement](https://console.groq.com/docs/legal/services-agreement), accessed 5 Dec 2026).
- Things to respect:
  - Section 6.3 bars using the services "in a manner intended to avoid incurring Fees", which rules out multiple accounts to stretch limits.
  - The services are "not for consumer use".
- The website Terms of Use ban bots and scripts, but they cover only the websites and send cloud-service use to the Services Agreement ([Groq Terms of Use](https://groq.com/terms-of-use), accessed 5 Dec 2026).

## Cerebras

**Allowance: no free tier (changed).**
- Your earlier "about 1M tokens/day" figure matches the Free Trial cap for `gpt-oss-120b` (5 RPM, 1M TPH, 1M TPD) ([Cerebras Rate Limits](https://inference-docs.cerebras.ai/support/rate-limits), accessed 5 Dec 2026).
- New accounts get $5 in credit only "after adding a verified payment method".
- The credit expires after 30 days.
- Without a payment method, "Playground and API access remain inactive".
- There is "no permanently free tier" ([Cerebras Rate Limits](https://inference-docs.cerebras.ai/support/rate-limits), accessed 5 Dec 2026).
- The pricing page agrees: a one-time $5 credit that needs a valid payment method ([Cerebras Pricing](https://www.cerebras.ai/pricing), accessed 5 Dec 2026).

**Training and automation:** Not checked, because the provider fails the no-card rule.

## OpenRouter (`:free` models)

> **Status (2026-12-06): Disabled.** All current free models return null content (thinking-only response with no usable text). The terms and quota research below remain valid — re-enable when a working `:free` model is confirmed.

**Allowance (verified).**
- Accounts that have bought fewer than 10 credits get 20 RPM and 50 RPD on free models.
- Buying at least 10 credits raises this to 1,000 RPD ([OpenRouter Limits](https://openrouter.ai/docs/api/reference/limits), accessed 5 Dec 2026).
- The FAQ confirms 50 requests per day in total ([OpenRouter FAQ](https://openrouter.ai/docs/faq), accessed 5 Dec 2026).
- A zero-cost setup stays on 50 RPD.
- **Unverified:** Current docs don't say whether failed requests count toward the 50. Assume they do and count every attempt.

**Training: unclear (depends on the provider).**
- "Each provider on OpenRouter has its own data handling policies", with "separate settings for paid and free models".
- If you opt out, "OpenRouter will not route to providers that train" ([OpenRouter Provider Logging](https://openrouter.ai/docs/guides/privacy/provider-logging), accessed 5 Dec 2026).
- The FAQ says providers that log, or whose policy can't be confirmed, "will not be routed to unless the model training toggle is switched on" ([OpenRouter FAQ](https://openrouter.ai/docs/faq), accessed 5 Dec 2026).
- Terms section 6.1: "Some Models may store or train on your Inputs" ([OpenRouter Terms](https://openrouter.ai/terms), last updated 31 Aug 2026, accessed 5 Dec 2026).
- Section 6.2: opting into prompt logging grants OpenRouter a licence that includes selling anonymised content.
- **Action:** Leave the free-model training toggle and prompt logging off. Some `:free` models may then have no allowed provider, so treat that error as "model unavailable", not as a failure to retry.

**Automation: permitted (API access is the product).**
- Section 1 describes using the site "to access third-party application programming interfaces".
- Section 3.2 covers API keys ([OpenRouter Terms](https://openrouter.ai/terms), accessed 5 Dec 2026).
- Things to respect in Section 7:
  - Item 3: no "multiple accounts as a single user, for purposes of bypassing or circumventing use limits".
  - Item 4: no reselling API access.
  - Item 5: no scripts that copy content from the site. This covers the website, not API calls.
- A single-user local tool fits within these terms.

## Mistral (free tier)

**Allowance: no free API usage (changed).**
- The billing docs say: "Free mode includes only the Vibe allowance, so API usage needs pay-as-you-go" ([Mistral Billing and Usage](https://docs.mistral.ai/admin/billing-usage), accessed 5 Dec 2026).
- The tier page: "Free mode includes a monthly allowance for trying Vibe and Studio, but no API usage" ([Mistral Tiers](https://docs.mistral.ai/deployment/ai-studio/tier), accessed 5 Dec 2026).
- API calls on Free mode return 402 code 2314 ("Your plan includes no API usage") or 429 code 1300 (chat models have "a limit of 0") ([Mistral Error Glossary](https://docs.mistral.ai/resources/error-glossary), accessed 5 Dec 2026).
- The "large monthly allowance" you remembered now covers only Vibe and the playground, not the API. The old "Experiment" plan no longer appears in these docs.

**Training and automation:** Not checked further, because there's no free API.

## Google AI Studio (Gemini API)

**Allowance: a free tier exists, but per-model numbers aren't published.**
- The pricing page lists free-tier access for many models, including `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-2.5-flash-lite` and Gemma 4 ([Gemini API Pricing](https://ai.google.dev/gemini-api/docs/pricing), accessed 5 Dec 2026).
- The rate-limits page doesn't give free-tier RPD for those text models. It says limits "can be viewed in Google AI Studio", that they "are not guaranteed", and that RPD "reset at midnight Pacific time" ([Gemini Rate Limits](https://ai.google.dev/gemini-api/docs/rate-limits), accessed 5 Dec 2026).
- To qualify for Free you need an "active project or free trial; some projects need verification" ([Gemini Rate Limits](https://ai.google.dev/gemini-api/docs/rate-limits), accessed 5 Dec 2026).
- **No current published figure found.** Read your project's limits from AI Studio before setting quotas.

**Training: Yes.**
- Free-tier content is used "to provide, improve, and develop Google products and services and machine learning technologies".
- Human reviewers "may read, annotate, and process your API input and output".
- Google says: "Do not submit sensitive, confidential, or personal information to the Unpaid Services."
- The paid-style data terms apply only in the EEA, Switzerland and the UK ([Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms), effective 23 March 2026, accessed 5 Dec 2026). Australia gets no exemption.
- The pricing page marks every free-tier model "Used to improve our products: Yes" ([Gemini API Pricing](https://ai.google.dev/gemini-api/docs/pricing), accessed 5 Dec 2026).
- Australia is an available region ([Gemini Available Regions](https://ai.google.dev/gemini-api/docs/available-regions), accessed 5 Dec 2026).

**Automation: permitted through the API, with conditions.**
- The Google APIs Terms, section 2(d): "You agree to, and will not attempt to circumvent, such limitations documented with each API" ([Google APIs Terms of Service](https://developers.google.com/terms), last modified 9 Nov 2021, accessed 5 Dec 2026).
- The Gemini terms also require:
  - you are 18 or older
  - no developing competing models
  - no bypassing safety features
  - no clinical or medical-advice use ([Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms), accessed 5 Dec 2026).
- **Ambiguity:** The service is "for developers building with Google AI models for professional or business purposes, not for consumer use" ([Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms), accessed 5 Dec 2026). A personal developer tool most likely counts as developer use, but the terms don't say so directly.
- Your medical and biomedical work falls under the clinical restriction, and it is P0 (local only) in any case.

## Recommended `config/providers.toml` changes

```toml
[providers.groq]
status = "verified"            # checked 2026-12-05
billing = "none"
base_url = "https://api.groq.com/openai/v1"
models = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]
rpd = 1000
tpd = 200000
rpm = 30
tpm = 8000
trains_on_data = false         # Services Agreement s4.2
max_privacy = "P1"
note = "Docs prose conflicts with tab labels; confirm on console Limits page and x-ratelimit headers."

[providers.openrouter_free]
status = "verified"            # checked 2026-12-05
enabled = false                # DISABLED: free models return null content; re-enable when a working :free model is confirmed
billing = "none"
base_url = "https://openrouter.ai/api/v1"
model_suffix = ":free"
rpd = 50
rpm = 20
trains_on_data = "unclear"     # per provider; keep free-model training toggle OFF
max_privacy = "P1"             # only with the training toggle off
count_failed_requests = true   # unverified; assume they count

[providers.gemini_free]
status = "unverified"          # check before use: per-model RPD only shown in AI Studio
billing = "none"
base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
rpd = 0                        # set from AI Studio before enabling; 0 = disabled
quota_reset = "00:00 America/Los_Angeles"
trains_on_data = true          # plus human review; no AU exemption
max_privacy = "P2"             # public content only
note = "Terms say 'professional or business purposes, not for consumer use'; no medical use."

# Dropped 2026-12-05
# cerebras: no free tier; $5 trial requires a payment method (violates no-card rule)
# mistral:  Free mode has no API usage (402/2314, 429/1300)
```

The Gemini `base_url` is Google's OpenAI-compatible endpoint. I didn't re-check that endpoint in this pass, so test it with a single manual call.

## What changed since your last check

- **Groq:** About 1,000 requests a day still holds, and it's also capped at 200K tokens a day.
- **Cerebras:** The 1M tokens a day was a trial limit. There's no free tier now, and the trial needs a card.
- **OpenRouter:** Still 50 requests a day.
- **Mistral:** The free allowance no longer covers the API.
- **Gemini:** The free tier still exists, but limits are now shown per project in AI Studio, not as published numbers.
