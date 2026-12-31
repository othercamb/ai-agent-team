# Personal AI agent team

One person, a team of AI agents, and real recurring work: finance data pipelines, market monitors, calendar sync, research loops, and a paper-trading experiment.

This repository is a public architecture write-up for [xAI's Grok for Builders](https://grok.com/builders) program. It describes how the setup is wired. It does not publish account data, credentials, dashboards, or live results.

## Pitch

Most "agent" demos stop at a chat window. This setup treats agents as staff:

- **Luna**, a Grok Bot orchestrator, has her own Linux computer, connectors, and a schedule of about 45 routines plus webhook-triggered jobs.
- Specialist Grok Bot teammates each own one job. Luna can message them.
- Claude Code runs headless on Luna's computer for second opinions. A second Claude surface, **Duet**, takes written orders from a shared-memory page and can call Luna back through an n8n webhook.
- **GBrain** is the shared long-term memory. The standing rule is consult before answering, write decisions back.
- Humans still approve anything that sends a message, spends money, or moves funds. Financial sources are read-only.

The point is operational reliability: stale data gets flagged, audits run on a schedule, and secrets stay in connector vaults.

## Architecture

```mermaid
flowchart TB
  Human["Human operator"] --> Luna["Luna orchestrator"]
  Luna --> Specialists["Specialist teammates"]
  Luna --> CLI["Claude Code CLI"]
  Luna --> Memory["GBrain shared memory"]
  Luna --> N8N["n8n cloud workflows"]
  Luna --> Sources["Connected sources"]
  Luna --> Work["Workloads"]
  Specialists --> Memory
  Duet["Duet"] --> Memory
  Duet --> N8N
  N8N --> Brokers["Broker APIs"]
```

Connected sources are Gmail, Outlook, Drive, Sheets, Calendar, Notion, GitHub, Interactive Brokers, a Colombian broker MCP, and X. Workloads are the private dashboard, market monitors, calendar sync, and the CS2 paper-trading experiment. Duet writes results to GBrain and can notify Luna through an n8n webhook.

More detail: [docs/architecture.md](docs/architecture.md). Routine catalog: [docs/routines.md](docs/routines.md).

## The team

| Agent | Job | Triggers | Tools |
|---|---|---|---|
| Luna | Orchestrate, run pipelines, audit, escalate to the human | Chat, ~45 schedules, webhooks | Own Linux computer; Gmail, Outlook, Drive, Sheets, Calendar, Notion, GitHub, Interactive Brokers, a Colombian broker MCP, n8n, GBrain, X |
| Financial-independence planner | Long-horizon savings and allocation questions | Luna messages; human chat | GBrain; read-only finance context Luna already prepared |
| AI-income project bot | Find and validate agent-run business ideas | Luna messages; research routines | GBrain, web research, paper experiments |
| Weekly goals compass | Keep the week's goals visible and honest | Weekly schedule; Luna messages | Calendar, planning sheet, GBrain |
| Health assistant | Habits, appointments, follow-ups | Chat; reminder routines | Calendar, GBrain |
| Japanese conversation tutor | Spoken practice and review | Chat; practice reminders | GBrain |
| Favorite-band tour monitor | Watch for tour dates and ticket windows | Schedule; Luna messages | Web, Calendar, GBrain |
| Markets analyst | Price context, alerts, undervalued-stock radar | Market-hours schedules; Luna messages | Broker reads, public quotes, GBrain |
| Bot-designer bot | Propose and refine teammate jobs and prompts | Luna messages | GBrain, existing bot specs |
| Claude Code (`claude -p`) | Headless second opinion and deep analysis | Luna invokes on her computer | Local files Luna chooses to share; no standing inbox |
| Duet | Execute written orders from the shared mailbox | Human ask, or a scheduled review of pending `ORD-XXX` items | GBrain order page; n8n webhook back to Luna |

Specialists do not own connectors for money movement. Luna gathers, specialists reason, the human decides.

## Design principles

1. **Single-job bots.** Each teammate has one mandate. Cross-cutting work goes through Luna.
2. **Human approval for sends, purchases, and money moves.** An order on the Duet mailbox is not authorization to email, buy, or transfer.
3. **Read-only on financial sources.** Brokers, statements, and ledgers are ingested. Trades and transfers stay with the human.
4. **Audit routines.** Pipelines are not trusted because they finished green. A separate routine checks line items, freshness, and missing sources.
5. **Secrets never in chat or files.** Tokens live in connector and workflow vaults. Docs and repos use placeholders such as `<your-n8n-instance>`.
6. **Shared memory.** Agents consult GBrain before answering about ongoing work, and they write decisions back with a date and a reason.

## Real workloads

These run today. This repo does not claim revenue, hit rates, or net-worth figures.

1. **Personal-finance pipeline.** Broker positions, Notion expenses and income, and emailed statements are normalized to JSON twice a day and shown on a private net-worth dashboard on Vercel. An automated line-by-line audit and data-freshness checks run after ingest.
2. **Market monitors.** Price alerts and an undervalued-stock radar. Alerts notify; they do not place orders.
3. **Planning sheet and Google Calendar sync.** The week's plan and the calendar stay aligned.
4. **CS2 skin arbitrage, paper only.** Public DMarket and Waxpeer APIs, no Steam automation. Code: [examples/cs2-paper-trading](examples/cs2-paper-trading/).

n8n cloud covers broker OAuth refresh, a daily positions export, and webhook bridges between agents.

## Lessons learned

- A finished workflow is not a correct workflow. Freshness checks and a line-by-line audit catch silent gaps that a success log misses.
- Shared memory only helps if every agent is required to read it first and to write decisions back. Optional memory becomes unused memory.
- Cross-app agents need a boring protocol: stable order IDs, append-only history, and a return path. Chat paste does not scale.
- Public APIs fail in ordinary ways: rate limits, HTML error pages, retired endpoints. Record the failure; do not scrape around it.
- Paper trading is the right first experiment for a market idea. Fees, trade holds, and fill risk erase most naive spreads.
- Single-job bots stay debuggable. A generalist with every connector becomes impossible to audit.
- The human approval gate is a feature. Speed is less valuable than not sending the wrong email or moving the wrong funds.

## What early model access would change

Early access to stronger Grok models would go into the same operating loop, not a new demo:

- Longer, more reliable tool-use on Luna's scheduled routines, especially multi-source finance ingest.
- Better second opinions: Luna already calls Claude Code; a stronger Grok pass would make disagreement cheaper to resolve.
- Tighter specialist handoffs, so a markets or planning question can bounce between teammates without losing the audit trail.
- Stronger evals for the routines that matter: did the audit catch a stale broker export, did the calendar sync preserve the human's edits, did a paper-trading report stay labeled as simulation.

No production trading, no unsupervised sends, and no claim that a new model would create income by itself.

## Repository map

| Path | Contents |
|---|---|
| [README.md](README.md) | This overview |
| [docs/architecture.md](docs/architecture.md) | Components, data flow, trust boundaries |
| [docs/routines.md](docs/routines.md) | Example routine catalog |
| [examples/cs2-paper-trading](examples/cs2-paper-trading/) | Standalone paper-trading scripts |
| [LICENSE](LICENSE) | MIT |

## Privacy

This repository is written to be public. It omits personal names, emails, account numbers, balances, employer details, instance URLs, webhook URLs, dashboard URLs, and document IDs. Replace placeholders in your own deployment; do not paste secrets into issues or pull requests.
