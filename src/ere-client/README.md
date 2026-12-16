# ERE Client

CLI tool for the Entity Resolution Engine. Publishes entity resolution requests to Redis and displays responses with formatted, colour-coded output.

## Requirements

- Python 3.12+
- [Poetry](https://python-poetry.org/)
- Redis (running locally or via Docker from the parent project)

## Quick Start

```bash
# Install dependencies
make install

# Check connection to Redis
make status

# Send a resolution request and wait for the response
make resolve CONTENT="ACME Corporation, London, UK"

# Send a sample request from file
make send-sample

# Listen for all responses (Ctrl+C to stop)
make listen
```

## Installation

```bash
cd src
poetry install
```

This installs the `ere-client` CLI command in the Poetry virtualenv. `pyproject.toml` lives in `src/`, so `poetry` commands (`install`, `run`, `shell`, etc.) must be run from there — or use the `make` targets, which do this for you.

## Configuration

All settings are in `src/config/client_config.yaml`:

```yaml
redis:
  host: "localhost"
  port: 6379
  db: 0
  request_channel: "ere:requests"
  response_channel: "ere:responses"

defaults:
  source_id: "ere-client"
  entity_type: "http://www.w3.org/ns/org#Organization"
  content_type: "text/turtle"

response:
  timeout: 30
  poll_interval: 1
```

Override the config path with `--config` / `-c`:

```bash
ere-client -c path/to/custom_config.yaml resolve "entity content"
```

## Commands

### `resolve` — Send a resolution request

```bash
# Basic usage (uses config defaults for source_id, entity_type, etc.)
ere-client resolve "ACME Corporation, London, UK"

# With explicit options
ere-client resolve \
  --source-id TEDSWS \
  --entity-type "http://www.w3.org/ns/org#Organization" \
  --content-type "text/turtle" \
  'epd:ent005 a org:Organization; org:legalName "Test Corp" .'

# With proposed cluster ID (advisory hint to ERE)
ere-client resolve --proposed cluster-abc-123 "Some entity"

# With excluded cluster IDs (curator rejection)
ere-client resolve --excluded cluster-old-1 --excluded cluster-old-2 "Some entity"

# Send without waiting for response
ere-client resolve --no-wait "Fire and forget entity"

# Custom timeout
ere-client resolve --timeout 60 "Slow entity"
```

### `listen` — Monitor a channel

```bash
# Listen for responses (default)
ere-client listen

# Listen for incoming requests (useful for debugging)
ere-client listen --channel requests
```

### `status` — Connection check

```bash
ere-client status
```

Displays:
- Redis connection status
- Host/port/db
- Channel names
- Number of pending messages in each queue

### `flush` — Clear queues

```bash
# Flush both channels
ere-client flush

# Flush only responses
ere-client flush --channel responses

# Flush only requests
ere-client flush --channel requests
```

### `send-file` — Send from JSON file

```bash
# Send a complete request from a JSON file
ere-client send-file samples/sample_request.json

# Send without waiting
ere-client send-file --no-wait samples/sample_request.json
```

See `samples/` for example request payloads.

## Sample Output

### Resolution Response

```
╭─── ◀ Resolution Response ───╮
│  ere_request_id  sample-001:01                                          │
│  entity_triad    TEDSWS / sample-001 / http://www.w3.org/ns/org#Org...  │
│  timestamp       2026-01-14T12:34:59+00:00                              │
│  candidates      2                                                      │
╰──────────────────────────────╯
         Candidates (best first)
┌───┬──────────────────────────────┬────────────┬────────────┐
│ # │ Cluster ID                   │ Confidence │ Similarity │
├───┼──────────────────────────────┼────────────┼────────────┤
│ ★ │ e2e8eea1865aef0e2406ea32...  │     1.0000 │     1.0000 │
│ 2 │ 324fs3r345vx-bb45we          │     0.6500 │     0.6200 │
└───┴──────────────────────────────┴────────────┴────────────┘
```

### Error Response

```
╭─── ◀ Error Response ───╮
│  ere_request_id  bad-req-001                                    │
│  error_type      ere.exceptions.UnsupportedEntityTypeError      │
│  error_title     Unsupported entity type                        │
│  error_detail    Entity type '...' is not supported.            │
│  timestamp       2026-01-14T12:35:00+00:00                      │
╰─────────────────────────╯
```

## Testing

The client includes BDD tests using pytest-bdd that validate core behaviours without requiring a running Redis or ERE instance.

### BDD Features

| Feature | What it tests |
|---------|---------------|
| `client_config.feature` | Config loading from YAML, defaults, missing file handling |
| `request_building.feature` | Request construction, field defaults, overrides, advisory constraints, file loading |
| `response_parsing.feature` | Response parsing, candidate extraction, type classification, error handling |

### Running Tests

```bash
make test
```

Or directly:

```bash
cd src && poetry run pytest -v
```

Tests are located in `test/features/` (Gherkin) and `test/step_defs/` (Python step implementations).

## Make Targets

| Target | Description |
|--------|-------------|
| `install` | Install dependencies |
| `test` | Run all BDD tests |
| `lint` | Run ruff linter |
| `format` | Auto-format code |
| `status` | Check Redis connection |
| `resolve` | Send a request (set `CONTENT` variable) |
| `listen` | Monitor response channel |
| `send-sample` | Send the sample request file |
| `send-sample-exclusions` | Send sample with exclusions |
| `flush` | Clear all pending messages |
| `clean` | Remove caches |

## Usage with the ERE Service

1. Start the ERE with Redis from the repository root:
   ```bash
   cd ../..
   make docker-up-redis
   ```

2. In this directory, send a request:
   ```bash
   make resolve CONTENT="ACME Corporation, London, UK"
   ```

3. Or open two terminals — one listening, one sending:
   ```bash
   # Terminal 1: listen for responses
   make listen

   # Terminal 2: send requests
   make resolve CONTENT="Entity A"
   make resolve CONTENT="Entity B"
   make send-sample
   ```

## License

Licensed under the [European Union Public Licence (EUPL) v1.2](../../LICENSE).
