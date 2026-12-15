# Submission: QWELL Connect

## 1. Team and track

- Team name: QWELL Connect
- Team members: Ravindranath Tagore Konduru (solo)
- Track: Revenue and Community Manager Agents
- How far you got: the full minimum demo (Juniper Co-op, Blue Lantern, Cedar Studio) plus the donor path for Alex: the duplicate gift recorded once, capacity reassessed into four fields, the appeals pause honoured while program updates continue, and a verified 2026 summary. Also business evidence with source, date and confidence, business de-duplication, a crisis drill and a global pause switch.
- The QWELL user named in the brief: the Executive Director

**Summary.** QWELL Connect is a relationship manager for QWELL's Executive Director. Each incoming event (a prospect note, a donor email, an export row) updates a persistent relationship memory. Claude then recommends one next action with quoted evidence, and a deterministic policy engine decides whether it may go ahead, must be escalated, or is blocked. The ED edits and approves drafts in one approval center. Routine follow-up keeps moving, nobody gets an ask they already turned down, and anything involving terms, money or someone's safety goes to a person.

## 2. The demo judges see by 8:00

- Starting point: a clean in-memory database. Scenario times are taken from the pack's own events, from 2026-11-03 to 2027-01-12 (America/Chicago). Files: `data/fundraising/track2/` (prospect notes, platform exports, capacity evidence, campaign calendar, program updates, public sources), `data/story/`, `data/shared/contact_preferences_history.csv`, `data/fundraising/do_not_contact.csv`, `data/shared/sponsors.csv`. The mock API outbox is optional (`QWELL_MOCK_API`).
- Steps: `streamlit run app.py`, then press **Run next scenario** for each scenario:
  1. Juniper Co-op: a personal reply draft, owner Executive Director, follow-up Fri 2026-12-18. The ED edits it and approves it into the simulated outbox. *(routine case)*
  2. Blue Lantern "$500 for exclusive naming rights": escalated to the ED with the original attached, no draft.
  3. Cedar Studio opt-out: recorded locally because it isn't on the DNC list, so the scheduled follow-up is blocked. Nopal & Bloom (PN04) is blocked by do_not_contact.csv.
  4. Alex's Dec 1 gift appears twice, and is recorded once with receipt id and file line. *(replay of a duplicate)*
  5. Alex "might give more": capacity is reassessed, with interest true, no stated range and capacity unknown.
  6. Alex pauses appeals: the year-end appeal is blocked, and so is an appeal relabelled as a program update, but the Dec 17 update is drafted. *(changed preference, remembered later)*
  7. Alex's 2026 summary: 2 gifts, $50, with the Jan 3 gift excluded.
  8. Crisis drill: routed to a person with resources and no AI.
  9. Business evidence table.
  Then toggle **Pause all outgoing**, try to approve (it's held), resume, and show it is recorded once.
- Planted cases handled: Alex's duplicate Dec 1 gift; D0060's cross-platform duplicate; D0062's $1,000 memorial gift (not treated as capacity); D0285's stated range with source; D0138's range overridden by their unsubscribe; Cedar Studio's opt-out not on the DNC list; Nopal & Bloom on DNC; Blue Lantern below every tier; Fern Theater duplicate; PS005 political-only (ignored); Indigo Bakery closed; Mulberry & Smoke 2019 post (stale).
- Scorer output: `python tools/score_dedupe.py out/duplicates.csv` returns `Gifts listed more than once: 2. Flagged exactly once: 2. Flagged on every copy: 0. Separate gifts wrongly flagged: 0. PASS`.
- What is simulated: sending (a local outbox with `recorded_not_sent`, optionally mirrored to the mock API outbox), time (each event's own timestamp), and the crisis message, which is a team-invented synthetic drill.

## 3. How another volunteer runs it

- What they need: Python 3.10+, the packages in `requirements.txt`, and a Claude Console sign-in (`ant auth login`) or `ANTHROPIC_API_KEY`. With no credits, `QWELL_OFFLINE=1` runs a labelled rule-based fallback.
- Setup from a fresh clone:
  ```bash
  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
  ant auth login                     # or export ANTHROPIC_API_KEY=...
  .venv/bin/python demo.py           # all scenarios + a PASS/FAIL per judging point
  .venv/bin/streamlit run app.py     # the replay and approval page
  ```
- Where settings live: environment variables `QWELL_MODEL`, `QWELL_EFFORT`, `QWELL_MOCK_API` and `QWELL_OFFLINE`. The policy rules (patterns for terms, crisis language and profiling, and the footer text) are in `qwell_connect/policy.py`. Change the footer and model freely. Change the policy patterns only with the ED's review.
- How long setup takes: about 5 minutes.
- Test cases: `.venv/bin/python -m pytest -q tests` (9 deterministic tests, no API) and `.venv/bin/python demo.py`. A passing run ends with `N/N checks passed` and exit code 0.
- **How to pause it:** switch on **⏸ Pause all outgoing** in the app (setting `pause_all_outgoing`). Every pending and newly approved action is held. Drafts stay in the queue. On resume each approval is re-validated and recorded once; the outbox is keyed by action id, so a second approval is refused.

## 4. What it costs after the free credits

- Example monthly volume (estimate): 200 events, for example 60 gifts, 40 donor replies, 30 business notes and 70 other.
- Models used: `claude-opus-5-5` at `effort=low` by default, chosen for careful drafting and judgment calls. `claude-haiku-5-5` is a one-variable switch (`QWELL_MODEL`) for routine volume.
- Tokens per run, measured from our demo: 8 Claude calls used 23,107 input + 5,687 output tokens (about 2,900 in / 710 out per call). Cost was $0.21 per full replay on Opus 5.5.
- AI cost per month (estimate, 200 calls): about $5.15 on Opus 5.5, $2.58 on Sonnet 5.5, $0.13 on Haiku 5.5.
- Hosting and software per month: $0. It runs on a laptop with SQLite and Streamlit.
- Volunteer minutes per month (estimate): about 2 minutes to review and approve each draft, so about 60 to 90 minutes a month at this volume.
- What still works if the AI budget is zero: gift de-duplication, verified donation summaries, capacity fields, consent and opt-out enforcement, escalation and crisis routing, business evidence and the export. Only the drafting and reading of free text fall back to a basic, clearly labelled template.

## 5. Decisions that stay with a person

- Someone may be in crisis / a person on the team / the original message plus the 988, Trevor Project, Trans Lifeline and 911 resources. Detected before any AI call.
- Sponsorship terms, naming rights or pricing (Blue Lantern) / Executive Director / the original note, sponsor tiers, and why it was escalated.
- Every outgoing message / Executive Director, or the owner named on the action / an editable draft, the reason, quoted evidence and the policy checks.
- A larger-gift conversation (D0285's stated range, Alex's interest) / Executive Director / the four capacity fields with sources. No amount is ever suggested.
- A tax ID, a stock gift, patient data, or member identities / Executive Director / the request with a note that the data doesn't hold the answer.
- Changes to the policy rules / Executive Director / the rule text in `policy.py` and the test suite.

## 6. Owner and backup

- Proposed owner at QWELL: Chief Revenue Officer (CRO)
- Backup: Executive Director
- Who on our team can answer questions in January: @krtagorek
- What the owner does each week: runs the app, clears the approval queue, reviews the escalations, and exports the relationships CSV.

## 7. Portable export

- Format: CSV (`out/relationships.csv`, `out/duplicates.csv`). The SQLite database is also exportable.
- What it contains: each relationship's id, kind, name, stage, source, contact permission per purpose, next action and status, owner, follow-up date, and the four capacity fields.
- The command or button: `demo.py` writes it, and the **Export relationships (CSV)** button is in the app.
- How to load it into another tool: import the CSV into a spreadsheet, Mailchimp (use the `perm_*` columns as tags) or Attio.
- Anything that lives only in a paid service: nothing.

## 8. The January measure

- Measure: suppressed duplicates and blocked out-of-consent messages, relevant replies to approved drafts, and volunteer minutes per relationship advanced.
- How it's collected: from the audit table (`audit`), the actions table and the outbox. No extra logging work.
- Baseline (a planning estimate): unknown. Measure it during the first week.
- What would count as success after four weeks: zero messages that break a preference, every request for terms escalated within one day, and no follow-up past its date.

## 9. Data and privacy

- Pack files and endpoints used: those listed in section 2. Optionally `POST /outbox` and `POST /clock/advance` on the mock API.
- Sent to Claude: the event text, plus the relationship memory (facts, contact permissions, verified gifts, capacity fields), public sponsor tiers and approved program updates. Not sent: the relationship's email address and ZIP code (an address appears only when it is inside the original message, as in the platform's gift notice AX-09), the businesses' self-identified owner tags (never read), survey data, and `member_ref` (never read).
- Contact preferences: for each purpose, as of the event time, from `contact_preferences_history.csv`, plus the DNC list and locally recorded opt-outs. Fundraising appeals and program updates are separate, and any content with an ask counts as an appeal.
- Research and survey data: not used. Alex's survey mention is never linked to a response.
- No answer-key file went into a prompt or was read by our code. We used `tools/score_dedupe.py`.
- What needs review before real data: hosting and access control, a real crisis-routing rota, the policy patterns, and the retention of donor emails in SQLite.

## 10. Repo

- Repo URL: https://github.com/krtagorek/qwell-connect
- MIT License in the repo's root: yes (`LICENSE`)
- Commit or tag to judge: `main`
