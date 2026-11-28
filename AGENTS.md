# Working in this repository

This is a six-hour real estate listings take-home exercise. The backend uses ASP.NET Core. MySQL is the target database. Read the README for the current scope and [the skill catalog](docs/skills.md) for the workflows available to Codex and Claude Code.

## Working on a change

- Read the relevant code and docs. Keep each change focused on one outcome and use the simplest implementation that meets it. Apply Ponytail when considering new dependencies, infrastructure, or abstractions.
- Use `dotnet-webapi` for API changes and `listing-ingestion` for marketplace import work. Use the frontend and browser skills when those parts of the app are available.
- Keep source identity, field meanings, and missing values explicit in the ingestion code. Keep secrets, local datasets, and contact details out of Git. Use synthetic fixtures for parser regressions.
- Before adding or upgrading a dependency, tool, or container image, check the official online documentation and upstream release or registry pages. Use the newest stable release compatible with the project and pin its version. Check the latest patch of the selected supported line when a runtime or service major version is constrained.
- Write repository documentation and review notes in English. Record decisions that affect what the reviewer can run or what the data means.

## Branches and pull requests

- Do each change on its own branch and merge it into `main` through a pull request.
- Merge pull requests with **squash and merge**, so each change lands on `main` as one commit.
- Delete the branch after its pull request is merged, both on GitHub and locally.

## Commits

- Write commit messages in English.
- Commit as the repository owner: set the author to Mikołaj Olesiński `<137785302+mikolaj-olesinski@users.noreply.github.com>` (for example with `git -c user.name=... -c user.email=... commit`). Keep Claude as a `Co-Authored-By` trailer, never as the author.

## Verify and hand off

Run the commands from the repository root. Apply `dotnet format Docplanner.Listings.slnx` if C# formatting needs correction.

```sh
dotnet restore Docplanner.Listings.slnx
dotnet format Docplanner.Listings.slnx --verify-no-changes --no-restore
dotnet build Docplanner.Listings.slnx --configuration Release --no-restore
dotnet test --solution Docplanner.Listings.slnx --configuration Release --no-build
```

The API tests start a throwaway MySQL container, so Docker must be running. When an API change alters the contract, regenerate `docs/openapi.json` with `UPDATE_OPENAPI=1 dotnet test --solution Docplanner.Listings.slnx --configuration Release` and review the diff.

Use the [infrastructure guide](docs/infrastructure.md) to run the worker and Compose integration tests. Run the relevant tests when the change has a test suite. Inspect the diff before handing it off. Summarize the outcome, the checks you ran, and anything the reviewer still needs to verify.
