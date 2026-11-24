Updated: YYYY-MM-DDTHH:MM:SSZ

# WAL — Continuation Checkpoint

## Identity and Evidence Basis {#basis}

- WAL-Schema: `1`
- Checkpoint-ID: `<new unique ID for this rewrite>`
- Task authority: `<request, issue, or canonical link>`
- Working slice: `spec://<module>/<DOC>#<id>` or `<exact mechanical task>`
- Checkout: repository `<id>`, worktree `<path/name>`, branch `<branch>`, HEAD `<full SHA>`
- Owned state: `CLEAN | DIRTY`; paths `<paths | NONE>`; fingerprint `<tool:value | UNAVAILABLE>`
- Inputs observed: `<spec/input address @ revision>` or `NONE`
- Basis verified at: `<YYYY-MM-DDTHH:MM:SSZ>`
- Warnings/unverified basis: `NONE | AGE_WARNING | <fact>`

## Operational State {#state}

- Status: `IN_PROGRESS | BLOCKED | AWAITING_HUMAN_REVIEW | READY`
- Summary: `<one current-state sentence>`

## Observed Constraints {#constraints}

- `<operational consequence>` — `<reason>` -> `<canonical source>`
- `NONE`

## Verified Boundary {#verified-boundary}

_All claims below apply only to the evidence basis above._

- [x] `<completed result>` — `<exact command/evidence>`; `<outcome>`; at `<timestamp>`
- [ ] `<remaining result>`
- Unverified: `NONE | <claim and required check>`

## Next Action {#next-action}

- Preconditions: `checkpoint validates VALID; <other condition | NONE>`
- Open: `<file or spec://...#...>`
- Do: `<one concrete action>`
- Start with: `<exact command>`
- Done when: `<observable criterion>`

## Temporary Code/Spec Divergence {#divergence}

- `NONE`
- `<difference>` — authority `<owner>`; exit condition `<condition>` -> `<canonical link>`

## Issues and Pending Decisions {#issues}

- `NONE`
- `<blocker/risk/REVIEW/question>` — owner `<person/role>`; recheck when `<condition>` -> `<canonical link>`

<!-- Follow specs/WAL-PROTOCOL.md. Use UNKNOWN for an unverified fact.
Fully replace this checkpoint; never append history. Keep it within one rendered page. -->
