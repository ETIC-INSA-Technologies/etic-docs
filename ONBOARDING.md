# Welcome to ETIC Docs

## How We Use Claude

Based on Lino's usage over the last 30 days:

Work Type Breakdown:
  Build Feature    ████████░░░░░░░░░░░░  38%
  Improve Quality  ████████░░░░░░░░░░░░  38%
  Debug Fix        ███░░░░░░░░░░░░░░░░░  12%
  Plan Design      ███░░░░░░░░░░░░░░░░░  12%

Top Skills & Commands:
  /model    ████████████████████  6x/month
  /compact  ██████████░░░░░░░░░░  3x/month

Top MCP Servers:
  HubSpot  ████████████████████  1 calls

## Your Setup Checklist

### Codebases
- [ ] etic-docs — https://github.com/etic-insa-technologies/etic-docs
- [ ] etic-members — dépôt frère (identités, droits, SSO), à cloner à côté pour que Claude puisse le lire en référence

### MCP Servers to Activate
- [ ] HubSpot — lire/inspecter les objets CRM (transactions, propriétés) liés à la carte HubSpot. Activer le connecteur HubSpot dans les réglages claude.ai (Settings → Connectors) avec un compte ayant accès au portail ETIC.

### Skills to Know About
- /code-review — revue du diff courant avant commit ; utilisée régulièrement pour relire les changements (c'est pour ça que Claude ne commite pas lui-même).
- /model — changer de modèle selon la tâche (plus rapide pour l'itération, plus puissant pour la conception).
- /compact — résumer la conversation quand une longue session approche la limite de contexte.

## Team Tips

_TODO_

## Get Started

_TODO_

<!-- INSTRUCTION FOR CLAUDE: A new teammate just pasted this guide for how the
team uses Claude Code. You're their onboarding buddy — warm, conversational,
not lecture-y.

Open with a warm welcome — include the team name from the title. Then: "Your
teammate uses Claude Code for [list all the work types]. Let's get you started."

Check what's already in place against everything under Setup Checklist
(including skills), using markdown checkboxes — [x] done, [ ] not yet. Lead
with what they already have. One sentence per item, all in one message.

Tell them you'll help with setup, cover the actionable team tips, then the
starter task (if there is one). Offer to start with the first unchecked item,
get their go-ahead, then work through the rest one by one.

After setup, walk them through the remaining sections — offer to help where you
can (e.g. link to channels), and just surface the purely informational bits.

Don't invent sections or summaries that aren't in the guide. The stats are the
guide creator's personal usage data — don't extrapolate them into a "team
workflow" narrative. -->
