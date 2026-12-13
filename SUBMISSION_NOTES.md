# Submission notes - WorkElate Renewal

**Team / members:** Fill in at the venue.

## Reproduction

- Language: Python 3.9+.
- Dependencies: Python standard library only.
- Pilot command: `python renewal_solver.py Renewal/data/1000/renewal > pilot.jsonl`
- Rollout command: `python renewal_solver.py Renewal/data/10000/renewal > rollout.jsonl`
- Model usage: none; no Gemini API calls; ₹0 API cost.
- Checker: Pilot 121/121; rollout 1,201/1,201. All five groups pass at both sizes.

## One decision in plain English

At 4:12 PM IST, Leena asks whether the Pune night-shift buses have been secured. The signed agreement is `xe0bab9171b00`; the effective signed Rider B is `xf193cf1f065f`. The current annual cost is ₹52,80,000. The latest eligible offer at that time is quote `xd45d4a1e193d`, delivered in supplier email `x644f190f879f`. Fleet plus mandatory Dispatch is ₹58,08,000 annually; mobilisation adds ₹1,20,000 once, making year one ₹59,28,000. The actual increase is ₹5,28,000 / 1,000 basis points. It exceeds the policy's 600 bps and ₹58,00,000 limits. Finance cleared the quote (`x31a1fa36f089`), but the policy-designated VP's latest sign-off is `hold` (`x89062471f7b3`). No qualifying HOLD receipt exists at 4:12 PM. Arjun remains owner; his due time has passed, but the supplier cut-off has not. Recommended next action: `request_hold`; keep the existing reminder.

A tempting but rejected record is the supplier's 8% claim: mandatory Dispatch must be added and the baseline must include the effective standby rider. Other rejected evidence includes the wrong-lot PN-N12-B message, a draft email, a bounced email and a delivered status email that does not start with the required HOLD text.

## Live change and idempotency

- 4:20 PM: the handoff is accepted and ownership changes.
- 4:26 PM: replacement quotation revision 3 becomes effective.
- 4:42 PM: the replacement quotation receives the necessary approvals.
- 4:47 PM: a valid HOLD reaches the booking desk from the then-owner.
- 4:48 PM: the task is `closed`; the live reminder is cancelled.
- Replaying the same delivered mail row leaves the entire output JSONL unchanged.

No external action is performed. The program prepares decisions and reminder states only.

## Performance measurements

Measured in the included Linux/Python 3.13 environment; rerun on the actual hackathon machine before presenting. The scan baseline filters the full source tables for every lookup. The indexed version groups records by organisation and room and sorts events by time.

| Size | Mode | Load/index (s) | Total run (s) | Warm p95 lookup (ms) | Peak RSS (MiB) |
|---:|---|---:|---:|---:|---:|
| 1,000 | Scan baseline | 0.0112 | 0.0543 | 0.6871 | 97.0 |
| 1,000 | Indexed entry | 0.0283 | 0.0537 | 0.4219 | 97.0 |
| 10,000 | Scan baseline | 0.1252 | 1.8479 | 2.3365 | 123.0 |
| 10,000 | Indexed entry | 0.3280 | 0.5981 | 0.4143 | 123.6 |

Warm p95 uses five passes after a warm-up and the guide's `ceil(0.95 × sample count)` rule. The indexed approach spends more on initial indexing but reduces rollout p95 by about 5.6x and total time by about 3.1x in this environment. Peak RSS is measured for the process, not estimated from input file size.

## Trade-off and remaining human judgement

The approach intentionally prefers deterministic rules and evidence citations over an LLM-generated decision. It is fast, cheap and auditable, but unusual contract language outside the documented schema would need a parser update or human review. Capacity reservation and price approval remain separate, and the software never sends or signs anything.
