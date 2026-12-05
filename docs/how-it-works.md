# How Titian works

Every report becomes a case that moves through six stages: intake, understand, check, locate, plan, act. Any new event, such as a reply, a road change or a duplicate, sends the affected cases back through the agent.

Gemini does the reading and the judgment calls. Plain code does the geometry, the routing, the ETAs and the trust maths, so every number can be checked.

![Case lifecycle](images/case-lifecycle.png)

## 1. Intake: three doors, one queue

- **Paste box:** the coordinator pastes WhatsApp text or drops in a screenshot of a post. Images are shrunk to about 800 px before saving.
- **Telegram bot:** residents message the bot directly. A shared location arrives as exact coordinates.
- **Replies:** an answer to a follow-up question attaches to the existing case.

The raw report is always kept, and each case lists the reports it came from.

## 2. Understand

Gemini reads the text or image and must answer in a fixed schema: people, needs, landmark, an English summary, language, confidence and what's missing. Unknown means empty, never a guess. English is the default; the agent replies in Malay only when the resident writes in Malay.

## 3. Check: duplicates and trust

**Duplicates.** Cases close together, with a similar head count and a short time apart, are merged after the coordinator confirms.

**Trust score.** Rules set the score and Gemini only explains it, so it can be audited.

| Signal | Effect |
| --- | --- |
| Location inside the flood area | raises |
| Shared GPS location | raises |
| Matches another independent report | raises |
| Sender sent many reports in a short time | lowers |
| Location far outside the affected area, or contradicting details | lowers |

Trusted cases go straight to the queue, middle scores get "Verify by call", and low scores are held.

## 4. Locate

- A shared GPS location wins.
- Otherwise the landmark is matched against OpenStreetMap places inside the flood area. One match is located, several are uncertain, none is unknown.
- When the location or head count is missing, the agent drafts one follow-up question for the coordinator to approve.

## 5. Plan: by road or by boat

Each road segment is **verified open**, **unverified** or **closed**. Routes only use verified open roads.

1. **Vehicle:** the fastest path from each staging point over verified roads, with an ETA from real road speeds.
2. **Boat:** if no road path exists, the nearest launch point, with the ETA from distance and a stated boat speed.
3. **Neither:** "No verified approach", plus a field-check request for the unverified roads that would help most.

## 6. Act

Every outgoing message is a draft until the coordinator approves it. Dispatch means the coordinator assigns a team to the current plan.

A case moves through: new → needs info → ready → dispatched → rescued, handed to 999, or closed.

## 7. The agent loop

The backend listens for new reports, replies, road changes and coordinator edits. For each event it:

1. Works out which cases are affected
2. Calls the tools each case needs: locate, trust, plan
3. Saves a new plan version with what changed and why, if the plan changed
4. Logs every tool call, which feeds the live agent trace on the dashboard

## 8. When things break

| Failure | Fallback |
| --- | --- |
| Gemini errors or rate limits | Cached extractions, a manual case form, template reasons |
| Venue Wi-Fi drops | Phone hotspot; map and data load from local files |
| Telegram fails | The paste box covers intake |

## 9. Architecture

![Architecture](images/architecture.png)
