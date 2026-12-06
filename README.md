# Titian

**Agentic flood rescue coordination for volunteer rescue teams.**

> 999 gets the calls. Titian coordinates the volunteers answering the posts 999 never sees.

Built for the ATOX × TAMAPUSC Malaysia AI Hackathon 2026, Track 4: Climate Resilience & Circular Cities.

---

## The problem

In the December 2021 floods, residents of Taman Sri Muda, Shah Alam were stranded for days. Much of the rescuing was done by volunteers in kayaks and small boats, working from SOS posts in WhatsApp groups and on social media. They had boats. They didn't have a coordinator.

Official channels like SaveME 999 and NADMA's MyDIMS get reports to government agencies. Crowdsourced maps like PetaBencana show where reports are. Nobody helps a volunteer coordinator decide **what to do next** with a flood of messy, duplicated, unverified messages, or **change the plan** when a road goes under.

## What Titian does

- **Turns chaos into cases.** Paste WhatsApp texts or drop in screenshots. The Titian Agent (Gemini) reads English, Malay and Manglish, pulls out people, needs and landmarks, merges duplicates and drafts the one follow-up question that matters most.
- **Replans live, by road or by boat, and shows its work.** When a road closes, the agent reroutes affected cases, explains why, and shows every tool call in a live trace. When no verified road is left, it switches to a boat from the nearest launch point.
- **Doesn't trust blindly.** Every report gets a rule-based trust score. Low-trust reports need a verification call before anyone is dispatched. Routes only use verified roads.
- **Keeps a human in charge.** Nothing reaches a resident or a responder without the coordinator's approval.
- **Leaves a record for next time.** The after-action view shows which roads failed, how long cases waited and where boats were needed, so councils can plan before the next monsoon.

## How it works

![Architecture](docs/images/architecture.png)

![Case lifecycle](docs/images/case-lifecycle.png)

![Dashboard layout](docs/images/dashboard-wireframe.png)

More detail: [docs/how-it-works.md](docs/how-it-works.md)

**Judges:** a five-minute testing walkthrough (reroute, boat fallback, SOS intake, Telegram loop) is in [docs/how-to-test.md](docs/how-to-test.md).

## Tech stack

| Part | Built with |
| --- | --- |
| Agent | Gemini API with function calling and structured output |
| Routing | OSMnx + NetworkX on the OpenStreetMap road network |
| Shared state | Firebase Firestore (realtime) |
| Dashboard | React, Vite, Tailwind, react-leaflet |
| Resident bot | Python, python-telegram-bot |

## Data: what's real and what's simulated

| Real | Simulated |
| --- | --- |
| Road network of Taman Sri Muda (OpenStreetMap) | The incidents and SOS messages (fictional, no real people) |
| Landmarks: suraus, masjids, schools (OpenStreetMap) | The flood area polygon |
| River water levels (data.gov.my Flood Warning API, replayed) | Road closures during the demo |
| MET Malaysia weather warnings (data.gov.my Weather API) | Boat launch points |

## Security and privacy

- **Prompt injection:** report text is treated as data only. It must fit a fixed schema, and only the coordinator can close roads or dispatch.
- **Fake reports:** trust scoring, per-sender rate limits and duplicate merging stop one sender from flooding the queue.
- **Privacy (PDPA):** sender IDs are stored hashed, and locations are deleted after a case closes.
- **Audit:** every agent step and every human approval is logged.
- **Hackathon note:** Firestore runs in test mode for the demo. In production, only signed-in coordinators can read cases.

## Running it locally

<!-- Update these if file names change -->

1. Copy `.env.example` to `.env` and fill in `GEMINI_API_KEY`, `TELEGRAM_TOKEN` and `SENDER_SALT`. Put the Firebase service account file at `serviceAccount.json`.
2. Copy `dashboard/.env.example` to `dashboard/.env` and fill in the Firebase web config.
3. Backend: `pip install -r backend/requirements.txt`, then `python backend/main.py`
4. Bot: `pip install -r bot/requirements.txt`, then `python bot/bot.py`
5. Dashboard: `cd dashboard`, `npm install`, `npm run dev`

## Roadmap

- SMS fallback for areas with weak data signal
- Silent zones: flag flooded streets with no reports and plan boat sweeps through them
- WhatsApp intake once business verification is in place
- Hand-off to official 999 responders for cases they can take

## Team


- Syafieqah: Agent and backend
- Aida: Dashboard
- Valencia: Bot, data and pitch

## AI tools used


- **Gemini API:** the Titian Agent inside the product
- **Kiro / Claude Code / Codex:** coding assistants used to build it
- **Claude:** planning and documentation

## Sources

- [data.gov.my Flood Warning API](https://developer.data.gov.my/realtime-api/flood-warning)
- [data.gov.my Weather API](https://developer.data.gov.my/realtime-api/weather)
- [Volunteer armada reaches Taman Sri Muda, The Malaysian Insight](https://www.themalaysianinsight.com/s/357610)
- [How to use SaveME999, New Straits Times](https://www.nst.com.my/amp/news/nation/2025/11/1319952/how-use-malaysias-new-emergency-app-saveme999)
- [PetaBencana's BencanaBot, Popular Science](https://www.popsci.com/technology/chatbot-monsoons-humanitarian-indonesia/)
