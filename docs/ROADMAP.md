# Product and open-source roadmap

Housing Intelligence Workspace is a free, private, evidence-first decision workspace for
residential agents and investors. Its value comes from transparent research and better follow-up,
not lead harvesting, guaranteed returns, or opaque “AI scores.”

## Current foundation

- Authenticated private workspaces, saved areas, buy boxes, listings, lender scenarios, decision
  records, client matters, action items, and browser-printable property reports.
- Source/date-aware Zillow, FRED, Census, BPS, BLS, FHFA, HUD, HMDA, FEMA, and official California
  GIS adapter foundations, with data coverage and refresh visibility.
- Dated, source-backed manual rental comps and re-runnable vetted CSV import—no portal scraping.
- Reproducible score snapshots, AI area briefs constrained to stored evidence, and chronological
  backtests that suppress unsupported forecasting claims.

## Non-negotiable product principles

1. **Private by default.** Every client matter, listing, task, comp, note, lender scenario, and
   generated brief belongs to one account unless an explicit sharing design is approved.
2. **Evidence before recommendations.** Display source, observation date, update date, missing
   inputs, and freshness alongside every material conclusion.
   A successful refresh job is not itself evidence of readiness; the workspace separately reports
   source coverage that is ready, needs attention, or has not yet been evaluated.
3. **No optimistic blanks.** Missing/stale inputs reduce confidence or withhold an output; they do
   not become zero cost, positive cash flow, or a favorable recommendation.
4. **Public-first data.** Respect license/terms and provenance. Never scrape gated portals or add
   owner/contact enrichment, tenant data, or borrower-level mortgage records.
5. **Decision support, not guarantees.** Reports, scores, rent screens, and AI briefs are clear
   about their limits and are not financial, lending, legal, or appraisal advice.

## Open-source readiness

### Required before a public release

- The repository is licensed under [Apache-2.0](../LICENSE), enabling permissive use,
  contributions, and an explicit patent grant. Third-party data remains subject to its own terms.
- Publish a clean demo database/data-loading guide that contains only public or synthetic data.
- Set up GitHub issue labels (`bug`, `enhancement`, `data-source`, `good first issue`) and a
  maintainers’ triage cadence.
- Keep the version, changelog, migration upgrade notes, and documented release checklist aligned
  before publishing a tag; the first release process is documented in `docs/RELEASING.md`.
- Run CI on every protected `main` pull request; the repository now also uses weekly Dependabot
  proposals and PostgreSQL upgrade/downgrade/upgrade migration verification.

### Community contribution contract

Use [CONTRIBUTING.md](../CONTRIBUTING.md), [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md),
[SECURITY.md](../SECURITY.md), and the GitHub templates. Every new source proposal must document
its terms, coverage, cadence, provenance, idempotency, and historical availability.

## Delivery horizons

### Horizon 1 — dependable solo-agent workflow

- Keep the synthetic demo-workspace command covered by the authenticated end-to-end agent workflow;
  the current smoke test covers sign-in, client/listing/rent evidence, decision report, review,
  source coverage, and private export. Add browser-level smoke coverage as interactive behavior
  grows.
- Keep first-use guidance in the authenticated workspace, not in developer documentation or a
  public lead funnel. New agents should see the private market → criteria → client → property
  decision flow and completed work should quietly disappear from the checklist.
- Continue improving the existing immutable decision-record report when a formal handoff is needed
  without allowing live edits to rewrite the historical evidence.
- Expand outcome review only with dated, property-level facts and immutable baselines; never turn
  post-decision learning into tenant, owner, or contact enrichment.
- Keep action-item filters scoped to the account and evolve them only with clear, private
  pipeline behavior; the all-day calendar export uses only user-authorized task data and does not
  require an external account connection.
- Keep the private review queue evidence-aware: active properties with unsupported or limited
  rental comps must appear with an actionable next step before their rent is relied on in
  underwriting. Terminal decisions should not produce new research work.
- Keep candidate comparison owner-scoped and apply one explicit buy-box assumption set across
  each selected property; add new comparison metrics only when their source and missing-data
  behavior are equally clear. Preserve named shortlist comparisons as immutable snapshots rather
  than allowing live listing or criteria edits to rewrite a prior analysis.
- Keep the property pipeline anchored to immutable decision records and private action items;
  “no decision record” must remain operationally visible rather than being converted to a stage.
- Keep the generated property-diligence checklist limited to repeatable evidence and decision
  steps. Let agents tailor individual action items, but do not turn it into contact enrichment,
  a public checklist, or a hidden automated decision gate.
- Extend the current keyboard, focus, semantic error/feedback, and reduced-motion foundation with
  automated contrast and screen-reader acceptance checks. Keep mobile navigation collapsed by
  default so field agents can reach the primary workspace without a multi-row header.

### Horizon 2 — evidence depth

- Publish adapters for permitted, clearly licensed public releases with raw-file cache provenance.
- Add market supply, rent, labor, lending, hazard, and price-validation comparison views only when
  coverage and dates can be shown honestly.
- Keep rental-comp adjustments explicit, reasoned, and side-by-side with raw evidence; evolve
  adjustment assumptions only with a documented methodology and test coverage.
- Keep agent-configurable comp standards bounded, transparent, and tied to snapshots. Add broader
  condition, concession, amenity, and lease-term criteria only with reproducible inclusion rules
  and clear missing-data behavior.

### Horizon 3 — collaboration by explicit design

- Define roles, workspace membership, invites, audit trails, revocation, and report sharing before
  enabling teams or client portals. Do not turn private records public by accident.
- Add paid/MLS providers only through a separate adapter contract that preserves licensing,
  authorization, provenance, and no-contact-enrichment boundaries.

### Horizon 4 — model discipline

- Maintain walk-forward backtests, baseline comparisons, model cards, feature availability dates,
  and deployment gates for every predictive feature.
- Prefer explainable, useful screening outputs over claims of beating any brokerage or predicting
  individual property returns.

## Definition of a professional release

A release is ready when a signed-in agent can discover an area, inspect dated evidence and gaps,
link a property to a private client matter, import verified rent comps, complete conservative
underwriting, retain decisions/tasks, print a clear report, export or delete private data, and
verify what was sourced versus inferred. The project must also pass CI, apply migrations cleanly,
and document how a contributor can run it locally without private production data.
