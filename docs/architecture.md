# Architecture

This document describes the agent team at the component level. It is safe to publish: no instance URLs, tokens, account identifiers, or personal balances.

## Overview

The human talks to Luna. Luna runs on a Grok Bot computer with a Linux environment, a connector set, and a mix of scheduled and webhook-triggered routines. Specialist Grok Bot teammates each own one job. Luna can message them; they do not replace her as the operator of pipelines.

Two Claude surfaces sit beside the Grok Bot team:

- **Claude Code CLI**, invoked headless as `claude -p` on Luna's computer, for a second opinion or a deeper analysis pass.
- **Duet**, Claude in another app, which does not share Luna's process. Luna writes orders to a GBrain page. Duet executes pending `ORD-XXX` items and writes results back. An n8n webhook bridge lets Duet message Luna in real time when a result is ready.

GBrain is the shared long-term memory. n8n cloud holds workflows that should not live inside a chat turn: broker OAuth refresh, a daily positions export, and webhook bridges.

```mermaid
flowchart TB
  Human["Human"] --> Luna["Luna"]
  Luna --> Specialists["Specialist bots"]
  Luna --> ClaudeCLI["Claude Code CLI"]
  Luna --> GBrain["GBrain"]
  Luna --> N8N["n8n"]
  Luna --> Sources["Mail, Drive, Notion, GitHub, X"]
  Luna --> Dashboard["Private dashboard"]
  Duet["Duet"] --> GBrain
  Duet --> N8N
  N8N --> Brokers["Broker APIs"]
```

n8n also notifies Luna when a Duet delivery or a broker export finishes. That return path is omitted from the diagram so the chart stays readable.

## Luna

Luna is the orchestrator.

| Concern | Behavior |
|---|---|
| Runtime | Grok Bot agent with its own Linux computer |
| Connectors | Gmail, Outlook, Google Drive, Google Sheets, Google Calendar, Notion, GitHub, Interactive Brokers, a Colombian broker MCP, n8n, GBrain, X |
| Triggers | Human chat, about 45 scheduled routines, webhook-triggered jobs |
| Authority | Can read connected sources, write working files, message teammates, and open drafts. Cannot send external messages, purchase, or move money without human approval |
| Escalation | Ambiguous finance, health, or irreversible actions go to the human |

Luna's computer is where local scripts run: collectors, normalizers, audit jobs, and `claude -p`. Connector credentials stay in the Grok Bot / n8n vaults, not in the working tree.

## Specialist teammates

Each specialist is a Grok Bot teammate with one job. Luna routes work; specialists return a result Luna can audit.

| Teammate | Mandate | Out of scope |
|---|---|---|
| Financial-independence planner | Scenario thinking on savings rate, runway, and allocation questions | Placing trades; quoting live balances in public channels |
| AI-income project bot | Find and validate businesses that agents could run | Spending money or contacting customers |
| Weekly goals compass | Compare the week's plan with what actually happened | Rewriting the human's goals unasked |
| Health assistant | Reminders, appointment prep, habit follow-up | Diagnosis or emergency advice as a substitute for a clinician |
| Japanese conversation tutor | Conversation practice and review | Unrelated research |
| Favorite-band tour monitor | Tour dates, cities, and ticket windows | Buying tickets |
| Markets analyst | Price alerts, context, undervalued-stock radar | Order entry |
| Bot-designer bot | Propose teammate jobs, prompts, and boundaries | Silently changing production bots |

The health assistant is a personal organizer, not a medical device. The markets analyst and finance planner consume read-only extracts. Ticket and trade execution stay with the human.

## Claude Code on Luna's computer

Luna shells out to Claude Code in print mode:

```bash
claude -p "<task and constraints>"
```

Typical uses: a second reading of a research memo, a deeper pass over a local dataset Luna already exported, or a critique of a plan before it goes to the human. The CLI run is headless. It does not get a standing mailbox, and it does not receive secrets in the prompt.

## Duet order protocol

Duet and Luna coordinate through one GBrain page, not through pasted chat logs.

1. Luna appends an order under pending work with an ID (`ORD-001`, `ORD-002`, …), timestamp, objective, context, and delivery criteria.
2. Duet, on a human request or a scheduled review, reads pending orders, executes them, and marks each `done` or `blocked`.
3. Duet appends the result under deliveries, using the same `ORD-XXX` ID. History is not overwritten.
4. After Luna has delivered the result to the human, she moves the closed order to history.
5. An order on this page never authorizes external email, data deletion, money movement, or disclosure of secrets. Those still need direct human confirmation.

The n8n webhook bridge is the real-time return path: Duet can notify Luna that an order finished without waiting for the next scheduled poll.

Placeholder shape of the bridge, not a live URL:

```text
POST https://<your-n8n-instance>/webhook/<your-webhook-id>
```

## GBrain shared memory

GBrain is the memory all connected AIs are expected to use.

Standing rules:

- Consult GBrain before answering about ongoing projects, plans, or prior decisions.
- After a decision, write it back to the existing subject page, with date and reason.
- Distinguish a human decision from an agent's suggestion the human has not approved.
- Do not store tokens, keys, or passwords.
- Do not copy raw financial amounts into memory pages that other agents might echo.

Memory is a coordination tool. It is not a substitute for the source systems (broker, Notion ledger, mailbox).

## n8n cloud

n8n runs the glue that should be boring and repeatable:

| Workflow class | Role |
|---|---|
| Broker OAuth refresh | Keep read-only broker access alive without putting refresh tokens in chat |
| Daily positions export | Pull positions into the finance pipeline on a schedule |
| Webhook bridges | Let Duet or another agent notify Luna; let external events start a routine |

Workflows are configured with placeholders in any public note:

```text
N8N instance: https://<your-n8n-instance>
Webhook path: /webhook/<your-webhook-id>
```

## Workload: personal-finance pipeline

```mermaid
flowchart TB
  Brokers["Broker positions<br/>read-only"] --> Norm["Normalize to JSON"]
  Notion["Notion expenses and income"] --> Norm
  Mail["Emailed statements"] --> Norm
  Norm --> Store["Twice-daily JSON snapshot"]
  Store --> Dash["Private Vercel dashboard"]
  Store --> Audit["Line-by-line audit routine"]
  Store --> Fresh["Freshness checks"]
  Audit --> Human["Human review if mismatch"]
  Fresh --> Human
```

Properties:

- Ingest is read-only against brokers and mailboxes.
- Normalization produces a private JSON snapshot twice a day.
- The dashboard is private. This repository does not link to it.
- The audit routine compares line items against sources. A green ingest with a stale statement is a failure.
- Freshness checks flag a source that did not update inside its expected window.

## Workload: market monitors

Two monitors run on schedules:

- **Price alerts** for names the human is watching. An alert is a notification, not an order.
- **Undervalued-stock radar** that ranks candidates for human review.

Both read quotes and, where needed, read-only positions. Neither has trade authority.

## Workload: planning sheet and calendar

A planning sheet and Google Calendar are kept in sync so the weekly goals compass and Luna see the same week. Sync preserves human edits; it does not invent commitments.

## Workload: CS2 paper trading

A research experiment, not a business result. Scripts in [`examples/cs2-paper-trading`](../examples/cs2-paper-trading/) collect public DMarket and Waxpeer prices and score hypothetical spreads after seller fees. No Steam login, no inventory, no orders.

## Trust boundaries

| Boundary | Rule |
|---|---|
| Human vs agents | Sends, purchases, and money moves need explicit human approval |
| Agents vs brokers | Read positions and quotes; do not trade |
| Agents vs mail | Read and draft as configured; do not send without approval |
| Chat vs vault | Secrets stay in connector and n8n vaults |
| Public repo vs private ops | This repo describes architecture; live IDs and URLs stay private |
| Paper vs live markets | The CS2 example is simulation only |

## Failure handling

- A collector or ingest error is logged and retried on the next slot. It is not papered over with yesterday's numbers presented as today's.
- If one source fails, other sources still run. The audit reports the gap.
- Rate limits are respected. Block pages are not bypassed.
- If Duet cannot finish an order, the order is marked `blocked` with the missing input, not silently dropped.
