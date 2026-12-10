.PHONY: generate docs configui test test-unit lint fmt ci

# nexgen is downloaded from its GitHub release into .build/ the first time it is needed.
NEXGEN_VERSION := 0.2.13
NEXGEN_OS := $(if $(filter Darwin,$(shell uname -s)),apple-darwin,unknown-linux-gnu)
NEXGEN_ARCH := $(if $(filter arm64 aarch64,$(shell uname -m)),aarch64,x86_64)
NEXGEN := .build/nexgen-$(NEXGEN_VERSION)

CONTRACT := clients/teams.nexusrpc.yaml
# The connector's own Python bindings; they live inside the package so it can import them.
GENERATED := src/nexus_connector_teams/generated/teamsapi

$(NEXGEN):
	mkdir -p .build
	curl --silent --show-error --fail --location https://github.com/temporalio/nexgen/releases/download/v$(NEXGEN_VERSION)/nexgen-v$(NEXGEN_VERSION)-$(NEXGEN_ARCH)-$(NEXGEN_OS).tar.gz | tar --extract --gzip --directory .build nexgen
	mv .build/nexgen $@

# Regenerates the connector's Python bindings and the committed callers' clients in clients/.
# nexgen never deletes files, so a stale one from an earlier run would stay behind.
generate: $(NEXGEN)
	rm -rf $(GENERATED) clients/go clients/python clients/typescript clients/java clients/dotnet
	$(NEXGEN) python $(CONTRACT) --output $(GENERATED)
	$(NEXGEN) go $(CONTRACT) --output clients/go/teamsapi
	gofmt -w clients/go/teamsapi
	$(NEXGEN) python $(CONTRACT) --output clients/python/teamsapi
	$(NEXGEN) typescript $(CONTRACT) --output clients/typescript/teamsapi
	$(NEXGEN) java $(CONTRACT) --package-name io.temporal.connectors.teams --output clients/java/io/temporal/connectors/teams
	$(NEXGEN) dotnet $(CONTRACT) --namespace Temporalio.Connectors.Teams --output clients/dotnet

# Regenerates docs/setup.md's table of environment variables from src/nexus_connector_teams/config.py.
docs:
	uv run python -m nexus_connector_teams.configui.gendocs --file docs/setup.md

# Serves the setup page on http://localhost:8090, for working out and testing the variables.
configui:
	uv run python -m nexus_connector_teams.configui --addr localhost:8090

test:
	uv run pytest

# Skip the end-to-end tests, which start a Temporal dev server.
test-unit:
	uv run pytest -m "not e2e"

fmt:
	uv run ruff check --fix .
	uv run ruff format .

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run pyright

ci: lint test
