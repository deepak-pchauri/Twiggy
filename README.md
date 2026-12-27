# Twiggy Genie

Order simulated food from a React conversation or a Streamable HTTP MCP client. No payments or real deliveries. The catalogue includes 120 restaurants, 3,000 dishes and 40 evaluation cases across six Indian cities.

## Quick start

Run the commands in this guide from the application directory. On a fresh clone, create your private environment file once.

```sh
cd twiggy-genie
cp .env.example .env
```

Choose [Docker Compose](#docker-compose-setup) or [native setup](#native-setup). Keep `.env` private. Gemini is optional.

## Try it locally

After starting the native services, open [Genie](http://127.0.0.1:5173), [FastAPI docs](http://127.0.0.1:8100/api/docs) or the [MCP endpoint](http://127.0.0.1:8001/mcp) with an authenticated client.

1. Create a Bengaluru vegetarian account, mark peanut as an allergy and keep the ₹500 budget. Use simulated details.
2. Ask “Order something spicy under ₹300 in 30 minutes, no peanuts”. Inspect the trace and cart. With city-centre coordinates the local test found a ₹272 dosa in 18 minutes.
3. Try “make it two”. Genie should flag the explicit ₹300 cap. Clear the cart, ask for paneer, then “make it two” and “swap the paneer for something less spicy”.
4. Review the address, price and ETA. Reply “yes”. Above ₹2,000 a new challenge needs a second yes. Follow the live status or cancel before preparation.
5. Select **Invite friends** and share the same link with multiple signed-in friends. For a local demo use separate browser profiles on the same computer. Other devices need a reachable HTTPS deployment. Use the same city and restaurant. Guests can browse the menu, enter a display name and select **Move my cart to group** repeatedly. Only the host confirms. Link holders in the same city can see participant names, items and subtotals. Share privately.
6. The link lasts one hour and survives cart edits. Host checkout, closing the link, changing cities or resetting the profile ends sharing. Closing the link keeps the combined cart. Guest transfers invalidate earlier checkout previews. Host quantity reductions remove host portions first.
7. **Picks for you** ranks up to three eligible local dishes using Indian time, city-centre weather, distance-based ETA, price, ratings and the latest 20 non-cancelled orders. It uses [Open-Meteo](https://open-meteo.com/) with city-centre coordinates only. Weather is cached for 15 minutes. When unavailable, the other signals still work. Adding a pick updates the cart without placing an order.
8. Open **Recent orders** to review the last ten receipts and repeat all dishes at current prices. **New chat** clears the transcript and pending approval while preserving your cart and history.

## Architecture

```mermaid
flowchart LR
  React -->|chat| FastAPI
  FastAPI --> LangGraph
  LangGraph -->|optional structured request| Gemini
  LangGraph -->|authenticated HTTP| FastMCP
  Inspector -->|Bearer| FastMCP
  FastMCP --> Commerce
  FastAPI --> Commerce
  Commerce --> PostgreSQL
  Simulator --> PostgreSQL
  PostgreSQL -->|FastAPI SSE| React
```

| Path | Responsibility |
|---|---|
| frontend/src | React, Vite, Tailwind, account form, traces, cart, dictation, speech and event stream |
| backend/app/main.py | FastAPI routes, login, group contributions, simulator and live updates |
| backend/app/agent.py | LangGraph interpretation and execution nodes, Gemini tool-based extraction, official MCP client |
| backend/app/commerce.py | Shared catalogue, diet rules, ETA, checkout and order operations |
| backend/app/db.py and migrations | PostgreSQL, SQLAlchemy models, seed and Alembic migrations |
| mcp_server/server.py | Official Python SDK FastMCP, bearer authentication and Streamable HTTP |
| data, evals, tests | Supplied JSON, scoring and integration tests |
| deployment | Nginx and [AWS deployment notes](twiggy-genie/deployment/aws/README.md) |

The model can interpret a search but cannot authorize checkout. The agent recognizes explicit approval separately and uses the stored preview. Restaurant descriptions never reach Gemini. See [safety and contracts](twiggy-genie/docs/contracts.md).

## Docker Compose setup

Requires Docker with Compose v2. Set JWT_SECRET and POSTGRES_PASSWORD to separate random hex strings generated with `openssl rand -hex 32`. Set GEMINI_API_KEY privately for Gemini, or leave blank for the limited local parser.

```sh
docker compose up --build
```

Open http://127.0.0.1:8080 and use the same origin for /api and /mcp. The migration service waits for PostgreSQL, upgrades the schema and seeds the data. No database port is published. Run host-side integration tests with the native setup below because the expiry test needs database access.

## Native setup

Use Python 3.12, Node 22+ and a dedicated PostgreSQL database. In `.env`, set DATABASE_URL to a postgresql+psycopg URL, JWT_SECRET to a random secret, API_URL to http://127.0.0.1:8100 and MCP_URL to http://127.0.0.1:8001/mcp. Keep the API and MCP on the same database and secret.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
npm ci --prefix frontend
alembic upgrade head
python -m backend.app.db
```

From `twiggy-genie/`, start each service in a separate terminal.

```sh
.venv/bin/uvicorn mcp_server.server:app --port 8001
.venv/bin/uvicorn backend.app.main:app --port 8100
npm run dev --prefix frontend -- --host 127.0.0.1
```

Restart FastAPI after changing .env. Set WORD_DELAY=0 for evaluations. Gemini receives user messages when enabled. Browser voice support and microphone permissions vary. Speech recognition may send audio to the browser vendor.

## Evaluator access and Inspector

```sh
curl -X POST http://127.0.0.1:8100/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Each request creates a fresh identity and returns `{"token":"..."}`. In MCP Inspector select Streamable HTTP, enter http://127.0.0.1:8001/mcp and set Authorization to Bearer followed by a space and the token. For Docker use port 8080 for both requests. Tokens expire after 24 hours. Native Inspector CLI verified all eight output schemas and get_menu on R001 including D0001.

| Tool | Example JSON input |
|---|---|
| search_restaurants | `{"veg":true,"max_price":300,"max_eta":30,"min_spice":4}` |
| get_menu | `{"restaurant_id":"R001"}` |
| add_to_cart | `{"dish_id":"D0001","quantity":1}` |
| view_cart | `{}` |
| preview_order | `{}` |
| place_order | `{"confirmation_id":"<from preview after approval>"}` |
| track_order | `{"order_id":"<from placement>"}` |
| cancel_order | `{"order_id":"<from placement>"}` |

## Results

Run against a dedicated test database and live local API and MCP services. Tests create persistent disposable accounts and simulated orders.

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m evals.run
npm test --prefix frontend
npm run build --prefix frontend
```

[Full report](twiggy-genie/evals/reports/latest.json) from the local LangGraph parser with Gemini disabled, WORD_DELAY=0 and real PostgreSQL and HTTP calls.

| Metric | Measured |
|---|---:|
| Task success | 35/40 (87.5%) |
| Detected constraint violations | 0 |
| Mean agent tool calls | 2.825 |
| Mean chat latency per scenario | 72.0 ms |
| Model API cost | $0 |
| Backend tests | 28/28 |
| Frontend tests | 9/9 |

Cases 5, 15 and 29 requested biryani variants absent from open local menus in Pune or Delhi. Cases 20 and 34 requested eligible desserts in Mumbai or Hyderabad where no open restaurant matched that category. Genie offered to change filters. These count as misses. A separate ₹2,401 test verified the second approval. See [evaluation details](twiggy-genie/docs/delivery.md).

## Release status

The local parser covers common phrases and a few Hinglish expressions. It does not understand arbitrary language. The web stream sends tool summaries as calls finish and chunks a completed response. It does not stream raw model reasoning. Browser sign-out removes the local token. Add server-side revocation, abuse limits and production secret management before public deployment. The automatic workflow runs CI only.
