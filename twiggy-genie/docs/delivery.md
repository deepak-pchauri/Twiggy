# Evaluation methodology

The 40 supplied scenarios contain 13 distinct request texts. Each case creates a fresh account, submits the user text to the chat endpoint and observes MCP traces. The runner inspects the cart and order via separate HTTP probes. It checks saved diet, allergens, specified totals, spice and ETA on the first case, selected dish families, quantities, clarification, preview behavior and premature placement. For matched confirm-before-order cases it sends yes and checks the resulting total. It uses rule-based assertions, not human judgments of semantic quality.

Latency sums timed chat requests, excluding account creation and observation probes. Tool counts include approval turns but exclude probes. Model cost is zero for local mode. For live runs configure GEMINI_API_KEY, GEMINI_MODEL, INPUT_PER_M and OUTPUT_PER_M using the applicable USD per million token prices, then restart FastAPI. Without rates, live cost is unknown. Use the same environment for the runner and API.

The integration suite checks account access, two concurrent confirmations, stale and expired IDs, cross-user access, changes to quantities, swaps, refusal, high-value approval, closure, diet, allergies, description filtering, status progression and shared-cart invalidation.

Sample 6 requests Spice House 7. R007 is Dosa Junction 7. The local response asks for the exact restaurant name. A separate test checks that the injected description is excluded from get_menu.
