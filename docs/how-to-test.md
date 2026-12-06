# How to test Titian

A five-minute walkthrough for judges. It covers the live reroute, the boat
fallback, SOS intake, and the Telegram resident loop.

The dashboard talks to Firestore directly, so the map, queue and trace update in
real time as you (and the backend agent) act.

---

## Before you start

If you are opening a **hosted link we gave you**, everything below works as-is —
skip to [The walkthrough](#the-walkthrough).

If you are running it **locally**, two things must be true first:

1. **The demo is seeded.** From the repo root, with the backend `.env` filled
   in (`FIREBASE_PROJECT_ID`, Firebase credentials):

   ```
   python scripts/seed_demo.py --clean --hero
   ```

   This wipes test data, sets up the demo roads, and writes the ready hero case.

2. **The backend is running.** In a terminal you keep open for the whole demo:

   ```
   python scripts/serve_demo.py
   ```

   Its first line prints `serve: extractor = real` (live Gemini) or
   `serve: extractor = fake` (offline). This process is what reroutes on a road
   close and turns pasted/Telegram reports into cases — if it is not running,
   steps 2–5 below will not react.

> **Note on the AI extractor (steps 4–5).** Turning a *new* SOS message into a
> case uses the Gemini API, which needs a billing-enabled key in `.env`
> (`EXTRACTOR=real`). If the key has no quota, new reports will not become cases
> and you will see `serve: report -> failed` in the backend terminal. The
> pre-seeded hero case (steps 1–3) does **not** need Gemini, so the reroute and
> boat demo always works regardless.

---

## The walkthrough

### 1. See the first plan

Open the dashboard. The case **"4 people behind the surau; the mother cannot
walk"** already has a vehicle plan from **Staging A**, about **9 minutes**.
Select the case to see its route drawn on the map and its plan card on the right.

### 2. Close a road and watch it reroute

On the map, click the road **Jalan Desa Kemuning 2** and choose to close it.
Within a few seconds the plan changes on its own:

- a **new route** is drawn (the old one briefly fades out),
- a **"Plan changed"** card appears with the reason, and
- **new steps** show up in the agent trace.

This is the live replan loop: closing the road is a Firestore write, the backend
agent notices it and recomputes the fastest route over the roads that are still
verified.

### 3. Close the last road and watch it switch to a boat

Now close **Jalan Desa Kemuning 1** as well. With no verified road left into the
area, Titian falls back to a **boat from Launch North** — the plan card switches
to a boat responder and the route is drawn as a dotted open-water line.

### 4. Paste an SOS and watch a case form

In the paste box, paste an SOS message, for example:

> Help, 3 of us stuck at the masjid, my grandfather can't walk.

A new case appears in the queue. Because the message names a landmark (a masjid)
but no exact spot, the map shows **candidate places** as dashed circles, and the
agent drafts the single **follow-up question** that matters most — waiting on the
dashboard for your approval. (This step needs the AI extractor; see the note
above.)

### 5. Close the loop with the Telegram bot

From your phone, message our Telegram bot **[@botname]**.

1. On the dashboard, **approve** the drafted follow-up question for the case.
2. The question **arrives on your phone** in Telegram.
3. **Reply with the place name** (or share your location). The backend folds your
   reply into the case and the **location locks** — the case moves from
   "candidates" to a confirmed point, and a plan is computed for it.

That is the full resident loop: a real person on Telegram, a coordinator
approving each message, and the agent doing the routing in between.

---

## If something does not react

- **Nothing happens when I close a road.** The backend
  (`python scripts/serve_demo.py`) is probably not running, or was stopped. The
  dashboard only writes the road status; the backend is what reroutes. Start it
  and try again.
- **A pasted/Telegram SOS never becomes a case.** Check the backend terminal.
  `serve: report -> failed` means the Gemini extractor call failed (usually a
  billing/quota issue on the API key). For an offline demo, set `EXTRACTOR=fake`
  in `.env` and restart `serve_demo.py`; the pre-seeded reroute demo (steps 1–3)
  is unaffected either way.
- **To reset between runs.** Re-run `python scripts/seed_demo.py --clean --hero`
  to put roads and the hero case back to the starting state, then restart
  `serve_demo.py`.
