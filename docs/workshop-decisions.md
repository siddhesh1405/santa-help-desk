# Workshop delivery decisions and verification

Target: Friday 4 December 2026, approximately 75 minutes, 70+ attendees.

## Agreed implementation

- Keep `Santa Line` as the existing repo name until event naming is decided.
- `santa_line/` is the reference; `build/santa_line/` contains the exercises.
- Memory is opt-in (`ENABLE_MEMORY=false` by default). With permission, tools save
  facts during calls. There is no post-call or background LLM extraction job.
- `WORKSHOP_DEMO=true` guides attendees through inventing two past gifts/years and
  old/current interests. Unknown years stay unknown; records are marked fictional.
- Section 5.4 attendees implement the MongoDB fact upsert and vector recall.
  Tools, gift-history operations, permission handling, prompt additions and UI are pre-built.
- Ephemeral provisioning requires no MongoDB signup or URI entry. Startup creates a
  cluster if needed and reuses its private saved credentials. `make provision-cluster`
  is an optional warm-up; `make test-atlas` uses the same automatic setup.
- The Memory Explorer is per app instance, with organizer access. It also works on a
  presenter screen; it is not a multi-attendee authentication platform.
- Its optional generation button invents three past conversations, displays chat bubbles
  on the right, and uses a second LLM call to extract source-linked facts/gifts. This is
  pre-built and workshop-only; ordinary calls still save facts through tools. Generated
  batches have separate identities and selective reset. The default app runs one worker,
  with one generation/reset at a time per caller and durable retry checkpoints.

## Still requires organizer decisions

| Decision | Why it matters |
|---|---|
| LLM provider, model and per-attendee keys | MUG Dublin cannot obtain an OpenAI key; a different endpoint must pass `make check-llm` (Responses, streaming and tools) |
| Voyage token billing/entitlement on ephemeral clusters | Do not assume account-free cluster creation means unlimited free inference; confirm entitlement and payer |
| Instruqt, Codespaces or laptops | Determines credentials, tunnels and support; a devcontainer has not been added pending this decision |
| Twilio number/account distribution | Attendees need a voice-enabled number and ConversationRelay access |
| Santa Line vs Santa Help Desk event branding | Existing code/docs keep the repository name |
| Final 75-minute agenda | Section 5.4 needs 10–15 minutes; reallocate time or approve a longer session |
| Provisioning logistics | Stagger requests; prepare reserve clusters inside the 2-day active window or claim them; no shared writable credentials |

Codespaces secrets are readable by the attendee: use per-attendee keys, not an organizer
master key. A shared read-only dataset can demonstrate retrieval but cannot support
normal write exercises or startup index creation. Prepare a presenter-only instance for
that contingency. Global/shared ephemeral creation 429 limits cannot be solved by adding
more parallel requests.

## Live verification before the event

Local verification completed during implementation:

- Finished app: **136 passed, 1 skipped** against an isolated MongoDB 7.0 container;
  the skipped test is the explicitly opt-in Atlas auto-embedding check.
- Python 3.11: **122 passed, 15 skipped** without a database test URI.
- Scaffold with section-5 answers applied only in the test process:
  **44 passed, 1 skipped** against MongoDB (`make check-storage-solutions`).
- Untouched scaffold section 5: the two new `TODO(5.4)` checkpoints fail as expected.
  The full untouched scaffold also fails its existing earlier-section exercises.
- Chromium smoke tests passed for the reference and scaffold dashboards: authentication,
  records, search, fallback state, mobile width and logout. Vector decoding, PCA geometry
  and source-scoped generated-embedding reads are covered by deterministic tests.
- Provisioning and custom-provider streaming/tool replay have mocked HTTP coverage.

**Live follow-up verified:** account-free provisioning, ready-credential reuse, Atlas
autoEmbed index creation with `voyage-4`, `$vectorSearch` with text queries, caller isolation,
and deletion all passed on the automatically provisioned ephemeral cluster. The strict
live check passed without an environment URI. A few synthetic facts were embedded.
Ephemeral credentials could not drop a database, so cleanup falls back to dropping only
the known collections in the generated test database, including their search indexes.

After the automatic-startup changes, `make test` passed **142 tests, 1 skipped** using
the saved ephemeral cluster. `make check-storage-solutions` passed **50 tests, 1 skipped**,
and the scaffold's 10 provisioning/startup tests passed. A real application startup and
`/health` request also passed using saved credentials, with no URI supplied. Documentation
sync and diff-whitespace checks passed. The only skipped test in those suites is the
separately executed live Atlas check, which passed independently.

One initial diagnostic retry created an additional temporary cluster without retaining
its credentials. It cannot be reused and will expire automatically. The successful normal
provisioning path retained its credentials privately and subsequent invocations reused it.

**Still not live-verified:** generated-embedding read permissions for the UI map and the
selected provider/Twilio phone flow. `make check-llm` still needs the provider key/model.

The fictional-conversation UI extension passed **154 tests, 1 skipped** in the finished
app, and **62 section-5 tests, 1 skipped** with the scaffold's reference answers. Browser
smoke tests passed in both versions for chat rendering, extraction failure/retry, source
links, selective reset and mobile layout. The two generation/extraction Responses requests
are tested through the real SDK with a mocked HTTP transport. Live LLM generation is still
unverified because no provider key is configured locally.

1. Run `make test-atlas`; no database configuration is required.
   It creates/reuses an ephemeral cluster and removes its unique synthetic test collections.
2. Run the finished app with memory enabled and inspect `/memories`. Confirm readable
   generated embeddings, the actual PCA map, caller filtering and deletion. This capability
   is separately permission-dependent; a passing vector query alone does not prove map access.
3. Supply the selected provider endpoint/key/model and run `make check-llm`.
   Then place two real calls to check spoken onboarding, latency, tool behavior and barge-in.
4. Dry-run the completed section 5 scaffold. Untouched TODOs should fail checkpoints;
   do not mask them with blanket skips or expected-failure markers.

The instructor-only `make check-storage-solutions` overlays the reference methods in
memory for a single test process. It does not complete or alter attendee source files.

Do not paste URIs, cluster IDs, claim URLs or keys into PRs, CI output or workshop slides.
The current fork already tracks a `.env` file: ignore rules do not untrack existing files.
Provisioning deliberately writes to `.secrets/`, not that tracked file. Review tracked
credentials before publishing any PR; this change does not rewrite Git history.

## Reference behavior

Validated against current published MongoDB syntax:

- [Ephemeral API](https://www.mongodb.com/docs/atlas/tutorial/create-ephemeral-cluster/):
  preview Accept header, POST `ephemeralClusters:create`, GET status; create response is
  the only unredacted credential response. Pause after two days; delete after seven unless claimed.
- [AutoEmbed index](https://www.mongodb.com/docs/vector-search/indexes/vector-search-type/):
  `type: autoEmbed`, `path: text`, `modality: text`, `model: voyage-4`, caller/name filters.
- [Vector text query](https://www.mongodb.com/docs/atlas/atlas-vector-search/vector-search-stage/):
  first stage `$vectorSearch`, `query: {text: ...}`, `numCandidates`, `limit`, scope filters.
- [Generated embeddings](https://www.mongodb.com/docs/vector-search/crud-embeddings/automated-embedding/overview/):
  discover via index ID and read from `__mdb_internal_search`. Never modify that namespace.

The minimal index leaves dimension and quantization defaults to Atlas. Changing model,
fields, dimensions or quantization rebuilds/re-embeds and may incur per-token costs;
never automatically drop/recreate an attendee's index to try settings. Mismatched models
disable semantic recall with an explicit warning. Query and indexing tokens share the
organization's free pool; per-cluster/model query RPM/TPM limits are separate. Confirm
current quotas and billing in Atlas, monitor the auto-embedding dashboard and request
increases through support before the event.
