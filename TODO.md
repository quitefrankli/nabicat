# TODO

## Tubio streaming support

- [ ] Add immediate playback for uncached YouTube tracks using their native browser-compatible audio stream.
  - Reserve the audio metadata and add the track to the user's playlist before the full media download completes, reusing the collision-safe reservation approach used by Surprise playlists.
  - Continue serving cached tracks through the existing local M4A byte-range response.
  - For uncached tracks, use yt-dlp to resolve a native M4A/AAC source without downloading it and prototype a direct redirect behind a `ConfigManager.tubio` feature flag.
  - Keep resolved signed media URLs short-lived in Redis; never persist or log them.
  - Re-resolve expired or rejected upstream URLs without interrupting cached playback.

- [ ] Validate the direct-streaming prototype across supported playback scenarios.
  - Test Chrome, Safari, and iOS Safari, including seeking, playback trims, playlist handoff, background playback, screen lock, expired URLs, upstream 403 responses, and tracks without a compatible native M4A source.
  - Measure time to first audio and server resource use against the current download-then-convert flow.
  - Confirm that authentication and authorization are enforced before exposing a temporary stream location.

- [ ] Decouple background caching and conversion from playback.
  - Keep `is_cached` as durable metadata and store transient resolving, caching, and failure state in Redis.
  - Use an idempotent Redis-backed job claim so concurrent requests do not download or convert the same track repeatedly.
  - Run materialization outside synchronous Gunicorn request workers, then atomically publish the completed local file and update metadata through `DataInterface.edit_metadata`.
  - Preserve explicit file downloads and future playback from the local cache even when first playback used the remote stream.

- [ ] Adapt the Tubio player and prefetch behavior for streaming.
  - Allow regular and Surprise tracks to begin playback without waiting for `convertTrackForPlayback`.
  - Replace full-response blob prefetching with source resolution or a small initial range so the browser and server do not download the same track twice.
  - Show unobtrusive streaming/caching state without blocking playback or replacing the persistent audio element.

- [ ] If direct redirects are unreliable, move remote byte proxying to Nginx or a dedicated streaming service.
  - Do not hold one of the four synchronous Gunicorn workers for the duration of playback.
  - Forward and validate byte ranges, content length, content type, and upstream failures while keeping signed upstream URLs behind opaque short-lived identifiers.

- [ ] Treat live FFmpeg-to-fragmented-MP4 streaming as a later fallback, not the initial implementation.
  - Evaluate browser compatibility, seeking and trim behavior, disconnect cleanup, cache finalization, and fragmented MP4 recovery before adopting it.
  - Review YouTube's terms and applicable content rights for the intended deployment before enabling streaming.
## Rebuild Sentinel and JHunt as isolated external apps

Rebuild both from scratch: same premise, a simpler design and a new UI/UX. Use the
INfer approach (`~/projects/INfer`, mounted at `/infer`). Each app lives in its own
repository and exports a Flask `Blueprint` with no `url_prefix`. NabiCat installs it
as a locked git dependency and mounts it under a prefix set in `ConfigManager`. The
app owns its UI, never imports `web_app`, and builds URLs with `url_for`. The old
implementations are removed before the rebuild starts.

Reference for the old versions: NabiCat commit `fc321db` still contains
`web_app/sentinel/` (no spec; behaviour lives in `runner.py`, `target_policy.py`,
`secrets.py`, `reporting.py` and `SentinelConfig` in `web_app/config.py`),
`web_app/jhunt_ui/` and `openspec/specs/jhunt-search/spec.md`. The JHunt backend,
its specs (`openspec/specs/`), docs (`docs/`) and evidence bank are in the GitHub repo
`quitefrankli/jhunt` at commit `845f8f2`. Read them for ideas and edge cases, not for
design.

- [ ] Before starting, decide how external apps can have admin-only access and
  state-changing routes. The current external-app contract makes them public and
  read-only (`openspec/specs/external-apps/spec.md`), and both apps break that.

- [ ] **Sentinel**: an AI QA tester for websites.
  - The user gives a public URL and a plain-language goal (for example "sign up and
    check out the cheapest item"). An LLM agent drives a real Chromium browser through
    the site step by step (click, fill, select, scroll, navigate, wait), under a time
    limit and a step limit.
  - A run can choose a device profile (desktop, tablet, phone) and a user persona
    (child, typical adult, senior, power user), so the agent behaves like that user.
  - Safety comes first. Only public targets are allowed (no private or loopback
    addresses), and navigation stays on the target domain plus any extra domains the
    user allows. Account creation, external sites and payments are off unless
    enabled. Test credentials and card details are never stored, logged or shown to
    the model.
  - Each run records its steps and screenshots, along with findings such as console
    errors, failed requests and UX problems. It ends with a pass, fail or
    inconclusive verdict, a reason, and a written summary that includes the key
    screenshots. The report can be exported as a PDF.
  - The user can follow a run live, cancel it, rerun it with the same settings, and
    browse past runs.

- [ ] **JHunt**: a single-user job-hunting assistant that finds jobs, prepares
  applications, and submits only what the user has approved. Today it is split between
  the `jhunt` repo (backend: a local API, a worker and SQLite) and NabiCat's
  `/jhunt-ui` panel, which connects to it over an SSH reverse tunnel with a pairing
  script. The rebuild replaces both with one external app and no tunnel or pairing.
  - **Discovery.** The user describes the jobs they want in free text, optionally by
    chatting with the app, which asks clarifying questions. That becomes structured
    search controls (country, recency, result limit, provider filters). Searches run
    on a schedule or on demand, and missed scheduled runs are combined into one.
    Sources: JSearch (OpenWeb Ninja API, which needs an explicit country and has
    limited quota) and employer career-portal feeds. Vacancies are deduplicated and
    keep their revisions; expired postings can be archived and restored.
  - **Search control.** One shared criteria setting. Searches show live progress per
    source (queries, pages, jobs ingested), say how complete their results are, and
    can be cancelled. Cancelling keeps the jobs already ingested and does not stop
    future scheduled searches.
  - **Relevance.** An LLM judges each vacancy against the criteria and the user's
    resume evidence, recording its reasoning and anything it is unsure of. It does not
    invent preferences the user didn't state.
  - **Evidence bank.** The applicant's facts and details live in a reviewed YAML file
    (currently `resume-latex/facts.yaml` in the `jhunt` repo, with LaTeX resume
    templates). Tailored resumes and answers may only use those facts. New evidence
    the user gives while answering an application stays with that application unless
    the user agrees to reuse it.
  - **Preparation.** For a chosen job, the app reads the posting's requirements and
    asks the user all of its questions in one batch (mandatory questions block
    progress; preference questions can be skipped). It then produces a tailored
    resume PDF and checks it: no overflow without measuring first, consistent
    numbers, and coverage of a baseline resume. Generated files are immutable and
    stored by content hash.
  - **Applying.** It finds the employer's application page and navigates the form in
    a sandboxed, server-controlled browser. The LLM only proposes typed actions, and
    page content is treated as untrusted. Approvals are separate steps: creating a
    draft, registering an employer account, and the final submission of an exact
    package to an exact destination. Unknown questions pause and ask the user.
    Unsupported forms (for example LinkedIn Easy Apply) are handed to the user to
    finish manually.
  - **Accounts and email.** Employer-portal accounts are stored locally and signed in
    automatically. Registering a new account needs approval. Verification emails are
    read only from a mailbox the user connected explicitly, and only for that
    registration.
  - **Reliability.** Work runs through a durable queue with leases, bounded retries
    and deduplication. An attempt whose outcome is uncertain is never retried blindly.
    A record of every decision and transition makes any job's history traceable.
    Applications can be reset or retried deliberately.
  - **Review inbox.** One place for jobs moving through a colour-coded pipeline,
    questions to answer, packages to approve, running searches and agent tasks,
    progress and recovery controls, and notifications. It updates live without losing
    what the user is typing.
  - **Debug mode.** A fake job catalogue and a simulated employer, so the whole
    workflow can be tested without using quota or sending real applications. Real
    searches need an explicit opt-in each time.
  - **Agents.** Tasks run through interchangeable LLM providers (currently the Codex
    CLI, sandboxed). Questions and answers follow structured contracts, and tasks
    survive restarts.

## File Store blob names

- [ ] Name File Store blobs by a random ID instead of their CRC: a blob's name and size can confirm that a known file is stored, even when its contents are encrypted.
