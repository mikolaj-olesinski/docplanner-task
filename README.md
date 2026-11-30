# Docplanner take-home · Real estate listings

A starter repository for the real estate listings exercise. The prototype will import roughly 100 real marketplace offers, normalize and store them in MySQL, and make them searchable through a web UI.

The import pipeline is in place: two Celery workers fetch about 50 Kraków flats each from Otodom and OLX through RabbitMQ, normalize them, and store them in MySQL, with Grafana dashboards for imports, data quality, and queues. The ASP.NET Core API serves the offers (search, filters, sorting, paging, details) and a liveness endpoint; see the [API guide](docs/api.md). The repository also includes project skills for Codex and Claude Code and a GitHub Actions workflow.

## Run locally

Install the .NET SDK selected by `global.json`. From the repository root, start the API.

```sh
dotnet run --project src/Docplanner.Listings.Api -- --urls http://localhost:5080
```

Open [the health endpoint](http://localhost:5080/health) or run `curl --fail http://localhost:5080/health`.

## Frontend

The listings UI (Vue 3, Vite, TypeScript) is in `frontend/`: search, filters, sorting and paging on the list page, a map of the matching offers, and a photo gallery with a location map on the offer page. The list state lives in the URL, so every search can be shared. Offers without photos show a placeholder. Signed-in users can publish and manage their own offers under **Moje oferty**. Existing databases need the [manual listings schema upgrade](docs/infrastructure.md#upgrade-an-existing-database-for-user-published-offers).

```sh
cd frontend
npm ci
npm run dev       # http://localhost:5173, proxies /api to http://localhost:5080 (override with API_URL)
npm test          # Playwright with a mocked API; needs `npx playwright install chromium` once
```

Compose also serves it: `docker compose up --build --detach --wait frontend` opens it at http://localhost:8080. nginx forwards `/api` to `API_UPSTREAM`, which defaults to an API running on the host at port 5080, because the API is not a Compose service yet. Screenshots in [docs/screenshots](docs/screenshots) come from the same mocked data (`npm run screenshots`).

## Import infrastructure

The local Compose stack runs one Celery worker per source with RabbitMQ, MySQL, Prometheus, Grafana, and a LiteLLM proxy for AI features.

```sh
cp .env.example .env
docker compose up --build --detach --wait
scripts/import.sh   # import both sources by hand, about 2 minutes
```

See [the infrastructure guide](docs/infrastructure.md) for the architecture, data model, tests, and dashboards, and [data sources](docs/data-sources.md) for why Otodom and OLX were chosen and how their data is used.

## Documentation

- [Architecture](docs/architecture.md): components, import flow, read flow, data rules.
- [Infrastructure](docs/infrastructure.md): queues, workers, database schema, photos, dashboards, LiteLLM, tests.
- [API](docs/api.md): endpoints, query parameters, contract rules.
- [AI chat](docs/chat.md): advisor and conversation modes, MCP tools, LangGraph agent, how answers are checked.
- [Frontend](docs/frontend.md): pages, URL state, run and tests.
- [Data sources](docs/data-sources.md): why Otodom and OLX, conditions of use.
- [Next steps](docs/roadmap.md): planned LLM extraction, map, keywords, and AI chat.

## Repository

- `src/Docplanner.Listings.Api/` contains the ASP.NET Core entry point.
- `frontend/` contains the Vue listings UI and its Playwright tests.
- `chat/` contains the MCP tool server, the LangGraph chat agent and their tests (see [AI chat](docs/chat.md)).
- [AGENTS.md](AGENTS.md) lists the local verification commands and shared workflow.
- [docs/data-sources.md](docs/data-sources.md) compares the candidate data sources and the reasoning behind the choice.
- [docs/skills.md](docs/skills.md) records the installed agent skills and upstream versions.
- [GitHub Actions](.github/workflows/ci.yml) checks C# formatting, builds a Release version, and smoke tests `/health` on pull requests and pushes to `main`.
- [deploy/Dockerfile](deploy/Dockerfile) packages the published API as a non-root ASP.NET Core container.

## Container delivery

On `main`, GitHub Actions uploads the verified API artifact. A separate job packages that artifact, smoke tests the container, and pushes the image to private GitHub Container Registry with `main` and `sha-<commit>` tags.

Sign in to `ghcr.io` with a GitHub personal access token that has `read:packages` and access to the package. Then pull and start the published image.

```sh
docker pull ghcr.io/mikolaj-olesinski/docplanner-task:main
docker run --rm -p 127.0.0.1:5080:8080 ghcr.io/mikolaj-olesinski/docplanner-task:main
```

To build an image from a checkout, publish the API and use the publish directory as the Docker build context.

```sh
publish_dir=$(mktemp -d)
dotnet publish src/Docplanner.Listings.Api --configuration Release --output "$publish_dir"
docker build --file - --tag docplanner-listings-api:local "$publish_dir" < deploy/Dockerfile
```
