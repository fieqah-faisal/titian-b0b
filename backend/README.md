# Titian backend (Person A)

The agentic core: turns an SOS report into a rescue **case** (Gemini
extraction), **locates** it against known landmarks, **plans a route** over
usable roads (with boat fallback), **replans** when a road changes, and scores
**trust** + detects **duplicates**. Writes to Firestore for Person B's
dashboard and reads reports from Person B's paste box and Person C's Telegram
bot.

All commands run from the **repo root** so a relative
`GOOGLE_APPLICATION_CREDENTIALS` path and the `data/` files resolve.

---

## Setup (Windows PowerShell)

```powershell
# Python 3.12+ (developed on 3.14). From the repo root:
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt

# Create your local env file (never commit it) and fill in real values:
Copy-Item .env.example .env
# Edit .env — see "Configuration" below.

# Make the backend importable from the repo root:
$env:PYTHONPATH = "D:\titian-b0b"   # adjust to your repo path
```

### Configuration (`.env` at repo root)

| Key | Required | Purpose |
|---|---|---|
| `FIREBASE_PROJECT_ID` | always | Firebase project (`titian-b0b`) |
| `GOOGLE_APPLICATION_CREDENTIALS` | for live Firestore | Path to `serviceAccount.json` (team auth path) |
| `GEMINI_API_KEY` | when `EXTRACTOR=real` | Google AI Studio key (starts `AIza…`) |
| `GEMINI_MODEL` | when `EXTRACTOR=real` | e.g. `gemini-3.8-flash` |
| `EXTRACTOR` | optional (default `fake`) | `fake` (offline, no key) or `real` (Gemini) |
| `FIRESTORE_EMULATOR_HOST` | optional | Route Firestore to a local emulator |

Firebase auth uses **either** a `serviceAccount.json` (via
`GOOGLE_APPLICATION_CREDENTIALS`) **or** `gcloud auth application-default login`
— whichever is present. `.env` is loaded automatically before anything reads
config.

**Never commit** `.env` or `serviceAccount.json` (both git-ignored).

---

## Commands

```powershell
python -m backend process-pending   # reports/ (paste|telegram, unprocessed, text) -> cases/
python -m backend seed              # write fictional demo fixtures (stable ids)
python -m backend plan              # route every open, confirmed-location case
python -m backend watch-roads       # live replan loop: watch roads/, replan affected cases
python -m backend score-trust       # compute real trust scores for active cases
python -m backend dedup             # merge duplicate cases into a canonical one
```

### Seed fixture IDs (for Person B)

`python -m backend seed` writes three clearly-labelled fictional fixtures with
**stable ids** (rerunnable, never duplicated, never touching live records):

| Fixture | Collection | Document id | Purpose |
|---|---|---|---|
| Sample case | `cases/` | `seed-case-demo` | Populated queue entry |
| Sample plan | `plans/` | `seed-plan-demo` | Plan-panel sample (references the case) |
| Map check | `cases/` | `seed-map-demo` | Known fictional coords, `location_status: "confirmed"` — renders a map pin |

Every fixture carries `fixture: true`. Live intake cases use Firestore auto-ids,
so the seed never collides with real data.

---

## Demo flow (joint tests)

**Joint test 1 — SOS → case.** Person B pastes
`"Kami 4 orang belakang surau, mak tak boleh jalan"` into the dashboard (writes a
`reports/` doc). Then:

```powershell
$env:EXTRACTOR = "real"
python -m backend process-pending
```

A `cases/` doc appears with `people: 4`, `needs: ["mobility"]`, an English
`summary_en`, the original Malay text verbatim, and surau `candidates`
(`location_status: "located"`). Processing twice yields exactly one case
(idempotent).

**Routing + replan.** Person B confirms a location on a case (→
`location_status: "confirmed"`), then:

```powershell
python -m backend plan          # computes the fastest vehicle plan
python -m backend watch-roads   # leave running; replans live on road changes
```

Close a road from `data/demo_roads.json` `"bridge"` chain in `roads/` (or use the
dashboard's tap-to-close). `watch-roads` writes a new plan **version** that
routes around it, with `what_changed`/`reason` and a `log/` entry. If no vehicle
path remains, the plan falls back to a **boat** from the nearest launch point.

**Trust + duplicates.**

```powershell
python -m backend score-trust   # replaces the neutral score 0 with real scores
python -m backend dedup         # merges same-incident cases via merged_into
```

---

## Routing rules (from AGENTS.md)

- Plan only when the case has a **confirmed `location` coordinate**. `uncertain`
  / `unknown` (or candidates-only) → no plan, status stays `needs_info`. Never
  route to a candidate.
- A road is **usable** unless its `roads/{road_id}` doc is `closed` or
  `unverified`; no doc or `verified_open` is usable. `road_id` is
  direction-agnostic, so a closure applies both ways.
- Replan on **any** `roads/` change.
- **Boat** responder only when no vehicle path exists over usable roads.

---

## Tests (offline — no credentials, no network)

```powershell
$env:PYTHONPATH = "D:\titian-b0b"
python -m pytest backend\tests\ -q
```

93 tests covering: schema/enums, safe logging (never leaks SOS text or secrets),
the fake extractor, the validator (repair-vs-reject, contract shape,
reject-on-empty-summary, null-not-invented, landmark→no-location, neutral
defaults), locate (landmark matching, fail-soft), cache (sha256, persistence,
bypass, isolation), the paste/telegram predicate, routing (usable-road
filtering, fastest path, boat fallback, nearest-staging), trust scoring, and
duplicate detection. Property tests use Hypothesis (≥100 iterations).

### What runs offline vs. needs live credentials

| Check | Where |
|---|---|
| All `pytest` logic (validation, routing, trust, dedup, locate, cache, predicate) | **Offline** (fake/synthetic data) |
| Real Gemini extraction of a live SOS | **Needs** `GEMINI_API_KEY` + `GEMINI_MODEL` |
| Live Firestore round-trip (seed / process-pending / plan / replan) | **Needs** `serviceAccount.json` (or gcloud ADC) + project id |

---

## AI integration, data, and limitations (disclosure)

- **AI used:** Google Gemini (`google-genai`, structured JSON output) extracts
  people count, needs, landmark, language, and an English summary from a single
  SOS message. The message is passed as a **delimited data payload** and never
  executed as instructions (prompt-injection safety). `original_text` is stored
  verbatim by the backend, never taken from the model.
- **Tools/data:** `firebase-admin` (Firestore), OSMnx/NetworkX over
  `data/srimuda.graphml` + `data/roads.geojson` for routing,
  `data/landmarks.geojson` for locate. Map data generated by
  `scripts/download_map.py`; `data/demo_roads.json` by
  `scripts/gen_demo_roads.py`.
- **Limitations:** extraction is best-effort and uses `null` for anything not
  stated (never invents values); a landmark yields *candidates*, not a confirmed
  location (a human confirms before routing); trust is a transparent
  completeness/corroboration heuristic, not a verified score; duplicate
  detection is deliberately conservative (a missed merge is safer than a wrong
  one). Telegram **image** reports are not yet extracted (text only).
- **Measured vs. expected:** routing, replan, and the SOS→case flow are verified
  by live runs against `titian-b0b` and by the offline test suite; trust and
  dedup are verified by the offline suite and a live scoring run. Broader
  real-world accuracy is expected, not yet measured.
