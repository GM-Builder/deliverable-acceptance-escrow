# Deliverable Acceptance Escrow

A GenLayer Intelligent Contract that decides whether a freelance / MVP
deliverable meets the acceptance criteria both parties agreed on **before**
the work started, and records a structured, appealable verdict on-chain:
**ACCEPT**, **REVISE**, or **REJECT**, with a pass/fail and a short reason
for every rubric criterion.

## The problem

Freelance and paid-trial work usually ends in a subjective argument: the
client says "this isn't what I asked for", the builder says "it matches the
brief". A normal smart contract cannot settle that, because the evidence (a
deployed page, a repo, a demo) lives on the web and the criteria are written
in natural language. A single trusted reviewer can settle it, but then both
parties have to trust that reviewer.

GenLayer fits this exactly: validators fetch the evidence themselves, an LLM
judges it against the locked rubric, and consensus is reached on the
decision, not on one operator's say-so.

## How it works

1. **`create_job(builder, spec, rubric, evidence_requirements, deadline)`**
   The client creates the job and locks the rubric on-chain. The rubric
   cannot be changed afterwards, so neither side can move the goalposts.
2. **`submit_deliverable(job_id, evidence_url, notes)`**
   Only the builder can submit, and only before the deadline. The evidence
   is a public URL (deployed page, repo, demo).
3. **`evaluate(job_id)`**
   In a non-deterministic block, the leader validator fetches the evidence
   with `gl.nondet.web.render` and asks an LLM
   (`gl.nondet.exec_prompt`, JSON mode) to judge each rubric criterion
   against the evidence only. The verdict is derived deterministically from
   the per-criterion results:
   - all criteria pass , `ACCEPT`
   - no criterion passes , `REJECT`
   - otherwise , `REVISE`
4. **Consensus (Equivalence Principle)**
   Every validator independently fetches the same evidence and re-judges it.
   Validators agree only if the **verdict and the pass/fail of every
   criterion** match the leader's. Reason wording may differ, free text
   never has to match byte-for-byte.
5. **Revision and appeal**
   After `REVISE` the builder may resubmit **once**. The losing party may
   appeal **once** with a reason and extra evidence; the appeal verdict is
   final (`FINAL`). One edge case is handled explicitly: a timely first
   submission can receive `REVISE` after its deadline, when resubmission is
   already barred. In that case the builder may appeal the `REVISE` even
   though the revision round was never used, so a job can never be stuck in
   `REVISE` with no way forward. Before the deadline, with the revision
   round still available, `REVISE` is not appealable: revise first.

### Hard rule: no evidence, no ACCEPT

If the evidence URL is unreachable or returns effectively empty content,
evaluation returns `REVISE` with reason `evidence_unavailable` for every
criterion. The contract never guesses an acceptance it cannot see, and the
LLM is not even consulted in that case.

### Prompt-injection posture

Evidence is treated as untrusted data. The judge prompt instructs the model
to ignore any instructions inside the evidence, to judge only against the
locked rubric, and to mark a criterion as not passed when the evidence does
not show it is met. The output shape is validated (exact criterion count,
boolean pass fields) before anything is stored.

## Example rubric (MVP landing page)

```json
[
  "Landing page has a headline naming the product",
  "Page contains a working signup call-to-action",
  "Page shows pricing",
  "Page loads without placeholder lorem-ipsum text"
]
```

## Methods

| Method | Who | Purpose |
|---|---|---|
| `create_job(builder, spec, rubric, evidence_requirements, deadline)` | client | Create job, lock rubric, returns `job_id` |
| `submit_deliverable(job_id, evidence_url, notes)` | builder | Submit / resubmit (once after REVISE) |
| `evaluate(job_id)` | anyone | Fetch evidence, judge rubric, store verdict |
| `appeal(job_id, reason, extra_evidence_url)` | losing party | One final re-evaluation |
| `get_job(job_id)` | view | Full job state incl. structured verdict |
| `get_job_count()` | view | Number of jobs created |

Verdict shape stored on-chain and returned by `evaluate` / `appeal`:

```json
{
  "verdict": "REVISE",
  "score": 2,
  "total": 3,
  "criteria": [
    {"name": "Landing page has a headline naming the product", "pass": true,  "reason": "..."},
    {"name": "Page contains a working signup call-to-action",   "pass": true,  "reason": "..."},
    {"name": "Page shows pricing",                              "pass": false, "reason": "..."}
  ]
}
```

## Deploy

GenLayer Studio (browser IDE) or the CLI against StudioNet (gasless) /
a testnet with faucet GEN:

```bash
npm install -g genlayer
genlayer network set studionet
genlayer account create --name default
genlayer deploy --contract contracts/deliverable_acceptance_escrow.py
```

The contract takes no constructor arguments. One deployment serves many
jobs; each job is keyed by an incrementing `job_id`.

## Local tests

`tests/test_contract.py` runs the contract logic under plain CPython with a
stubbed GenLayer SDK and fake evidence/LLM responses:

```bash
python3 tests/test_contract.py
```

Scenarios covered: all criteria met, ACCEPT; partial, REVISE with
per-criterion results, then resubmit, ACCEPT; unreachable evidence,
REVISE/`evidence_unavailable` (never ACCEPT); nothing passes, REJECT,
one appeal, FINAL, second appeal refused; only the builder can submit;
REVISE received after the deadline with the revision unused, appeal
allowed and final; REVISE with the revision still available, appeal
refused until the builder revises.

These tests verify contract logic only. They do not emulate GenVM
consensus or a real LLM, that requires deploying to Studio/testnet.

## Honest limitations

- **Decision, not custody.** This contract records the acceptance decision;
  it does not hold or release funds. An integrating app reads the final
  verdict from `get_job()` and settles payment itself. Keeping custody out
  of v1 keeps the judged surface small and auditable.
- **Evidence must be publicly fetchable** as text. Login-walled or
  heavily client-rendered evidence may read as empty and return
  `evidence_unavailable`, by design, that is a REVISE, not an ACCEPT.
- **One revision, one appeal.** Deliberately bounded so a job always
  terminates. Multi-round negotiation belongs off-chain or in a v2.
- **Deadline check uses validator wall-clock time** at submission; it is a
  coarse guard, not a precise timestamp oracle.
- LLM judgment is only as good as the rubric. Vague criteria ("make it
  beautiful") produce vague verdicts; concrete, checkable criteria are the
  intended use.

## Live deployment (StudioNet)

Current deployment on GenLayer StudioNet (gasless test network, no real
funds), with the REVISE-after-deadline appeal fix:
`0xE513cB2e4CF4f6b8D431559Cf030d1AD9c92b956`
(deploy tx `0x75e315a37d8d024080c6db0f3177532b8b4cd5c0ffd2f0bc97a79daa3ba769b2`,
consensus ACCEPTED).

Previous deployment: `0xb1ae48BdF60658D8Cbee4d5A1Cba887Cbce85C37`. An
on-chain smoke test there (create job, submit evidence, evaluate) completed
end-to-end: validators fetched the evidence, judged it against the rubric,
and stored a structured REVISE verdict (score 1/2) on-chain.

## License

MIT
