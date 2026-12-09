# Docplanner take-home · Real estate listings

A real estate listings prototype for apartments in Kraków. It combines offers from Otodom and OLX in one catalog and lets signed-in users manage their own listings. The backend is ASP.NET Core, as agreed with the recruiters.

## Take-home submission

**[Product reasoning (one-page PDF)](docs/product-reasoning.pdf)** explains the data choices, AI, success metric, and priorities. The user journeys below work without a model provider.

**[Project presentation (11 slides, PDF)](docs/presentation/docplanner-presentation.pdf)** walks through the goal, infrastructure, frontend, backend, import queue, AI, scenarios and the CI/CD pipeline. The [editable PPTX](docs/presentation/docplanner-presentation.pptx) and the Excalidraw sources of the diagrams (`docs/presentation/diagrams/`) are in the same folder. It uses only mocked screenshots and synthetic examples.

### Videos

Four silent Full HD recordings with English captions from the local demo catalog.

1. [Find and save a listing (0:27)](https://github.com/mikolaj-olesinski/docplanner-task/releases/download/demo-videos/01-find-and-save.mp4) walks through filters, the photo gallery, and Favorites.
2. [Compare prices on the map (0:26)](https://github.com/mikolaj-olesinski/docplanner-task/releases/download/demo-videos/02-compare-on-the-map.mp4) shows total prices, prices per square metre, and how to open a listing from a pin.
3. [Use the AI assistant (1:09)](https://github.com/mikolaj-olesinski/docplanner-task/releases/download/demo-videos/03-ai-assistant.mp4) shows guided questions in Advisor, a comparison in Chat, and reopening a conversation from History.
4. [Ask the assistant about your favorites (0:44)](https://github.com/mikolaj-olesinski/docplanner-task/releases/download/demo-videos/04-favorites-to-chat.mp4) shows ticking saved listings and dragging one onto the chat, so the assistant answers about exactly those flats.

### Run the demo

Install Docker with the Compose plugin and run these commands from the repository root.

```sh
cp -n .env.example .env
docker compose up --build --detach --wait
scripts/import.sh all --offline
```

Open [the app](http://localhost:8080) after the import finishes. The script prints two run IDs while the workers process the jobs. Check progress with `docker compose logs worker-otodom worker-olx`. The offline import loads four synthetic offers. The external links are fixture values, and the offline import skips photo downloads. The frontend check reaches the real API and database. After importing, [the listings endpoint](http://localhost:8080/api/listings?pageSize=1) should return a positive `totalItems`.

**Real-data demo snapshot, 30 November 2026.** The local sample contained 100 imported offers, 50 from each portal. Of those, 56 matched Kraków and 40–80 m². The live import command is `scripts/import.sh`. Results depend on the portal response and the available offers. See [data sources and conditions of use](docs/data-sources.md).

### Demo scenarios

Select **EN** in the header to follow the English steps. The app remembers your choice in this browser.

1. **Find an apartment.** Select Kraków under **City** and enter 40 and 80 in the area fields. Select **Apply**, open a result to check its details, then return to the filtered list. Switch to **Map** to see the offers with coordinates.
2. **Shortlist and revisit.** Save an imported offer to **Favorites**, reload that page, and reopen the offer. The listing detail links back to Otodom or OLX. The offline import uses fixture URLs.
3. **Publish and edit.** Create an account, open **My listings**, and publish an offer. Open its public detail page to see the author name. Return to **My listings** to edit the price.

### Optional services

- Run `docker compose --profile monitoring up --build --detach --wait` for [Grafana and Prometheus](docs/infrastructure.md#dashboards).
- Configure the provider in `.env` and run `docker compose --profile ai up --build --detach --wait` for [enrichment and AI chat](docs/chat.md). Ordinary search, favorites, and publishing work with the default services.

If reusing a previous installation, [apply the MySQL migration](docs/infrastructure.md#upgrade-an-existing-database-for-user-published-offers) if needed and remove the old `API_UPSTREAM=http://host.docker.internal:5080` override to use the Compose API.

### Frontend development

Use the default Compose stack for the API, then run `npm ci` and `npm run dev` from `frontend/` to develop at [port 5173](http://localhost:5173). The [frontend guide](docs/frontend.md) covers tests and screenshots. The [infrastructure guide](docs/infrastructure.md) covers imports and the stack.

## Documentation

- [The whole system](docs/system.md): how the parts connect, why, weak spots, tests, and CI/CD.
- [Scaling](docs/scaling.md): what breaks first as offers, visitors, sources, or AI use grow.
- [Architecture](docs/architecture.md): components, import flow, read flow, data rules.
- [Infrastructure](docs/infrastructure.md): queues, workers, database schema, photos, dashboards, LiteLLM, tests.
- [Workers](docs/worker.md): what each worker does, when it runs, fetching, normalization, retries, and LLM enrichment step by step.
- [Database](docs/database.md): tables, indexes, how imports, enrichment, and the API write and read, and where it stops scaling.
- [API](docs/api.md): endpoints, query parameters, contract rules.
- [Backend](docs/backend.md): how the ASP.NET Core service is built, the request pipeline, sessions and log-in, errors, and tests.
- [Concurrency](docs/concurrency.md): deadlocks, retry, rate limits, what scales.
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
