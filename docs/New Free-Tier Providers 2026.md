# New free-tier providers not in the current list (checked 5 Dec 2026)

Scope: OpenAI-compatible chat endpoint, an ongoing free tier that needs no card, and terms that do not forbid API use. Already in your list and excluded here: Groq, Cerebras, OpenRouter, Mistral, Google AI Studio, Perplexity. Only official pages were used for the verdicts below. Third-party catalogs were used only to find names.

Main finding: I found no large provider that launched a new free tier in 2026 and passes all your filters. The usable additions are established providers that you had not listed. The genuinely new ones (launched or listed after October 2026) are small and have thin terms, so they are flagged "new, verify stability".

## Recommended additions

**Cloudflare Workers AI.** Base URL `https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/v1`, with model names such as `@cf/openai/gpt-oss-120b` ([Cloudflare OpenAI-compatibility docs](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/), accessed 5 Dec 2026). The free allowance is 10,000 Neurons per day on the Workers Free plan, resetting at 00:00 UTC, and requests fail once it is exceeded ([pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/), accessed 5 Dec 2026). Text generation is capped at 300 requests per minute, except for models that require the Paid plan ([limits](https://developers.cloudflare.com/workers-ai/platform/limits/), accessed 5 Dec 2026). Training: no, as "Cloudflare does not use Customer Content processed by Workers AI to train AI models" ([data usage](https://developers.cloudflare.com/workers-ai/platform/data-usage/), accessed 5 Dec 2026). Automation: it is an API product, but I could not find an explicit automation clause. The service-specific terms page returned nothing on Workers AI, so this is implied, not stated. Caveats: some models require a paid billing method ([changelog, 28 Jul 2026](https://developers.cloudflare.com/changelog/post/2026-07-28-models-require-workers-paid/index.md)), and I did not confirm that signup is card-free beyond the plan name. This is not a 2026 launch. It is the strongest addition.

**Z.AI (Zhipu, global).** Base URL `https://api.z.ai/api/paas/v4/` ([Z.AI docs](https://docs.z.ai/guides/develop/openai/python), accessed 5 Dec 2026). The pricing table lists GLM-4.7-Flash, GLM-4.5-Flash and GLM-4.6V-Flash as Free in every column ([Z.AI pricing](https://docs.z.ai/guides/overview/pricing), accessed 5 Dec 2026, undated). The pricing page states no rate or concurrency limit, and the concurrency page failed to load, so the limit is unknown. Training: not stated for API content. The privacy policy (last updated 29 Sep 2025) says API content is "not saved on our servers" and sends developers to the DPA ([Z.AI privacy policy](https://docs.z.ai/legal-agreement/privacy-policy), accessed 5 Dec 2026). It does say public web data is used for training. Automation: unverified, because the user agreement failed to load. The HTTP docs do not call the API "OpenAI-compatible" in so many words, though the OpenAI SDK page uses the same base URL. Check the limits in the console before adding it.

**SambaNova Cloud.** Free tier applies "when there is no payment method linked with your account": gpt-oss-120b and gemma-4-31B-it at 20 RPM, 20 requests per day and 200,000 tokens per day ([SambaNova rate limits](https://docs.sambanova.ai/docs/en/models/rate-limits), page modified 25 Nov 2026, accessed 5 Dec 2026). The docs say to use the OpenAI client but show only a placeholder base URL. The commonly cited `https://api.sambanova.ai/v1` is not confirmed on the pages I fetched, so confirm it from your API keys page ([SambaNova OpenAI compatibility](https://docs.sambanova.ai/docs/en/features/openai-compatibility), accessed 5 Dec 2026). Training: not stated anywhere I could load. The privacy policy covers the website, and the data-privacy docs page failed to load. Automation: the website terms (last revised 13 Aug 2020) ban bots on the Site and do not mention the API ([SambaNova terms](https://sambanova.ai/terms-and-conditions), accessed 5 Dec 2026), so API automation is neither allowed nor forbidden in writing. Twenty requests per day is small. Treat it as a fallback at privacy level P1 or higher only.

**NVIDIA NIM (build.nvidia.com).** Free to prototype at up to 40 RPM for most models, with no per-token billing, and no published end date ([NVIDIA rate limits](https://build.nvidia.com/rate-limits) and [FAQ](https://build.nvidia.com/faq), accessed 5 Dec 2026). The base URL `https://integrate.api.nvidia.com/v1` is not stated on those pages, so confirm it in the catalog. The Trial Terms limit use to "internal testing and evaluation purposes, not in production" (§1.2, §1.4) and say content is not stored after the session except where disclosed (§2.3) ([NVIDIA API Trial Terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf), accessed 5 Dec 2026). Kilo's page says NVIDIA's free endpoints log use "to improve NVIDIA products and services" ([Kilo docs](https://kilo.ai/docs/getting-started/using-kilo-for-free), accessed 5 Dec 2026), which conflicts with §2.3. Neither is dated, so I cannot say which is newer. Treat training as unclear and automation as not explicitly allowed. Public content only.

## New, verify stability

**FreeInference (Harvard MadSys Lab).** New, verify stability. OpenAI-style endpoint `https://freeinference.org/v1/chat/completions`, email signup, "no credit card needed", and a "generous quota" with no numbers ([FreeInference](https://freeinference.org/), accessed 5 Dec 2026). The site says "All prompts and responses are logged for research purposes" and anonymised data "may be open-sourced". Training and publication of your data is therefore yes. The service is framed as free for research and education and "provided without guarantee", and the Terms of Service were not readable. Automation is not stated. Use only for public, throwaway prompts, if at all.

**Kilo Gateway free models and OpenCode Zen free models.** These are time-limited promotional models, and Kilo warns that Auto Free "may route your requests to providers that log prompts and outputs and use them to improve their services" ([Kilo docs](https://kilo.ai/docs/getting-started/using-kilo-for-free), accessed 5 Dec 2026). The base URL is not stated on that page. The OpenCode Zen terms were last read in an earlier turn ([OpenCode Zen docs](https://www.open-code.ai/en/docs/zen)) and not re-fetched today. Training is yes or possible, and automation is not stated. They are not suitable as stable rows because the free models rotate.

**Small catalog entries (Merkium, Hanzo AI, OrcaRouter, MegaNova, DGrid, Agnes AI, Synap, APIsFreeLLM, Ant Ling, Moark).** New, verify stability. They appear only in a third-party catalog ([freellmapi.link](https://freellmapi.link/data.json), accessed 4 Dec 2026), and I did not verify any of them against official terms. Several offer 50 to 100 requests per day, and some may be relays that resell other providers' keys. I recommend not adding any of them.

## Checked and excluded

- Ollama Cloud: the official page lists only a $0 "Pay as you go" plan that charges per token for cloud models ([Ollama pricing](https://ollama.com/pricing), accessed 5 Dec 2026). I found no free cloud allowance, which matches the third-party report of a change in August 2026. The page is ambiguous, so confirm in the account dashboard.
- Vercel AI Gateway: its $5 monthly credit requires a payment method ([Vercel pricing](https://vercel.com/docs/ai-gateway/pricing)).
- Cohere: trial keys (20 RPM, 1,000 calls per month) are barred from production or commercial use ([Cohere limits](https://docs.cohere.com/docs/rate-limits)).
- SiliconFlow, Zhipu BigModel (.cn), iFlytek Spark and ModelScope: they need Chinese phone or real-name verification for free access.
- PLaMo: Japan residents only. Bytez, Braintrust and Aiven: credits, not a permanent tier.
- GitHub Models (retired 30 Jul 2026) and Qwen OAuth (ended 15 Apr 2026): gone.

## Suggested config/providers.toml rows

Field names are indicative. Match them to your existing schema. Privacy levels follow your P0/P1/P2 scheme, where P2 means public content only.

```toml
[providers.cloudflare]
base_url = "https://api.cloudflare.com/client/v4/accounts/${CLOUDFLARE_ACCOUNT_ID}/ai/v1"
key_env = "CLOUDFLARE_API_KEY"
billing = "none"
privacy = "P1"            # no training stated
limit = "10000 neurons/day"
verify_before_enable = ["card-free signup", "per-model free status"]

[providers.zai]
base_url = "https://api.z.ai/api/paas/v4/"
key_env = "ZAI_API_KEY"
billing = "none"
privacy = "P2"            # training and automation terms unverified
models = ["glm-4.7-flash", "glm-4.5-flash"]
verify_before_enable = ["rate limit", "user agreement automation clause"]

[providers.sambanova]
base_url = "https://api.sambanova.ai/v1"   # confirm in console
key_env = "SAMBANOVA_API_KEY"
billing = "none"          # never link a payment method
privacy = "P2"
limit = "20 req/day, 200k tokens/day"
enabled = false

[providers.nvidia_nim]
base_url = "https://integrate.api.nvidia.com/v1"   # confirm
key_env = "NVIDIA_API_KEY"
billing = "none"
privacy = "P2"            # evaluation only, inputs may be logged
limit = "40 rpm"
enabled = false

[providers.freeinference]
base_url = "https://freeinference.org/v1"
key_env = "FREEINFERENCE_API_KEY"
billing = "none"
privacy = "P2"            # logged and may be open-sourced
flag = "new, verify stability"
enabled = false
```
