# AI Basic Inventory Agent Loop

A coffee shop supply inventory with a FastAPI backend, a terminal agent, and a local browser preview. The agent uses Groq function calling to read inventory, register products, record deliveries and sales, and report low stock.

## Setup

Use Python 3.12 or newer on macOS, Linux, or WSL and install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root run:

```sh
uv sync --locked
cp .env.example .env
```

Set `GROQ_API_KEY` in `.env` using your [Groq console](https://console.groq.com/keys). Keep the file local. The default model is `openai/gpt-oss-20b`. Set `GROQ_MODEL` if your account uses another tool-capable Groq model. The REST API and automated tests work without an API key.

## Run the required API and CLI

Start the API first in terminal 1:

```sh
uv run uvicorn api.app:app --reload
```

Then start the agent from the repository root in terminal 2:

```sh
uv run python agent.py
```

Try these prompts in order:

1. “Add oat milk with 6 liters in stock, then show low-stock alerts.”
2. “We just received 30 liters of that product. Update the stock.”
3. “We sold 12 liters of oat milk. How much is left?”
4. “What products are running low?”

Type `exit` or press Ctrl+C to stop the agent. Stop the API with Ctrl+C when finished. To start a fresh conversation while the API remains running, run the agent command again. Product data remains in `products.csv` across server restarts. Each agent session adds events to the same `conversation_log.csv` with `actor`, `message`, `tool_call`, and an ISO 8601 `timestamp`. The session history used by the model lives in memory.

## Try the browser preview with sample data

Run this from the repository root. Preview writes and conversation events go into the ignored `.preview/` directory.

```sh
mkdir -p .preview
test -e .preview/products.csv || cp preview/sample-products.csv .preview/products.csv
PRODUCTS_PATH=.preview/products.csv \
CONVERSATION_LOG_PATH=.preview/conversation_log.csv \
INVENTORY_API_URL=http://127.0.0.1:8765 \
uv run uvicorn api.app:app --host 127.0.0.1 --port 8765
```

Open [the local chat](http://127.0.0.1:8765/) or [interactive API docs](http://127.0.0.1:8765/docs). Example buttons fill in a prompt for review before you send it. The preview uses the same agent and API as the CLI. Starting a new browser chat clears the conversation displayed on that page. Inventory changes remain saved.

## API

| Method and path | Body or query | Success |
| --- | --- | --- |
| `GET /inventory` | | 200 with all products |
| `POST /inventory` | `{"name":"Oat milk","quantity":6,"unit":"L"}` | 201 with the product and ID |
| `PATCH /inventory/{product_id}` | `{"delta":30}` for a delivery or `{"delta":-12}` for a sale | 200 with updated product |
| `GET /inventory/alerts` | Optional `threshold` defaults to 10 | 200 with products strictly below the threshold |

Invalid input gets a 422 with details. Missing products get a 404. Duplicate product names and sales exceeding stock get a 409. Quantities may be fractional.

## Verification

```sh
uv run pytest -q
```

See the [course checklist and verification evidence](CHECKLIST.md) for all 27 items.
