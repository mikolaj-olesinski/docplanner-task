# Docplanner take-home · Real estate listings

A real estate listings prototype for apartments in Kraków. It combines offers from Otodom and OLX in one catalog and lets signed-in users manage their own listings.

## Take-home submission

**[Product reasoning (one-page PDF)](docs/product-reasoning.pdf)** explains the data choices, AI, success metric, and priorities. The two user journeys below work without a model provider.

### Run the demo

Install Docker with the Compose plugin and run these commands from the repository root.

```sh
cp -n .env.example .env
docker compose up --build --detach --wait
scripts/import.sh all --offline
```

Open [the app](http://localhost:8080) after the import finishes. The script prints two run IDs while the workers process the jobs. Check progress with `docker compose logs worker-otodom worker-olx`. The offline import loads four synthetic offers. The external links are fixture values, and the offline import skips photo downloads. The frontend check reaches the real API and database. After importing, [the listings endpoint](http://localhost:8080/api/listings?pageSize=1) should return a positive `totalItems`.

**Real-data demo snapshot, 30 November 2026.** The local sample contained 100 imported offers, 50 from each portal. Of those, 56 matched Kraków and 40–80 m². The live import command is `scripts/import.sh`. Results depend on the portal response and the available offers. See [data sources and conditions of use](docs/data-sources.md).

### Two user journeys

1. **Find an apartment.** Select Kraków under **Miasto** and enter 40 and 80 under **Powierzchnia (m²)**. Apply the filters with **Zastosuj**. Open a result to check its price, area, description, and gallery, then return to the filtered list.
2. **Shortlist and revisit.** Open an imported offer and select **Zapisz w ulubionych**. Open **Ulubione**, reload, and reopen the offer. Use **Zobacz ofertę w Otodom** or **Zobacz ofertę w OLX** to see where the buyer would continue. For the offline fixture, verify the source link on the detail page.

### Optional services

- Run `docker compose --profile monitoring up --build --detach --wait` for [Grafana and Prometheus](docs/infrastructure.md#dashboards).
- Configure the provider in `.env` and run `docker compose --profile ai up --build --detach --wait` for [enrichment and AI chat](docs/chat.md). Ordinary search, favorites, and publishing work with the default services.

If reusing a previous installation, [apply the MySQL migration](docs/infrastructure.md#upgrade-an-existing-database-for-user-published-offers) if needed and remove the old `API_UPSTREAM=http://host.docker.internal:5080` override to use the Compose API.

### Frontend development

Use the default Compose stack for the API, then run `npm ci` and `npm run dev` from `frontend/` to develop at [port 5173](http://localhost:5173). The [frontend guide](docs/frontend.md) covers tests and screenshots. The [infrastructure guide](docs/infrastructure.md) covers imports and the stack.

## Documentation

- [Architecture](docs/architecture.md): components, import flow, read flow, data rules.
- [Infrastructure](docs/infrastructure.md): queues, workers, database schema, photos, dashboards, LiteLLM, tests.
- [API](docs/api.md): endpoints, query parameters, contract rules.
- [AI chat](docs/chat.md): advisor and conversation modes, MCP tools, LangGraph agent, how answers are checked.
- [Frontend](docs/frontend.md): pages, URL state, run and tests.
- [Data sources](docs/data-sources.md): why Otodom and OLX, conditions of use.
- [Next steps](docs/roadmap.md): data quality, search, accounts, and operations.

## Repository

- `src/Docplanner.Listings.Api/` contains the ASP.NET Core entry point.
- `frontend/` contains the Vue listings UI and its Playwright tests.
- `chat/` contains the MCP tool server, the LangGraph chat agent and their tests (see [AI chat](docs/chat.md)).
- [AGENTS.md](AGENTS.md) lists the local verification commands and shared workflow.
- [docs/data-sources.md](docs/data-sources.md) compares the candidate data sources and the reasoning behind the choice.
- [docs/skills.md](docs/skills.md) records the installed agent skills and upstream versions.
- [GitHub Actions](.github/workflows/ci.yml) checks the API, browser flows, imports, and the assembled Compose app.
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
