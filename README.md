# QWELL Connect

QWELL Connect helps QWELL’s Executive Director review donor and sponsor follow-ups, honor contact preferences, and see which requests need a decision.

Built by **Ravi Konduru** as a solo project at **QWELL × Claude Code Impact Lab, Austin**, presented by Claude Community Events. The project addresses the [Revenue and Community Manager Agents track](tracks/2-revenue-and-community/).

[Download the demo recording](https://github.com/krtagorek/qwell-connect/releases/tag/hackathon-demo) · [Read the submission and handoff](SUBMISSION.md)

The demo uses synthetic data. Approved drafts go to a simulated outbox. Nothing is sent.

## Quick start

From the repository root, with Python 3.10 or newer:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
QWELL_OFFLINE=1 .venv/bin/streamlit run app.py
```

Offline mode uses a labeled rule-based fallback and needs no API key. Open the local URL printed by Streamlit and select **Run next scenario**.

### Run with Claude

Sign in with `ant auth login` or set `ANTHROPIC_API_KEY` in your environment. Then launch the app without `QWELL_OFFLINE=1`:

```bash
.venv/bin/streamlit run app.py
```

See [submission and handoff notes](SUBMISSION.md) for model settings, estimated costs, and the optional mock API.

## Three decisions to try

| Scenario | Outcome |
| --- | --- |
| **Juniper Co-op** asks for a sponsorship overview. | Review and edit the draft, then approve it to the simulated outbox. The overview itself remains a staff follow-up. |
| **Blue Lantern** asks whether $500 buys exclusive naming rights. | The authority rule routes the request to the Executive Director. Open the audit trace to see why. |
| **Cedar Studio** asks QWELL to stop contacting them. | The opt-out suppresses follow-up and prevents a send-ready draft. |

The remaining scenarios cover duplicate gifts, donor capacity evidence, a pause on fundraising appeals, a verified year-end gift summary, crisis routing, and business evidence. See the [demo run sheet](DEMO_SCRIPT.md) for the recording walkthrough.

## How it works

Claude recommends an action and cites the original message. The app keeps those interpretations separate from verified records in SQLite. Policy checks cover consent, authority, profiling, and numbers in drafts. A person can edit, reject, or approve each draft, and approval runs the policy checks again. The app records outcomes in an audit trail and provides a relationship CSV export.

Use **Pause all outgoing** to hold approvals. Crisis messages route directly to a person before any model call.

## Checks

```bash
.venv/bin/python -m pytest -q tests
QWELL_OFFLINE=1 .venv/bin/python demo.py
```

The demo prints a pass/fail summary and runs the Track 2 gift deduplication scorer.

## What I’d improve next

- Walk through the approval queue with QWELL’s Executive Director and a volunteer using synthetic cases. Check whether each item makes the next action, owner, and due date clear.
- Rehearse a week of follow-ups and measure staff time per review, missed due dates, and whether opt-outs consistently stop outreach. Use the results to decide whether to pilot with real records after an access and privacy review.

## Event materials

[Original event and starter-pack README](https://github.com/krtagorek/qwell-connect/blob/2dc050bc4a561bee4b1636f8b8f0c951acf0e6a5/README.md) · [Judging criteria](JUDGING.md) · [QWELL guardrails](GUARDRAILS.md) · [MIT License](LICENSE)
