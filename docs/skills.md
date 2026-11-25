# Project skills

The canonical copies live in `.agents/skills/` for Codex. Claude Code uses relative directory links under `.claude/skills/`. Each upstream skill folder is pinned to the commit linked below and includes its license.

| Skill | Use it for | Source |
| --- | --- | --- |
| `ponytail` | Scoping changes and choosing simple implementations | [Author's upstream](https://github.com/DietrichGebert/ponytail/tree/ebd8654c2c627f721eb8f9c0d1bd4090a29f9e10/skills/ponytail) |
| `dotnet-webapi` | ASP.NET Core endpoints and API conventions | [.NET team](https://github.com/dotnet/skills/tree/a273ceb823340c260b796ef49113b399430472a9/plugins/dotnet-aspnetcore/skills/dotnet-webapi) |
| `frontend-design` | Designing the listings and detail screens | [Anthropic](https://github.com/anthropics/skills/tree/e4bb5d960d87126ff3b3a8af1a104b7db67560ba/skills/frontend-design) |
| `playwright-cli` | Exercising the working application in a browser | [Microsoft Playwright](https://github.com/microsoft/playwright/tree/81f985211281bf435a112eaf6532293d3c7523fb/packages/playwright-core/src/tools/skills/playwright-cli) |
| `listing-ingestion` | Evaluating sources, normalizing offers, and checking repeat imports | [Project skill](../.agents/skills/listing-ingestion/SKILL.md) |

Ponytail is available on demand. In Claude Code, invoke `/ponytail` when you want that workflow applied. Playwright requires its CLI and a browser when you run it. See the linked upstream skill for setup.
