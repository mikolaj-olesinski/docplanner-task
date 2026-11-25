# Docplanner take-home · Real estate listings

A starter repository for the real estate listings exercise. The prototype will import roughly 100 real marketplace offers, normalize and store them in MySQL, and make them searchable through a web UI.

The current foundation includes an ASP.NET Core API with a liveness endpoint, project skills for Codex and Claude Code, and a GitHub Actions workflow.

## Run locally

Install the .NET SDK selected by `global.json`. From the repository root, start the API.

```sh
dotnet run --project src/Docplanner.Listings.Api -- --urls http://localhost:5080
```

Open [the health endpoint](http://localhost:5080/health) or run `curl --fail http://localhost:5080/health`.

## Repository

- `src/Docplanner.Listings.Api/` contains the ASP.NET Core entry point.
- [AGENTS.md](AGENTS.md) lists the local verification commands and shared workflow.
- [docs/skills.md](docs/skills.md) records the installed agent skills and upstream versions.
- [GitHub Actions](.github/workflows/ci.yml) checks C# formatting and builds on pull requests and pushes to `main`. Builds on `main` also publish a downloadable API artifact.
