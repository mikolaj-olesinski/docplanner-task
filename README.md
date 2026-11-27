# Docplanner take-home · Real estate listings

A starter repository for the real estate listings exercise. The prototype will import roughly 100 real marketplace offers, normalize and store them in MySQL, and make them searchable through a web UI.

The current foundation includes an ASP.NET Core API with a liveness endpoint, project skills for Codex and Claude Code, and a GitHub Actions workflow.

## Run locally

Install the .NET SDK selected by `global.json`. From the repository root, start the API.

```sh
dotnet run --project src/Docplanner.Listings.Api -- --urls http://localhost:5080
```

Open [the health endpoint](http://localhost:5080/health) or run `curl --fail http://localhost:5080/health`.

## Import infrastructure

The local Compose stack runs Python and Celery with RabbitMQ, MySQL, and Grafana. See [the infrastructure guide](docs/infrastructure.md) for the architecture, runnable scenarios, and Grafana dashboard.

## Repository

- `src/Docplanner.Listings.Api/` contains the ASP.NET Core entry point.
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
