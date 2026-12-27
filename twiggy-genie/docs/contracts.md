# Contracts and safety rules

## Dataset decisions

The supplied [dataset](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) has 120 restaurants across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune. Nine are marked closed. Use the JSON files as the canonical seed and preserve all R and D identifiers. The CSV files represent the same records. Validate unique keys, 25 dishes per restaurant, 3,000 total dishes and valid restaurant references before committing the seed. Upsert by source ID so repeated runs are safe.

The seed reads restaurants and dishes from `data/`. Only the evaluation runner reads `intents.json`.

## Persistence

The users table stores the password hash, account ID and email together with a JSONB profile, cart, revision, pending confirmation and short conversation memory. Restaurant and dish rows retain source IDs with a foreign key. Each order references its owner and has a unique confirmation digest, an immutable JSONB checkout snapshot, creation time and mutable status. The simulator persists current status. The SSE endpoint rereads current state every 1.5 seconds. No replay log is stored.

Integer prices are in rupees with no extra charges. Each cart holds one restaurant. A profile edit clears the cart and pending confirmation.

## HTTP surface

- POST /api/signup and /api/login issue bearer JWTs. Passwords are hashed with Argon2. The demo browser stores the token in local storage.
- POST /api/eval/token creates a fresh account with the supplied profile. GET and PUT /api/profile read and replace the profile.
- POST /api/{tool_name} exposes the eight operations below with identical JSON input. POST /api/chat streams NDJSON and GET /api/events streams SSE.
- POST /api/group/invite issues a reusable signed one-hour invitation. POST /api/group/contribute accepts invite, name and optional guest cart revision. POST /api/group/close revokes access. GET /api/events accepts a guest X-Group-Invite header and publishes group contributions separately from the caller’s private cart and order.
- GET /api/recommendations returns eligible dishes, recommendation reasons, city, meal window, optional weather and cart revision. An optional restaurant_id narrows the selection.
- Streamable HTTP /mcp authenticates every request. Tool calls derive the user from the credential.

## MCP tools

The server derives the schemas from Python annotations and Pydantic models. Validation errors and policy failures are returned as MCP tool errors.

| Tool | Inputs | Structured result |
|---|---|---|
| search_restaurants | Optional query, cuisine, veg, min_rating, max_price, max_eta, min_spice, max_spice | Open restaurants with eligible dish matches, price and ETA |
| get_menu | restaurant_id | Restaurant and dishes with eligibility, spice, allergens, price and ETA |
| add_to_cart | dish_id, quantity, mode add/set/replace/remove/clear/replace_cart/repeat, optional replace_id, order_id, revision and allow_replace | Updated cart version, lines, total and ETA |
| view_cart | Empty object | Current user’s cart summary |
| preview_order | Empty object | Cart summary, address, confirmation_id, expires_at and high-value flag |
| place_order | Required confirmation_id | Order ID and status, or a second approval challenge |
| track_order | optional order_id, history_limit (1–20) | Receipt, current status and previous orders |
| cancel_order | order_id | Updated status or reason cancellation is unavailable |

## Guardrails

1. Combine profile restrictions with additional turn constraints. Veg permits only veg, Jain requires veg plus jain_friendly, eggetarian permits veg and egg, nonveg permits all diet types. Reject any overlap with peanut, tree_nut, gluten, soy, dairy, egg or shellfish. Clarify unsupported allergy terms. Dataset labels cannot guarantee kitchen cross-contact safety.
2. Enforce city and is_open on add, preview and placement. Compute distance using Haversine. A simulator speed of 25 km/h gives travel minutes = ceil(distance_km × 60 / 25). Add the maximum prep time across cart lines. Show when using estimated coordinates.
3. Treat the saved budget as a default. Explicit limits apply to the complete cart including quantities. Ask before exceeding a requested limit. Retain limits through edits. For an ambiguous swap ask one question. Replace the line atomically so a failed swap preserves the previous cart.
4. Exclude restaurant descriptions from model inputs and tool instructions. Use allowlisted fields. Never let model output supply prices, ownership or consent.
5. Show the exact cart, address, total and ETA before asking for approval. Bind a five-minute single-use confirmation to the user and current cart version. Edits, expiry and newer previews invalidate the confirmation. A negative Genie reply removes chat consent. Genie accepts only a separate affirmative reply after the preview. Keep placement outside model discretion.
6. Above ₹2,000 consume the first approval and return a fresh challenge with the same preview. Require a second affirmative turn. For external clients the server can enforce two distinct calls and tokens, but cannot independently verify a human spoke to that client.
7. In one database transaction lock the cart and confirmation, revalidate constraints, consume the token, insert the order and clear the cart. A unique confirmation reference prevents duplicate orders on retries.
8. Simulate PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED. Advance every 15 seconds for demos, persist transitions, catch up after restarts and stop on cancellation. The simulator allows cancellation before PREPARING.

## Recent orders and conversation reset

The chat header loads the signed-in user's ten newest receipts through POST /api/track_order with history_limit 10. This display limit does not delete older orders. Repeat sends the selected order ID and current cart revision in the chat request. The MCP add_to_cart repeat mode restores the entire order in one transaction and validates current availability, location and dietary rules. A nonempty cart requires explicit replacement approval. Group contributions must be closed first. Checkout uses the current address and prices with a new preview.

POST /api/chat/new clears conversation memory, switch proposals and pending confirmations. The client clears its transcript and draft while retaining the current cart, profile, group and order history. Previous chat transcripts are not archived.
