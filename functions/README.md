# Titian Cloud Functions

Event-driven Firebase Cloud Functions (Python 3.12, 2nd gen) that replace the
`scripts/serve_demo.py` poll loop with three Firestore triggers, reusing the
Titian `backend` package.

## Triggers (`main.py`)

| Trigger | Document | Action |
| --- | --- | --- |
| `on_roads_written` | `roads/{roadId}` (written) | `replan_for_road_change` — refresh routes of cases that use the changed road (headline feature) |
| `on_report_created` | `reports/{reportId}` (created) | `process_report` for one report, plus the credential-free Telegram follow-up steps, then dedup + trust on a new case (binds the `GEMINI_API_KEY` secret) |
| `on_case_written` | `cases/{caseId}` (written) | guarded `write_plan_for_case` using the `plan_unplanned` precondition |

## Credentials

- **Firestore via ADC.** Cloud Functions supply Application Default Credentials
  automatically. No `serviceAccount.json` is bundled or referenced.
- **Gemini key via Firebase secret.** `main.py` reads `GEMINI_API_KEY` only from
  a `SecretParam`. `EXTRACTOR=real` and `GEMINI_MODEL=gemini-3.8-flash` are
  fixed for the deployed functions.

## Bundled runtime data (`functions/data/`)

Committed copies the backend reads at runtime, resolved via the FEAT-001 env
overrides set at the top of `main.py`
(`TITIAN_GRAPH_PATH`/`TITIAN_POINTS_PATH`/`TITIAN_FLOOD_PATH`, plus the
landmarks path handed to `Deps`):

| Bundled file | Source | Env override |
| --- | --- | --- |
| `data/srimuda.graphml` | `data/srimuda.graphml` | `TITIAN_GRAPH_PATH` |
| `data/roads.geojson` | `data/roads.geojson` | (read relative to graph data) |
| `data/landmarks.geojson` | `data/landmarks.geojson` | `Deps.landmarks_path` |
| `data/points.json` | `dashboard/public/data/points.json` | `TITIAN_POINTS_PATH` |
| `data/flood_area.geojson` | `dashboard/public/data/flood_area.geojson` | `TITIAN_FLOOD_PATH` |

To regenerate the bundle, re-copy those five source files into
`functions/data/`.

## Packaging the backend

The `backend/` package and `followups.py` are **vendored** (copied) into
`functions/` so the deployed function can `import backend...` and
`import followups` from its own deploy root, without the repo-root siblings.
Re-copy `backend/*.py`, `backend/extractor/*.py`, and `scripts/followups.py`
into `functions/` after any backend change (the vendored copy must stay
identical to the edited backend).

## Deploy

Run from the **repo root**:

```sh
# 1. Set the Gemini secret (once, or when it rotates):
firebase functions:secrets:set GEMINI_API_KEY

# 2. Deploy only the functions:
firebase deploy --only functions
```

Do not add a `hosting` key here — hosting is a separate, independent deploy.
