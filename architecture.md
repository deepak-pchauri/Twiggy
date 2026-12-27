# Twiggy Genie architecture

[Deployed app](https://13.201.229.11/) · [API documentation](https://13.201.229.11/api/docs) · MCP endpoint `https://13.201.229.11/mcp`

Twiggy Genie lets a user order through the web chat or an external MCP assistant. Both use the same catalogue, cart and checkout rules. The system simulates fulfilment and takes no payment.

## System overview

```mermaid
flowchart TD
    Web[React web app] -->|HTTPS /api/*| Proxy[Nginx]
    Client[External MCP client] -->|Bearer token /mcp| Proxy
    Proxy -->|/api/*| API[FastAPI]
    Proxy -->|/mcp| MCP[FastMCP]
    API -->|Chat| Agent[LangGraph agent]
    Agent <-->|Optional intent extraction| Gemini[Gemini]
    Agent -->|Streamable HTTP with user token| MCP
    API -->|Direct cart and order actions| Logic[Shared Python commerce module]
    MCP -->|Typed tool calls| Logic
    Logic --> DB[(PostgreSQL)]
    API -->|Accounts, groups and live state| DB
    API --> Simulator[Order simulator]
    Simulator --> DB
    API -->|City weather for recommendations| Weather[Open-Meteo]
```

FastAPI and FastMCP run as separate processes. Each imports the [commerce module](twiggy-genie/backend/app/commerce.py). A quantity change from the cart panel and a spoken “make it two” therefore reach the same validation code. PostgreSQL holds the authoritative cart across clients.

## From a request to an order

For “Order something spicy under ₹300 within 30 minutes, no peanuts,” Genie combines the request with the signed-in user's active delivery address and saved diet.

```mermaid
sequenceDiagram
    actor User
    participant UI as React
    participant Genie as FastAPI + LangGraph
    participant MCP as FastMCP
    participant DB as PostgreSQL
    User->>UI: Request a meal
    UI->>Genie: POST /api/chat
    Genie->>MCP: search_restaurants(filters)
    MCP-->>Genie: Eligible dishes with prices and ETAs
    Genie->>MCP: add_to_cart(dish_id, quantity)
    MCP->>DB: Validate and update cart revision
    Genie->>MCP: preview_order()
    MCP->>DB: Save pending confirmation
    MCP-->>Genie: Cart, address, total, ETA and confirmation ID
    Genie-->>UI: Stream tool trace and preview
    UI-->>User: Ask for approval
    User->>UI: Yes
    UI->>Genie: New chat turn
    Genie->>MCP: place_order(confirmation_id)
    MCP->>DB: Revalidate, consume confirmation, create order and clear cart
    MCP-->>Genie: Order ID and PLACED
    Genie-->>UI: Receipt
```

This example assumes one suitable selection and a total at or below ₹2,000. If a request is ambiguous, Genie asks a clarifying question. If the user changes the quantity, the previous preview becomes invalid.

### Decision boundaries

- **Interpretation.** The [LangGraph agent](twiggy-genie/backend/app/agent.py) runs an interpretation step followed by execution. Gemini can extract structured search preferences. A limited local parser supports operation without a Gemini key. Restaurant descriptions are excluded from model input to limit prompt injection.
- **Eligibility.** Commerce checks the restaurant's city and opening status, diet, Jain suitability and declared allergens. Each cart belongs to one restaurant. Dataset labels cannot establish kitchen cross-contact safety.
- **Price and delivery.** The saved budget is a default. Genie checks explicit price limits against the whole cart, including quantities. ETA equals the longest preparation time plus travel time, calculated as `ceil(Haversine distance in km × 60 / 25)` minutes. Estimated coordinates make the ETA approximate.
- **Consent.** Genie requires an explicit affirmative turn after showing the preview. A confirmation lasts five minutes and belongs to one user and cart revision. Above ₹2,000, the first approval returns a new challenge. A second approval is required. External assistants must obtain human consent themselves. The server verifies the confirmation sequence.
- **Atomic checkout.** The transaction locks the user's state, checks the confirmation and cart again, consumes the confirmation, records the order and clears the cart. A unique confirmation digest prevents duplicate orders on retries.

## Interfaces and identity

[FastAPI](twiggy-genie/backend/app/main.py) issues bearer JWTs through `POST /api/signup` and `POST /api/login`. Passwords are hashed with Argon2. Both services derive ownership from the token. The browser stores its token in local storage.

For evaluation, create a fresh test user with simulated details.

```sh
curl -fsS https://13.201.229.11/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Set the MCP client transport to **Streamable HTTP**, use the endpoint above and send `Authorization: Bearer <token>` with the returned token. Keep the token private.

The [FastMCP server](twiggy-genie/mcp_server/server.py) exposes eight typed tools. The commerce API also accepts the same inputs at `POST /api/{tool_name}`.

| Stage | Tools | Result |
| --- | --- | --- |
| Discover | `search_restaurants`, `get_menu` | Matching restaurants, dishes, eligibility, prices and ETA |
| Edit | `add_to_cart`, `view_cart` | Versioned cart with quantities and totals |
| Confirm | `preview_order`, `place_order` | Expiring preview followed by a receipt or second challenge |
| Follow up | `track_order`, `cancel_order` | Current status, history or cancellation decision |

See the [input and output contracts](twiggy-genie/docs/contracts.md) for fields and mutation modes.

## State and live updates

[SQLAlchemy models and seed logic](twiggy-genie/backend/app/db.py) map four core tables. Alembic manages schema changes. The seed validates and upserts 120 restaurants and 3,000 dishes across six cities by source ID. The 40 sample intents are reserved for [evaluation](twiggy-genie/evals/run.py).

| Table | State |
| --- | --- |
| Restaurants | Location, cuisine, rating and opening status |
| Dishes | Restaurant reference, dietary labels, allergens, spice, price and prep time |
| Users | Account, profile, cart revision, pending confirmation and conversation memory |
| Orders | Owner, immutable checkout snapshot, confirmation digest, creation time and mutable status |

The [web client](twiggy-genie/frontend/src/main.jsx) reads two independent streams. `POST /api/chat` returns newline-delimited JSON for tool calls and replies during a turn. `GET /api/events` uses server-sent events (SSE) for cart, group and order updates between turns. FastAPI rereads state every 1.5 seconds. The stream carries current state without a replay log.

The simulator advances orders every 15 seconds based on elapsed time and catches up after restarts.

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
```

## Personalization and collaboration

- **Recent orders.** The chat shows ten receipts. Repeating an order checks current prices, availability, address and dietary rules before a fresh preview. Starting a new chat clears conversation state and approval while retaining the cart and history.
- **[Group orders](twiggy-genie/backend/app/groups.py).** A signed link lasts one hour. Signed-in guests in the same city can transfer items from the same restaurant into the host's cart. Contributions invalidate earlier previews. Only the host checks out.
- **[Recommendations](twiggy-genie/backend/app/recommendations.py).** Genie ranks eligible local dishes using Indian time, the latest 20 non-cancelled orders, price, ratings, ETA and city-centre weather. Weather is cached for 15 minutes. Ranking continues if Open-Meteo is unavailable.
- **Voice.** Browser dictation feeds the chat composer. Spoken requests follow the same approval flow as typed requests.

## AWS deployment

The [native deployment](twiggy-genie/deployment/aws/README.md) runs on one Ubuntu EC2 instance. Nginx terminates HTTPS, serves the Vite-built React and Tailwind assets, and forwards requests to systemd-managed Python services. Proxy buffering is disabled so chat and SSE updates reach the browser promptly.

| Public path | Native destination |
| --- | --- |
| `/` | Static frontend with client-side routing |
| `/api/*` | FastAPI on `127.0.0.1:8100` |
| `/mcp` | FastMCP on `127.0.0.1:8001/mcp` |

The default installation uses local PostgreSQL over a Unix socket. Both processes share the database and JWT secret. Runtime secrets stay in the server environment. The single-host setup keeps deployment simple but makes the host a single point of failure. A host outage interrupts chat, MCP access and order updates together.
