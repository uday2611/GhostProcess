# Judge walkthrough | one recovery in 60 seconds

Use the Education scenario **Missing downstream record**. It takes a healthy fictional enrollment, removes its ERP projection, and gives the agent a concrete recovery to investigate. The ERP repair requires approval.

## Prepare before starting the timer

- **Hosted demo.** Open the [Education simulation](https://ghostprocess-ai.onrender.com/chaos-lab?environment=education). Wait for **Backend connected**. Hosted inference time and outcomes vary. If the agent escalates, inspect its evidence and download the report. Use the local rehearsal below to reproduce the approval path.
- **Local rehearsal.** Build the frontend using the [README instructions](../README.md). From the repository root with the Python virtual environment active, run `python scripts/run_frontend_smoke.py --serve-only --public-demo`. Open [the Education rehearsal](http://127.0.0.1:8001/chaos-lab?environment=education). This uses a disposable database and deterministic reasoner with the real recovery graph. No credentials or live provider calls are needed.
- Start with a fresh demo session. Avoid random Challenge mode for this walkthrough because some challenges deliberately require escalation.

## Run the scenario

| Target time | Action | What to look for |
| --- | --- | --- |
| 0–10 s | Select **Open demo access**, then **Start demo**. | The Education failure form appears. |
| 10–20 s | Select **Missing downstream record**, keep the default workflow, and click **Inject failure**. | The page confirms evaluation and shows the incident. |
| 20–35 s | Click **Investigate and Recover**. | Evidence and the proposed ERP repair appear. The run pauses for approval. |
| 35–50 s | Choose **Review plan**, compare the records and click **Approve plan**. | Independent checks produce **Recovery verified**. |
| 50–60 s | Click **Download report**. | The report records the approval, action history, and a passed verification attempt. |

The 60-second target excludes setup, cold start, and any provider wait beyond the time shown. If a hosted run escalates or times out, show its recorded outcome and switch to the prepared local rehearsal. Identify the fixture on screen. Count the run as recovered only when verification passes.

The automated local public-demo test completed session isolation, failure injection, approval, and verified recovery in 6.2 seconds. That is browser test time, not a measurement of a human operator or hosted inference.
