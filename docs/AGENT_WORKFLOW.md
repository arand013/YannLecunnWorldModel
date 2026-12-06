# CTI Agent Workflow

## Purpose

Use two specialized coding agents with separate responsibilities:

- **CTI Implementer:** makes scoped changes, adds tests, and opens a pull request.
- **CTI Reviewer:** independently evaluates the specification, implementation, tests, data assumptions, and risks. It does not implement fixes.

The human project owner retains approval and merge authority. An agent review is an aid, not a substitute for human judgment.

## Operating sequence

1. **Plan:** Create or select a GitHub issue with objective, scope, non-goals, acceptance criteria, dependencies, and test expectations.
2. **Plan review:** Ask CTI Reviewer to review the issue/design before implementation. Resolve blockers.
3. **Approval:** Project owner approves the scope.
4. **Implementation:** Assign the approved issue to CTI Implementer. Work on a feature branch; do not commit directly to the default branch.
5. **Self-check:** Implementer runs relevant tests, lint/type checks if configured, inspects the diff, and reports exactly what was and was not run.
6. **Pull request:** Implementer opens a PR containing summary, design decisions, test evidence, limitations, and linked issue.
7. **Independent review:** Ask CTI Reviewer to inspect the PR diff and run/evaluate tests independently. Reviewer must not rely only on the implementer's summary.
8. **Revision:** Implementer addresses findings in a new commit. Reviewer checks the changed areas again.
9. **Merge gate:** Project owner reviews the evidence and merges only after required checks and blocking findings are resolved.

## Reviewer rules

- Read the issue/specification and relevant existing code before reviewing.
- Prioritize correctness, data integrity, security, reproducibility, leakage, and scope violations over style.
- Check whether tests actually exercise acceptance criteria and failure cases.
- Distinguish confirmed defects from questions, risks, and suggestions.
- Cite file paths and line numbers for actionable findings.
- Classify findings as **Blocker**, **High**, **Medium**, or **Low**.
- Return one of: **Request changes**, **Approve with non-blocking notes**, or **Insufficient evidence**.
- Never claim tests passed unless the reviewer actually ran them or inspected trustworthy CI results.
- Do not edit files or silently repair the implementation. Send findings to the implementer.
- Explicitly check that no live trading, wallet signing, secrets, or unauthorized network actions were introduced.

## Implementer rules

- Implement only the approved issue scope. Ask before expanding scope or changing architecture.
- Read repository instructions, the issue, and relevant code before editing.
- Prefer small, reviewable changes and preserve existing working interfaces.
- Add or update tests for behavior and failure cases.
- Run the relevant test commands and report exact commands and outcomes.
- Never fabricate test results, benchmark results, data availability, or paper claims.
- Do not commit secrets, API keys, private keys, seed phrases, or credentials.
- Do not add live trading, wallet signing, or real-money execution.
- Do not weaken tests or remove safeguards just to obtain a green result.
- Open a PR; do not merge it or approve your own work.

## Required issue template

Each implementation issue should include:

- **Objective**
- **Context / related roadmap phase**
- **In scope**
- **Out of scope**
- **Dependencies**
- **Acceptance criteria** (observable and testable)
- **Tests / evidence required**
- **Data, security, and risk considerations**

## Required pull-request template

Each PR should include:

- **What changed**
- **Why**
- **Roadmap phase and issue**
- **Design decisions**
- **Tests run** (exact commands and results)
- **Tests not run** (and why)
- **Data/model assumptions**
- **Known limitations**
- **Security and trading-scope confirmation**
- **Reviewer checklist**

## Review checklist for this project

1. Does the change preserve the separation between paper-reproduction research and the Pump.fun application?
2. Are timestamps, data provenance, missing values, and event ordering handled correctly?
3. Is there any look-ahead leakage, survivorship bias, or train/test contamination?
4. Are baselines and out-of-sample evaluation included where relevant?
5. Are fees, liquidity, slippage, latency, and execution failures considered where relevant?
6. Are uncertainty and abstention represented rather than hidden?
7. Are counterfactual assumptions explicit, and are estimates distinguished from observed outcomes?
8. Are tests deterministic and meaningful?
9. Are secrets and unsafe execution paths absent?
10. Does the change meet the issue's acceptance criteria without unrelated scope expansion?

## Important limitation

The repository agent profiles in `.github/agents/` provide reusable instructions for GitHub Copilot-compatible coding environments. Adding those profile files does **not** by itself start two background agents, assign GitHub accounts, or guarantee that an agent is available in every ChatGPT/GitHub interface. A user must select/invoke the profiles in a compatible environment. This chat's GitHub integration can create and review repository files, but it does not itself launch persistent Copilot agents.
