# Routine catalog

Luna runs on the order of **45 scheduled routines**, plus webhook-triggered jobs. The table below is an **example catalog**: names and cadences are generic. It is not a dump of production cron lines, webhook paths, or account-specific thresholds.

Times are illustrative. A real deployment should pin a timezone in the scheduler, not in this document.

## How to read a routine

| Field | Meaning |
|---|---|
| Cadence | How often it is allowed to run |
| Owner | Who executes it |
| Writes | What it is allowed to change |
| Human gate | Whether a person must approve the outcome |

Read-only routines may notify. They still do not send external mail or move money.

## Orchestration and memory

| Routine | Cadence | Owner | What it does | Human gate |
|---|---|---|---|---|
| Morning briefing | Daily | Luna | Summarize calendar, overnight alerts, and open `ORD-XXX` items | No |
| Evening close | Daily | Luna | Note unfinished work and tomorrow's first commitments | No |
| GBrain consult check | On session start and before project answers | All agents | Search shared memory before answering | No |
| Decision write-back | After a decision | Acting agent | Append the decision, date, and reason to the subject page | No |
| Duet pending-order review | Several times daily, or on human ask | Duet | Execute pending orders; mark `done` or `blocked` | Yes, if the order would send, buy, or transfer |
| Duet result webhook | On order completion | n8n bridge | Notify Luna that a delivery is ready | No |
| Teammate standup | Daily | Luna | Ask each specialist only about its own job | No |
| Weekly goals review | Weekly | Goals compass, via Luna | Compare the plan with the calendar and open loops | No |
| Bot-design review | Weekly | Bot-designer bot | Propose prompt or boundary changes; Luna does not apply them silently | Yes, to change a live bot |

## Personal finance

| Routine | Cadence | Owner | What it does | Human gate |
|---|---|---|---|---|
| Broker OAuth refresh | Several times daily | n8n | Refresh read-only broker tokens in the vault | No |
| Positions export | Daily | n8n | Export positions into the private pipeline | No |
| Statement ingest | Twice daily, and on new statement mail | Luna | Parse emailed statements into the normalized schema | No |
| Notion ledger pull | Twice daily | Luna | Read expenses and income rows | No |
| JSON snapshot | Twice daily | Luna | Write the normalized finance snapshot | No |
| Dashboard publish | After each snapshot | Luna | Update the private dashboard | No |
| Line-by-line audit | After each snapshot | Luna | Compare snapshot lines with sources; list mismatches | Yes, to correct a source |
| Freshness check | After each snapshot, plus a midday pass | Luna | Flag a source that missed its expected window | No |
| Month-end pack | Monthly | Luna | Assemble a private close pack for the human | Yes, before any external share |

The dashboard URL, sheet IDs, and mailbox folders are deployment secrets. They do not belong in this catalog.

## Markets

| Routine | Cadence | Owner | What it does | Human gate |
|---|---|---|---|---|
| Price-alert scan | During market hours, every 15–30 minutes | Markets analyst, via Luna | Compare watched names with alert levels | No |
| Alert digest | Daily after the close | Luna | Bundle triggered alerts | No |
| Undervalued-stock radar | Daily | Markets analyst | Rank candidates for human review | Yes, before any trade |
| Watchlist hygiene | Weekly | Markets analyst | Drop stale alerts the human already resolved | Yes, to remove a name |

Alerts notify the human. They do not place orders.

## Planning and calendar

| Routine | Cadence | Owner | What it does | Human gate |
|---|---|---|---|---|
| Sheet to calendar | Several times daily | Luna | Create or update calendar events from the planning sheet | No |
| Calendar to sheet | Several times daily | Luna | Write accepted calendar changes back to the sheet | No |
| Conflict scan | Daily | Luna | Flag overlapping commitments | No |
| Week-ahead preview | Weekly | Goals compass | Show the coming week's load | No |

Sync preserves human edits. A conflict is reported, not auto-resolved by deleting an event.

## Research and paper trading

| Routine | Cadence | Owner | What it does | Human gate |
|---|---|---|---|---|
| Idea intake | Weekly | AI-income project bot | Score new agent-run business ideas against a fixed rubric | Yes, to start a build |
| Paper-trading collect | Every 30 minutes | Luna's computer | Run `recolector.py` against public DMarket and Waxpeer APIs | No |
| Paper-trading analysis | Daily | Luna's computer | Run `analizar.py` and file the report | No |
| Paper-trading verdict | At the end of the trial window | AI-income project bot, via Luna | Summarize whether the paper edge survived fees and the 7-day hold | Yes, before any live capital |
| Second opinion | On demand | Claude Code `claude -p` | Critique a memo or a local analysis | No |

The paper-trading collector uses no API keys and no Steam automation. See [examples/cs2-paper-trading](../examples/cs2-paper-trading/).

## Personal specialists

| Routine | Cadence | Owner | What it does | Human gate |
|---|---|---|---|---|
| Health reminder | Daily | Health assistant | Surface habits and upcoming appointments | No |
| Appointment prep | Day before a visit | Health assistant | Checklist of questions and documents | No |
| Japanese practice | Several times weekly | Japanese tutor | Short conversation drill | No |
| Tour monitor | Daily | Tour monitor | Check tour dates and ticket windows | Yes, to buy tickets |
| Inbox triage draft | Twice daily | Luna | Label and draft; do not send | Yes, to send |
| Drive and Notion filing | Daily | Luna | File new notes onto existing subject pages | No |

## Webhook-triggered jobs

These start from an event, not a clock.

| Trigger | Owner | What it does | Human gate |
|---|---|---|---|
| Duet delivery webhook | n8n → Luna | Luna reads the `ORD-XXX` result and updates the human | No |
| New statement email | Mail → Luna | Start statement ingest for that message | No |
| Broker export finished | n8n → Luna | Start snapshot + audit | No |
| Calendar change | Calendar → Luna | Run the reverse sync | No |
| Human chat | Human → Luna | Ad-hoc work; may fan out to a specialist | Depends on the ask |

Webhook URLs look like `https://<your-n8n-instance>/webhook/<your-webhook-id>`. Do not commit the real values.

## What is intentionally missing

- Exact production cron expressions and routine count by name.
- Alert price levels, position sizes, and account identifiers.
- Dashboard, Drive, Sheets, and Notion IDs.
- Any routine that places a trade, sends mail, or buys a ticket without a human.

If a new routine needs one of those actions, it is designed as **prepare + ask**, not **act**.
