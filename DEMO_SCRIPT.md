# Two-minute recording: QWELL Connect

**Setup.** Run `.venv/bin/streamlit run app.py`, open http://localhost:8501 in a window about 1280 px wide, and zoom to 100%. Load the page fresh, or press **Reset demo**, so the screen says **Next · 1 of 9**. Each "Run next scenario" makes one Claude call (about 6–10 s in rehearsal; it can be slower). Cut those waits in the edit, or pause the recording while the spinner runs.

| Time | Click | Say / show |
|---|---|---|
| 0:00–0:15 | (nothing) | Point at the header: "QWELL Connect. Claude recommends, policy checks, a person approves." Point at **Synthetic demo · Nothing is sent** and **Outgoing messages active**. |
| 0:15 | **Run next scenario** | "Juniper Co-op asks for a sponsorship overview." *Cut the model wait.* |
| 0:20–0:32 | (scroll a little) | The badge reads **Needs review** with the headline "Draft reply… ready for your review". Show the next step (Executive Director), the **Follow-up Fri, Dec 18** and the yellow **Staff follow-up: Send the one-page sponsorship overview**. |
| 0:32 | **Open in Needs review** | The draft sits beside the incoming message, with consent ("One-to-one reply · Allowed") and the policy result. |
| 0:36 | Edit the **Subject** (for example "Your sponsorship overview is on its way") | "The Director edits Claude's draft." |
| 0:42 | **Approve to simulated outbox** | The green message: "Recorded in the simulated outbox… Nothing was sent." |
| 0:46 | **View it in the simulated outbox** | Badge: **Recorded · not sent**. |
| 0:50 | **Replay** (top navigation), then **Run next scenario** | "Blue Lantern asks if $500 buys exclusive naming rights." *Cut the model wait.* Juniper stays on screen, labelled **Previous result**, while it runs. |
| 0:58–1:25 | (scroll slowly) | The **Escalated** badge and **Authority rule** chip, and "Escalated to the Executive Director. No draft was written." The bullets: naming rights is a sponsorship term; it's a request for terms; $500 is below the lowest tier ($1,500). **Triggered by** "exclusive", "naming rights", "$500". Then the incoming message and the exact quote. Juniper sits just below, under **Earlier results**: both outcomes at a glance. |
| 1:30 | **Trace in audit trail** (on the Blue Lantern card) | The trail: incoming event recorded → Claude recommended (model, tokens, cost) → Policy: escalated, with the reason. |
| 1:45 | Pick **#1 · Juniper Co-op** in "Trace one decision" | The trail: recommended → allowed, waits for a person → staff edited the draft → approval re-checked → recorded in simulated outbox (not sent). |
| 1:55–2:00 | Point at the header badge | "All of this is synthetic data, and nothing is ever sent." |

**Backup.** `.venv/bin/python demo.py` prints a PASS/FAIL for each judging point (live Claude). `QWELL_OFFLINE=1 .venv/bin/streamlit run app.py` runs with no API calls, but uses generic, labelled drafts, so don't use it for the recording.
