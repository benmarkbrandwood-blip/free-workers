# HTTP Retry Client — Design Notes

**Project:** pyretry  
**Author:** B. Brandwood  
**Date:** 2026-11-15  
**Status:** Draft — under internal review

---

## 1. Overview

This document records design decisions, constraints, and open issues for
pyretry, a Python HTTP retry library built on top of httpx. The goal is a
single-file client that handles transient failures transparently for callers,
without requiring them to implement retry logic themselves.

The library targets internal service-to-service calls where the network is
mostly reliable but occasional transient failures (429, 503, brief DNS hiccups)
need to be absorbed automatically. It is not intended for high-volume
scraping or adversarial networks.

---

## 2. Retry strategy

After evaluating several approaches — fixed delay, linear backoff, exponential
backoff — the team settled on randomised exponential backoff. The formula is:

    delay = base * 2**attempt + random(0, 1)

Which in context means: exponential backoff with jitter (delay = base * 2**attempt + random(0, 1))
is applied before each retry attempt. The base delay is 0.5 seconds. Jitter is
drawn uniformly from [0, 1) on every attempt, which prevents retry storms when
many clients fail simultaneously (the "thundering herd" problem).

Retries are attempted for status codes 429, 500, 502, 503, 504, and for
connection-level errors (ConnectTimeout, ReadTimeout, ConnectionError).
Client errors other than 429 are not retried — a 400 or 404 is not transient.

**Decision recorded:** use exponential backoff with jitter.

Maximum retry attempts: 3 (not configurable at request level)

This was chosen after profiling showed that 97% of transient failures recover
within the first two retries. Allowing more than three creates unacceptable
tail latency for callers. The limit is set at module level and cannot be
overridden per-request; the rationale is that callers who need different
behaviour should use httpx directly.

---

## 3. Circuit breaker

To protect downstream services from cascading failures, a per-host circuit
breaker is embedded in the client. It operates in three states: CLOSED
(normal operation), OPEN (all requests rejected immediately), and HALF-OPEN
(one probe request allowed to test recovery).

The circuit breaker trips after 5 consecutive failures on a given host. That
is: circuit breaker trips after 5 consecutive failures, at which point all
further requests to that host are rejected with CircuitOpenError for a
configurable cooldown period (default: 60 seconds). After the cooldown, the
breaker enters HALF-OPEN and allows one probe request. A successful probe
resets the breaker to CLOSED; a failed probe restarts the cooldown.

---

## 4. Timeout configuration

Timeouts are set at two levels: connect timeout and read timeout. Both are
configurable at client construction but not at request level.

Default connect timeout: 5s, read timeout: 30s

This asymmetry reflects the difference between TCP handshake latency (should
complete in under 1 second on a healthy LAN; 5 seconds gives generous margin)
and read latency (some internal services run slow batch jobs that can hold a
connection for 10–20 seconds before returning).

Callers who need longer read timeouts should construct a separate client
instance. We explicitly chose not to allow per-request timeout overrides
because it complicates the retry accounting: if a caller sets a 2-second read
timeout and the library also has retry logic, the interaction is confusing.

---

## 5. Open issues

Several design questions remain unresolved as of this draft.

**Issue 1 — Circuit breaker thread safety:**  
Thread safety of CircuitBreaker not yet verified — needs lock around state transitions.
The current implementation uses plain attribute assignment with no locking.
Under the GIL this may work for CPython, but it is not safe for threaded use
in general or for PyPy. The fix is a threading.Lock on state transitions, but
this needs profiling to confirm the overhead is acceptable.

**Issue 2 — Header injection for tracing:**  
No decision has been made on whether the client should inject trace headers
(X-Request-ID, traceparent) automatically. The alternative is leaving this to
the caller. Verdict pending discussion with the observability team.

**Issue 3 — Response body streaming:**  
The library currently buffers the full response body before returning it to
the caller. This is fine for small payloads (service-to-service JSON responses)
but breaks for large file downloads. A streaming mode is not yet implemented.

---

## 6. Concurrency and retry budgets

In async contexts (the primary use case — the library wraps httpx's AsyncClient)
multiple coroutines may issue requests to the same host simultaneously.
Retry budget is shared: concurrent requests draw from the same per-host counter.
This means that if 10 coroutines all hit a 503 simultaneously, the shared retry
counter fills up after 10 × 3 = 30 retry attempts across the group, not per
individual request. This is intentional — it limits total retry traffic and
prevents one burst from triggering disproportionate retry load.

The budget resets after a full circuit-breaker cooldown cycle completes
successfully, not on a fixed time window. This was a deliberate choice over
a sliding window approach, which added complexity without clear benefit given
the use case.

---

## 7. Request body limits

To prevent accidental large uploads from occupying connections for extended
periods (which would delay retries and affect other callers on the shared
client), a hard body-size limit is enforced before any network activity:

Hard limit: request body > 10 MB is rejected before sending

This limit is not configurable. Callers with legitimate large-body needs
should use httpx directly with chunked transfer encoding. The 10 MB figure
was chosen as the highest single-JSON-payload size observed across all
internal services; payloads above this are almost certainly a programming error
(e.g. accidentally serialising a large in-memory dataset into a request body).

---

## 8. Underlying transport

After evaluating requests (synchronous only, no async support), aiohttp
(complex API surface, inconsistent error taxonomy), and httpx, the team
selected httpx for the following reasons:

- Async-first with sync compatibility in the same library
- HTTP/2 support out of the box
- Consistent error types (ConnectTimeout, ReadTimeout, etc.)
- Active maintenance with stable API since 0.20

Underlying client: httpx>=0.27 (async-first, HTTP/2 capable)

The minimum version is pinned at 0.27 because the response streaming API
stabilised in that release. Earlier versions have incompatible response
handling that would require adapter code.

The dependency is listed as a minimum version bound rather than an exact pin
to allow callers who already have httpx in their environment to avoid
installing a second copy. The library is tested against 0.27 and 0.28.

---

## 9. Future work

The following items are out of scope for the initial release but recorded here
for reference:

- Streaming response support (see Issue 3 above)
- Per-host retry policy overrides (some internal services warrant more attempts)
- Metrics emission (Prometheus counters for retry events, circuit state changes)
- Synchronous wrapper as an optional extra (some legacy callers cannot use async)
- Priority queue for retry scheduling (avoid high-priority requests being
  queued behind a burst of low-priority retries on the same host)

No commitments have been made on any of these items. They will be triaged
against demand once the library is in production use.

---

*End of design notes — v0.3 draft*
