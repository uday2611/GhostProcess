# Hackathon demo script | 2:55 maximum

Prepare a warm Education demo page and a second tab with the [local rehearsal](judge-quickstart.md). Hide credentials. Keep the offline benchmark table and a clearly labeled earlier report available. Begin with a clean session.

| Time | Screen and narration |
| --- | --- |
| 0:00–0:20 | **Command Center.** “A service can report success while the person at the other end is still waiting. An enrollment payment goes through, but a downstream record never appears. GhostProcess traces the missing step and verifies the repair.” |
| 0:20–0:45 | **Chaos Lab.** “These are synthetic workflows. Education, e-commerce, and recruitment each have their own delivery path. For this run, I’ll remove a downstream education record.” Start the demo, select **Missing downstream record**, and inject it. |
| 0:45–1:20 | **Investigations.** Click **Investigate and Recover**. “The agent chooses which evidence to read next. It compares recorded deliveries with the current projections, diagnoses the gap, and previews the repair.” Show an evidence item, select **Review plan** and compare the current and proposed records. |
| 1:20–1:55 | **Approval and verification.** “This ERP change needs approval of the exact plan.” Click **Approve plan**. Point to **Recovery verified** and explain that a separate check reads persisted state and reruns the invariants. |
| 1:55–2:20 | **Case record.** Download the report and show the approval, action, and verification result. “If source evidence is missing or the action is outside policy, the run can escalate.” |
| 2:20–2:45 | **Benchmark.** “Across 14 seeded offline cases, the fixed baseline got 3 of 13 root causes right and the fixture-driven agent graph got 13 of 13. Eligible autonomous recovery went from 2 of 3 to 3 of 3. This measures a small simulated corpus with a deterministic reasoner.” |
| 2:45–2:55 | **Close.** “GhostProcess turns a silent workflow failure into an evidence-backed decision and a verifiable outcome.” |

If a hosted run stalls, name the current state and cut to the local fixture or a labeled prior replay. Avoid presenting a replay as live execution. End at 2:55 even if a run waits longer.
