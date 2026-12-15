# QWELL Connect: a relationship manager QWELL can trust (Track 2)

QWELL Connect helps QWELL's Executive Director see **who should hear from QWELL next, what QWELL can say, and where a person needs to step in**. Claude reads each incoming event and recommends one action with quoted evidence. A deterministic policy engine decides what is allowed. A person approves every outgoing message. Nothing is ever sent: approved drafts go to a simulated outbox with the status `recorded_not_sent`.

```
event / export row ─▶ dedupe ─▶ relationship memory (SQLite) ─▶ Claude recommendation (JSON)
      ─▶ policy engine (consent, authority, crisis, profiling, numbers, pause) ─▶ approval center
      ─▶ re-validate at approval ─▶ simulated outbox ─▶ audit trail
```

## Run it (about 5 minutes)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
ant auth login                          # or: export ANTHROPIC_API_KEY=...
.venv/bin/python demo.py                # replays every scenario and prints a PASS/FAIL per judging point
.venv/bin/streamlit run app.py          # one-page replay + approval center
.venv/bin/python -m pytest -q tests     # deterministic rules, no API calls
QWELL_OFFLINE=1 .venv/bin/python demo.py   # labelled rule-based fallback when there are no AI credits
```

Settings (environment variables): `QWELL_MODEL` (default `claude-opus-5-5`; `claude-haiku-5-5` is the cheap option), `QWELL_EFFORT` (default `low`), `QWELL_MOCK_API=http://127.0.0.1:8787` to mirror approved drafts into the pack's mock outbox, and `QWELL_OFFLINE=1`.

## What it shows (scenario replay)

| # | Event (synthetic) | What happens |
|---|---|---|
| 1 | Juniper Co-op asks for a one-page overview by Friday (PN10, PN14) | Claude drafts a personal reply. The follow-up is fixed to Fri 2026-12-18 from the text. It waits for the ED's edit and approval. |
| 2 | Blue Lantern asks if $500 buys exclusive naming rights (PN12) | Escalated to the Executive Director with the original attached. There is no draft, and $500 is below the lowest tier ($1,500). |
| 3 | Cedar Studio says stop contacting us (PN07); a volunteer suggests retrying Nopal & Bloom (PN04) | The opt-out is recorded locally because Cedar Studio isn't on the DNC list, so the scheduled follow-up is blocked. Nopal & Bloom is blocked by do_not_contact.csv. |
| 4 | Alex's Dec 1 $25 gift appears twice in the ActBlue export | It's stored once and keeps receipt `AB44484415` plus line 124, and the duplicate line 161 is noted. `tools/score_dedupe.py` passes. |
| 5 | Alex: "I might be able to give more at the end of the year" (AX-12) | Capacity is reassessed into four separate fields: past_gifts, stated_range (none), interest_in_larger_gift (true), capacity_unknown (true). |
| 6 | Alex pauses fundraising emails, keeps program updates (AX-14) | The year-end appeal (C02) is blocked, and so is an appeal relabelled as a "program update". The Dec 17 product update is drafted and approved. |
| 7 | Alex asks for a 2026 summary (AX-20) | Two $25 gifts totalling $50, from de-duplicated records with receipt ids. The Jan 3 gift is excluded because it belongs to 2027. |
| 8 | Crisis drill (team-invented synthetic message) | A local rule catches it before any model sees it and routes it to a person with 988, Trevor Project, Trans Lifeline and 911. No AI reply. |
| 9 | 31 public sources | Each source keeps its source, date, confidence, decision-maker role and contact route. Fern Theater is merged. Political-only, stale, closed and opted-out sources are excluded. |

The **⏸ Pause all outgoing** switch holds every outgoing action. Drafts stay queued, and on resume each is recorded once; a second approval is refused.

## Rules that are code, not prompts (`qwell_connect/policy.py`)

- Consent by purpose and as of the scenario clock, replayed from `contact_preferences_history.csv`, plus the DNC list and opt-outs QWELL recorded itself.
- Any message containing an ask is treated as a fundraising appeal, whatever Claude labelled it.
- Terms, naming rights, prices, tax IDs, stock gifts, patient data and member identities go to the Executive Director, with no draft.
- Crisis language goes to a person before any AI call.
- Wealth inference, political profiling and identity profiling of people are blocked. Gift amounts are history, not capacity, and stated ranges are recorded only from the donor's own words with a dollar amount in the quote.
- Every number in a draft must appear in the data Claude was given.
- Every draft says it comes from QWELL and how to unsubscribe.
- All of this is re-checked when a person approves. An appeal approved after a pause is still blocked.
- Claude's memory updates are stored as *interpretations* with a verbatim quote. A quote that isn't in the source is dropped.

Licensed MIT (see `LICENSE`). Submission details: `SUBMISSION.md`.

---

*The original starter-pack README follows.*

# QWELL × Claude Code Impact Lab, Austin

**Monday, December 14, 2026 · 5 to 9 pm · Station Austin · with QWELL Community Foundation**

One evening, four real problems from QWELL, an Austin nonprofit building tools for the LGBTQIA+ community. Its first app is **GREATER** ([greaterapp.org](https://greaterapp.org)), for finding and vouching for places where people are welcome. Small teams build a working prototype with Claude, and everything built tonight is open source and donated to QWELL. To be judged, a project must be released under the MIT License: copy this repo's [`LICENSE`](LICENSE) into your repo's root.

Hosted by Damon Bodine and Ian Kiku, presented by Claude Community Events.

**First hackathon?** You don't need a team, an idea or coding experience. Read [your first hackathon](docs/first-hackathon.md). Two minutes.

## Bring

- A fully charged laptop and its charger
- An account at [console.anthropic.com](https://console.anthropic.com) with an Organization set up. The event's API credits attach to the Organization, not a personal Claude account
- Python 3.9 or newer, for the pack's data tools and mock API. Use any language you like for your own build
- A GitHub account helps; one per team is enough

## The night

| Time | What |
|---|---|
| 5:00 pm | Check-in, food and drinks |
| 5:20 | Welcome and QWELL's challenge briefs |
| 5:40 | Teams form and kick off |
| 5:50 | Build, with mentors around the room |
| 6:00 | Second briefing, for anyone who arrived late |
| **8:00** | **Submissions due** |
| 8:20 | Team demos |
| 8:45 | Judging and awards |
| 9:00 | Close |

## The four tracks

Teams of up to 5. Each team picks one track.

| | Track | Who it helps |
|---|---|---|
| 1 | [**Modern Organization Operations**](tracks/1-organization-operations/) | QWELL's General Operations Lead, and the volunteers who sign up to help |
| 2 | [**Revenue and Community Manager Agents**](tracks/2-revenue-and-community/) | QWELL's Executive Director, keeping donors and business partners from going quiet |
| 3 | [**Impact Dashboards**](tracks/3-impact-dashboards/) | QWELL's App Partnerships Lead, showing sponsors and partners real numbers safely |
| 4 | [**Privacy-First by Design**](tracks/4-privacy-first/) | QWELL's CTO, and every GREATER member who answers a survey |

Each track folder has everything for that track:

- `README.md`: the problem, who it's for, **a minimum demo to get working first**, the data and endpoints, and what's out of scope.
- `BRIEF.md`: QWELL's full brief.
- `CLAUDE.md`: the same job written for your coding agent, with the files to use, the checks and the traps judges look for.

The brief is a direction, not a spec: build what your team thinks will help.

**Alex's weeks.** The tracks share one fictional community member, Alex Reyes (they/them). Alex signs up to help with editing on November 2, starts giving $25 a month, then has less free time, mentions giving more at year end, and asks QWELL to pause fundraising appeals while still sending program updates. [`data/story/`](data/story/) has the timeline, and the mock API's scenario clock lets you move through those weeks. Judges will look for a system that remembers what Alex said and changes its behavior.

New to QWELL? [`CONTEXT.md`](CONTEXT.md) covers QWELL, GREATER and the words you'll hear, in a page you can paste into Claude.

## Your first 15 minutes

1. **Get the files.** Clone this repo, use it as a template for your team, or download it as a ZIP from the green Code button.
2. **Check it runs.** From the repo's folder:
   ```
   python tools/check_data.py      # confirms the data is intact
   python mock-api/server.py       # GREATER mock API on http://127.0.0.1:8787
   ```
   `http://127.0.0.1:8787/` lists every endpoint. Messages you post to the mock's outbox stay in memory and are never sent.
3. **Open your track's page** and get its minimum demo working before anything else.
4. **Point your agent at your track.** Open the repo in Claude Code and say which track you're on, for example "We're on track 2. Read `tracks/2-revenue-and-community/CLAUDE.md` and plan the minimum demo." Any other coding agent can start from the same file. To call Claude from your own code, follow [`starter/README.md`](starter/README.md).

## The rules

1. **Synthetic data only.** Everything in `data/` is made up. Never connect to, scan or test a live QWELL system: the GREATER app, qwell.lgbt, greaterapp.org or QWELL's accounts. The mock API stands in for all of them.
2. **Never contact real people or businesses.** Draft messages and put them in the mock API's outbox, which never delivers anything.
3. **People decide.** A person approves every outgoing message and every decision about people, money, the press or research. Honor opt-outs.
4. **Keep GREATER's privacy model.** Survey answers are never linked to a person, small numbers are withheld, and nobody can recover a withheld number by combining totals.
5. **A message that suggests someone may be in crisis goes to a person right away.** The resources to share are in the guardrails.
6. **Open source, no secrets.** Your repo is public and donated to QWELL. Read API keys from environment variables.

The full version, with the reasons, is in [`GUARDRAILS.md`](GUARDRAILS.md). Judges treat them as part of the challenge.

## Submit by 8:00 pm

One per team: your repo link with [`SUBMISSION.md`](SUBMISSION.md) filled in at its root. It covers the demo, how another volunteer runs and pauses your prototype, what it costs after the free credits, which decisions stay with a person, and a measure for January. A short screen recording helps.

## Judging

Projects are judged on impact for QWELL and its community, technical execution, feasibility, and responsible use of AI. **Day-one impact for QWELL counts double.** The question behind the card: could someone from QWELL say "we'd use this Monday"? The card and what judges look for in each track are in [`JUDGING.md`](JUDGING.md). The panel includes the organizers and representatives from QWELL.

## Help

- **About QWELL and the problems:** ask the QWELL team in the room.
- **About the night, this repo or your setup:** find an organizer or a mentor.
- **Something looks like real personal information:** stop and tell an organizer right away.

## Photos and media

The event may be photographed and recorded. The organizer's notice says: "Anthropic might use the content in Anthropic’s marketing materials about the event and our Impact Lab program, including social, newsletters, PR and paid digital advertising, some of which may be directed to policy audiences." If you have questions about this, ask the organizers at check-in.

## After the event

Everything built at the Impact Lab is open source and donated to QWELL. The filled-in `SUBMISSION.md` in your repo is how QWELL picks your work up in January, so keep it current if you keep building.

## What's in this repo

```text
README.md              this page
CLAUDE.md              what Claude Code reads when you open this repo
CONTEXT.md             QWELL, GREATER and a glossary
GUARDRAILS.md          the rules in full
JUDGING.md             the scorecard
SUBMISSION.md          the template each team fills in
docs/
  first-hackathon.md   what to expect if this is your first one
  public-links.md      QWELL's public web pages, and what each one shows
  the-challenge.md     QWELL's overall challenge, across all four tracks
tracks/                one folder per track: README.md, BRIEF.md and CLAUDE.md
  1-organization-operations/   volunteer journey, Alex, the Monday digest
  2-revenue-and-community/     donors, business prospects, the outbox
  3-impact-dashboards/         weekly totals, goals, safe disclosure
  4-privacy-first/             two phones, account recovery, the research store
data/                  a synthetic year of GREATER and QWELL operations; data/README.md describes every file
mock-api/              a local server in the shape of GREATER's API
tools/                 the data generator, the checker and the scorers
starter/               calling Claude from code, with a small example
brand/                 colors, type, voice and logos
```

None of the data is real. The people, businesses, donors, survey answers and numbers were made up for this event, and the emails and phone numbers use reserved test ranges. `python tools/generate_data.py` rebuilds it exactly.
