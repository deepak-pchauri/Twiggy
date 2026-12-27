import asyncio, json, os, re, time
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import TypedDict, Literal
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from langgraph.graph import StateGraph, START, END
from .db import Session, owner, Order, select
from .commerce import digest
from .schemas import Strict, Filters, Allergen, location_issue, CITY_NAMES


class Intent(Strict):
    action: Literal[
        "search",
        "quantity",
        "swap",
        "clarify",
        "preview",
        "clear",
        "track",
        "history",
        "cancel",
        "usual",
        "decline",
    ] = "search"
    query: str = ""
    cuisine: str = ""
    restaurant: str = ""
    quantity: int = 1
    max_total: int | None = None
    max_eta: int | None = None
    min_spice: int = 1
    max_spice: int = 5
    diet: Literal["veg", "jain", "nonveg", "eggetarian"] | None = None
    exclude: list[Allergen] = []
    light: bool = False
    question: str = ""


class State(TypedDict, total=False):
    text: str
    intent: Intent
    response: str


def parse(text):
    x = (
        text.lower()
        .strip(" .!?")
        .replace("biryanis", "biryani")
        .replace("teekha", "spicy")
        .replace("kam spicy", "less spicy")
    )
    x = re.sub(r"\b(two|do plate)\b", "2", x)
    i = Intent()
    for pattern, action in [
        (r"^(no|nahi|stop)$", "decline"),
        (r"\bcancel\b", "cancel"),
        (r"\b(track|status)\b", "track"),
        (r"^(clear|clear cart|empty cart)$", "clear"),
        (r"^(preview|cart|show cart|checkout|place order)$", "preview"),
        (r"usual|reorder", "usual"),
        (r"swap|less spicy|milder|replace", "swap"),
        (r"make (it|that)", "quantity"),
    ]:
        if re.search(pattern, x):
            i.action = action
            break
    if m := re.search(r"(?:order |for |make it |make that |^)(\d+)\b(?!\s*min)", x):
        i.quantity = int(m[1])
    if m := re.search(
        r"(?:under|within|below|up to)\s*₹?\s*(\d+)\b(?!\s*min)|(\d+)\s*ke andar", x
    ):
        i.max_total = int(m[1] or m[2])
    if m := re.search(r"(\d+)\s*min", x):
        i.max_eta = int(m[1])
    if m := re.search(r"from (.+?)(?:,|$)", x):
        i.restaurant = m[1]
    i.query = next(
        (
            s
            for s in [
                "paneer biryani",
                "chicken biryani",
                "egg fried rice",
                "prawn curry",
                "masala dosa",
                "butter chicken",
                "paneer",
                "chicken",
                "biryani",
                "dosa",
                "salad",
                "rice",
                "noodles",
                "idli",
                "pizza",
                "burger",
                "gulab jamun",
                "fish",
                "mutton",
                "pav bhaji",
                "rasmalai",
                "prawn",
                "egg",
                "thali",
                "vada",
                "chole",
                "upma",
                "khichdi",
            ]
            if re.search(r"\b" + s + r"\b", x)
        ),
        "",
    )
    i.cuisine = next(
        (
            s
            for s in [
                "south indian",
                "north indian",
                "healthy",
                "seafood",
                "chinese",
                "dessert",
                "street food",
            ]
            if s in x
        ),
        "",
    )
    if "jain" in x:
        i.diet = "jain"
    elif re.search(r"\bveg(etarian)?\b", x) and not re.search("non.?veg", x):
        i.diet = "veg"
    if "mild" in x or "not spicy" in x:
        i.max_spice = 2
    elif "spicy" in x:
        i.min_spice = 4
    i.light = "light" in x
    for a in ["peanut", "dairy", "gluten", "soy", "egg", "shellfish", "tree_nut"]:
        key = a.replace("_", "[ _]")
        if re.search(
            r"(no |without |allergic to |avoid )" + key + "|" + key + "[ -]free", x
        ):
            i.exclude.append(a)
    if i.action == "search" and not (
        i.query
        or i.cuisine
        or i.restaurant
        or i.max_total
        or i.max_eta
        or i.min_spice > 1
        or i.max_spice < 5
        or i.diet
        or re.search("dinner|lunch|breakfast|recommend", x)
    ):
        i.action = "clarify"
    return i


def merge_search(intent: Intent, parsed: Intent) -> Intent:
    parsed.exclude = sorted(set(parsed.exclude + intent.exclude))
    for k in ("max_total", "max_eta", "diet"):
        if getattr(intent, k) is not None:
            setattr(parsed, k, getattr(intent, k))
    if intent.min_spice > 1 or intent.max_spice < 5:
        # Heat is a catalogue filter, not part of the dish name.
        parsed.query = (
            intent.query
            or re.sub(
                r"\b(?:something|somthing|spicy|mild|food|dish|very)\b",
                "",
                parsed.query,
                flags=re.I,
            ).strip()
        )
        parsed.min_spice = intent.min_spice
        parsed.max_spice = intent.max_spice
    return parsed


def context(id):
    with Session.begin() as db:
        u = owner(db, id)
        o = db.scalar(
            select(Order)
            .where(Order.user_id == id, Order.status != "CANCELLED")
            .order_by(Order.created.desc())
            .limit(1)
        )
        return u.profile, u.memory, o.snapshot["items"][0] if o else None


# The MCP history endpoint accepts up to 20 receipts. Keep number parsing
# local to history requests so "order five dosas" remains a food request.
HISTORY_COUNTS = {
    word: n
    for n, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
        start=1,
    )
}


def history_limit(text):
    text = " ".join(text.casefold().split())
    if (
        re.search(r"\b(?:reorder|repeat|cancel|usual)\b", text)
        or re.search(r"\b(?:place|order|get)\b.*\bagain\b", text)
        and not re.search(r"\b(?:show|list|history|details)\b", text)
    ):
        return 0
    count = re.search(
        r"\b(?:last|latest|previous|past|recent|most recent) (\d+|[a-z]+) (?:most recent |recent )?orders?\b",
        text,
    )
    if count:
        value = count[1]
        if value.isdecimal():
            return max(1, min(20, int(value)))
        if value in HISTORY_COUNTS:
            return HISTORY_COUNTS[value]
    if re.search(r"\b(?:last|latest|previous|past|recent) order\b", text):
        return 1
    if re.search(
        r"\b(?:orders? history|history of (?:my )?orders|(?:past|previous|recent|my|all|last) orders|what (?:did i|have i) order(?:ed)?)\b",
        text,
    ):
        return 10
    return 0


def format_history(result):
    lines = []
    for order in [result, *result["previous"]]:
        when = datetime.fromtimestamp(
            order["created_at"] / 1000, ZoneInfo("Asia/Kolkata")
        )
        items = ", ".join(f"{d['quantity']} × {d['name']}" for d in order["items"])
        restaurant = order["items"][0]["restaurant"]
        status = order["status"].replace("_", " ").title()
        lines.append(
            f"{when:%d %b %Y, %I:%M %p} IST · {restaurant} · {items} · ₹{order['total']} · {status}"
        )
    return (
        ("Latest order" if len(lines) == 1 else f"Last {len(lines)} orders")
        + "\n"
        + "\n".join(lines)
    )


def confirms_order(text):
    # Match the complete reply: conditional or modified requests are not consent.
    reply = " ".join(text.casefold().strip(" .!").split())
    return bool(
        re.fullmatch(
            r"(?:yes|haan|ha)(?:,? (?:please|(?:please )?(?:place (?:it|(?:(?:my|the) )?order)|confirm(?: delivery| order)?)(?: now)?(?: please)?))?",
            reply,
        )
    )


async def run_turn(text, id, header, emit, repeat=None):
    p, mem, usual = context(id)
    requested_history = history_limit(text)
    issue = location_issue(p)
    if (
        issue
        and not requested_history
        and parse(text).action not in ("track", "cancel", "clear", "decline")
    ):
        return issue
    accepted = confirms_order(text)

    switch_requested = text.lower().strip(" .!") in (
        "switch",
        "switch cart",
        "replace cart",
    )
    # Dataset restaurant names end in a number. Stop before trailing instructions.
    named = re.search(r"\bfrom\s+([a-z][a-z &’'.-]*?\s+\d{1,3})\b", text, re.I)

    # An explicit different city must never be silently replaced by the saved one.
    other_city = next(
        (
            CITY_NAMES[word]
            for word in re.findall(r"\b\w+\b", text.casefold())
            if word in CITY_NAMES and CITY_NAMES[word] != p["city"]
        ),
        None,
    )
    if (
        other_city
        and not requested_history
        and parse(text).action not in ("track", "cancel", "decline", "clear")
    ):
        with Session.begin() as db:
            u = owner(db, id)
            u.pending = None
            u.memory = {k: v for k, v in u.memory.items() if k not in ("key", "switch")}
        return (
            f"Your delivery city is {p['city']}. I can’t deliver between {p['city']} and {other_city}. "
            f"Choose a local restaurant or select a saved address in {other_city}."
        )

    browsing = bool(
        re.search(
            r"\b(?:more|other|different|another) (?:options?|choices?|suggestions?|recommendations?)\b|\b(?:alternatives|what else)\b",
            text,
            re.I,
        )
    )

    async def plan(state):
        if repeat:
            return {"intent": Intent(action="preview")}
        if requested_history:
            return {"intent": Intent(action="history")}
        if browsing:
            return {"intent": Intent(action="search")}
        if accepted or switch_requested:
            return {"intent": Intent(action="preview")}
        intent = parse(text)
        direct = re.fullmatch(
            r"(?:please )?(?:order|get me|add) (?:a |one )?([a-z -]+?) from [a-z &’'.-]+ \d{1,3}(?: right now| place it now| now| please)?[.! ]*",
            text.strip(),
            re.I,
        )
        if (
            direct
            and named
            and intent.action == "search"
            and not re.search(
                r"\b(?:two|three|four|five|without|no|spicy|mild|veg|jain|some|more)\b",
                direct[1],
                re.I,
            )
        ):
            intent.query = direct[1].strip()
            intent.restaurant = named[1]
            return {"intent": intent}
        if os.getenv("GEMINI_API_KEY") and intent.action in ("search", "clarify"):
            from langchain_google_genai import ChatGoogleGenerativeAI

            model = ChatGoogleGenerativeAI(
                model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                temperature=0,
                timeout=20,
                max_retries=1,
            )
            from langchain_google_genai.chat_models import GoogleAPIError

            try:
                result = await model.with_structured_output(
                    Intent, method="function_calling", include_raw=True
                ).ainvoke(
                    [
                        (
                            "system",
                            "Extract a food request. Use search for a specific dish or preference, clarify for ambiguity. Keep query to dish names only. For something spicy use an empty query and min_spice 4. Minutes specify max_eta only. No ordering authority. Do not relax constraints. Return a single short question if needed.",
                        ),
                        ("human", text),
                    ]
                )
            except (GoogleAPIError, TimeoutError, httpx.TimeoutException) as exc:
                if isinstance(exc, GoogleAPIError) and not any(
                    code in str(exc) for code in ("503", "429", "504")
                ):
                    raise
                emit({"notice": "Gemini is busy. Using local food search."})
                return {"intent": intent}
            emit({"usage": result["raw"].usage_metadata or {}})
            parsed = result["parsed"]
            if parsed and parsed.action in ("search", "clarify", "usual"):
                intent = merge_search(intent, parsed)
        if named and intent.action == "search":
            intent.restaurant = named[1]
        return {"intent": intent}

    async with httpx.AsyncClient(
        headers={
            "Authorization": header,
            **(
                {"Host": "localhost:8001"}
                if os.environ["MCP_URL"] == "http://mcp:8001/mcp"
                else {}
            ),
        },
        timeout=30,
    ) as http:
        async with streamable_http_client(os.environ["MCP_URL"], http_client=http) as (
            reader,
            writer,
            _,
        ):
            async with ClientSession(reader, writer) as client:
                await client.initialize()

                async def call(name, **args):
                    result = await client.call_tool(name, args)
                    data = result.structuredContent or {}
                    emit(
                        {
                            "tool": name,
                            "args": {} if name == "place_order" else args,
                            "result": (
                                "blocked"
                                if result.isError
                                else data.get(
                                    "status",
                                    (
                                        len(data["restaurants"])
                                        if "restaurants" in data
                                        else data.get("total", "ok")
                                    ),
                                )
                            ),
                        }
                    )
                    if result.isError:
                        raise ValueError(result.content[0].text.split(": ", 1)[-1])
                    return data

                def describe(c, again=False, filters=None, limit=None):
                    with Session.begin() as db:
                        u = owner(db, id)
                        if not u.pending or u.pending["hash"] != digest(
                            c["confirmation_id"]
                        ):
                            raise ValueError("Cart changed. Preview again.")
                        u.memory = {
                            "key": c["confirmation_id"],
                            "filters": (
                                filters
                                if filters is not None
                                else mem.get("filters", {})
                            ),
                            "limit": limit if filters is not None else mem.get("limit"),
                        }
                    lines = ", ".join(
                        f"{i['quantity']} × {i['name']} from {i['restaurant']} (spice {i['spice_level']}/5)"
                        for i in c["items"]
                    )
                    warning = (
                        "Above your default budget. "
                        if c["total"] > p["budget"]
                        else ""
                    )
                    return (
                        (
                            "Over ₹2,000. Please confirm again. "
                            if again
                            else "Review your cart. "
                        )
                        + lines
                        + f" • ₹{c['total']} • {c['eta_minutes']} min. "
                        + warning
                        + f"\nDeliver to {c['address']}?\n"
                        + "Reply “yes” to place it here or choose Change address."
                    )

                async def refresh_checkout():
                    cart = await call("view_cart")
                    if not cart["items"]:
                        return "Your cart is empty. No new order was placed."
                    preview = await call("preview_order")
                    return "Please check the current details first. " + describe(
                        preview
                    )

                async def act(i):
                    if repeat:
                        await call("add_to_cart", mode="repeat", **repeat.model_dump())
                        return describe(await call("preview_order"), filters={})
                    proposal = mem.get("switch")
                    if switch_requested or (accepted and proposal):
                        if not proposal or proposal["expires"] <= time.time():
                            return "The switch offer expired. Please request the dish again."
                        await call(
                            "add_to_cart",
                            mode="replace_cart",
                            dish_id=proposal["dish_id"],
                            quantity=proposal["quantity"],
                            revision=proposal["revision"],
                        )
                        return describe(
                            await call("preview_order"),
                            filters=proposal["filters"],
                            limit=proposal["limit"],
                        )
                    if accepted:
                        if not mem.get("key"):
                            return await refresh_checkout()
                        try:
                            c = await call("place_order", confirmation_id=mem["key"])
                        except ValueError as error:
                            if "Invalid or expired confirmation" in str(
                                error
                            ) or "Cart changed" in str(error):
                                return await refresh_checkout()
                            raise
                        if c["status"] == "PLACED":
                            return f"Order placed for ₹{c['total']} to {c['address']}. Live tracking is on."
                        return describe(c, True)
                    with Session.begin() as db:
                        u = owner(db, id)
                        u.memory = {
                            k: v
                            for k, v in u.memory.items()
                            if k not in ("key", "switch")
                        }
                    if i.action == "history":
                        try:
                            orders = await call(
                                "track_order", history_limit=requested_history
                            )
                        except ValueError as error:
                            if "No matching order" in str(error):
                                return "You haven’t placed any orders yet."
                            raise
                        return format_history(orders)
                    if named and i.action == "search":
                        # Dataset venue names end in the numeric part of their ID.
                        number = int(named[1].split()[-1])
                        if 1 <= number <= 120:
                            venue = (
                                await call("get_menu", restaurant_id=f"R{number:03d}")
                            )["restaurant"]
                            if (
                                venue["name"].casefold() == named[1].casefold()
                                and venue["city"] != p["city"]
                            ):
                                return (
                                    f"{venue['name']} delivers only in {venue['city']}. "
                                    f"Your delivery city is {p['city']}. Would you like a similar dish in {p['city']}?"
                                )
                    if i.action == "decline":
                        return "Nothing ordered. Your cart is saved."
                    if i.action == "clarify":
                        return i.question or "Which dish or cuisine would you like?"
                    if i.action in ("track", "cancel"):
                        o = await call(i.action + "_order")
                        return "Latest order • " + o["status"]
                    if i.action == "clear":
                        await call("add_to_cart", mode="clear")
                        return "Cart cleared."
                    cart = await call("view_cart")
                    items = cart["items"]
                    if browsing:
                        filters = Filters(**mem.get("filters", {}))
                        current = {item["id"] for item in items}
                        if items:
                            filters.omit = items[-1]["id"]
                        if filters.max_price is None:
                            filters.max_price = p["budget"]
                        results = await call(
                            "search_restaurants",
                            **filters.model_dump(exclude_defaults=True),
                        )
                        options = [
                            r["match"]
                            for r in results["restaurants"]
                            if r["match"]["id"] not in current
                        ]
                        if not options:
                            return "No other matches for these filters. Your cart is unchanged. Try a different cuisine?"
                        return (
                            "Your cart is unchanged. Other options include "
                            + "; ".join(
                                f"{d['name']} from {d['restaurant']} (₹{d['price']}, {d['eta_minutes']} min)"
                                for d in options[:3]
                            )
                            + "."
                        )
                    if i.action == "preview":
                        return (
                            describe(await call("preview_order"))
                            if items
                            else "What would you like to add?"
                        )
                    editing = i.action in ("quantity", "swap")
                    old = next(
                        (a for a in items if i.query and i.query in a["name"].lower()),
                        items[-1] if items else None,
                    )
                    if editing and (
                        not old
                        or (len(items) > 1 and not i.query)
                        or (i.query and i.query not in old["name"].lower())
                    ):
                        return "Which dish do you mean?"
                    f = Filters(**mem.get("filters", {})) if editing else Filters()
                    limit = mem.get("limit") if editing else i.max_total
                    q = i.quantity
                    if not 1 <= q <= 99:
                        return "How many portions between 1 and 99?"
                    if i.action == "quantity":
                        if not re.search(r"\d|two|do plate", text.lower()):
                            return "How many portions would you like?"
                        if (
                            limit
                            and cart["total"] + (q - old["quantity"]) * old["price"]
                            > limit
                        ):
                            return "That exceeds your requested budget. What limit should I use?"
                        await call(
                            "add_to_cart",
                            mode="set",
                            dish_id=old["id"],
                            quantity=q,
                            revision=cart["revision"],
                        )
                        return describe(await call("preview_order"))
                    if i.action == "swap":
                        if not re.search("less spicy|milder|kam spicy", text.lower()):
                            return "Which replacement would you like, or should I choose something milder?"
                        q = old["quantity"]
                        f.query = ""
                        f.cuisine = ""
                        f.omit = old["id"]
                        f.min_spice = 1
                        f.max_spice = old["spice_level"] - 1
                    else:
                        f = Filters(
                            query=i.query,
                            cuisine=i.cuisine,
                            diet=i.diet,
                            exclude=i.exclude,
                            min_spice=i.min_spice,
                            max_spice=i.max_spice,
                            light=i.light,
                            max_eta=i.max_eta,
                        )
                    if i.action == "usual":
                        if not usual:
                            return "No past orders yet. What dish would you like?"
                        f.restaurant_id = usual["restaurant_id"]
                        f.query = usual["name"]
                    if i.restaurant:
                        f.query = re.sub(r"\bchili\b", "chilli", f.query, flags=re.I)
                    switching = bool(
                        items
                        and i.restaurant
                        and i.restaurant.casefold() != items[0]["restaurant"].casefold()
                    )
                    if items and not switching and (len(items) > 1 or not editing):
                        f.restaurant_id = items[0]["restaurant_id"]
                    remaining = (
                        (limit or p["budget"])
                        - (0 if switching else cart["total"])
                        + (old["quantity"] * old["price"] if editing else 0)
                    )
                    f.max_price = (
                        remaining // q if limit is not None or q == 1 else p["budget"]
                    )
                    matches = (
                        await call(
                            "search_restaurants", **f.model_dump(exclude_defaults=True)
                        )
                    )["restaurants"]
                    if i.restaurant:
                        matches = [
                            m
                            for m in matches
                            if m["name"].lower() == i.restaurant.lower()
                        ]
                        if not matches:
                            return "No eligible match at that restaurant with these filters. Would you like to try another dish or budget?"
                    if not matches:
                        return "No safe local match for those filters. Would you like a different dish or budget?"
                    dish = matches[0]["match"]
                    if switching:
                        with Session.begin() as db:
                            u = owner(db, id)
                            if u.revision != cart["revision"]:
                                return "Your cart changed. Please review it again."
                            u.pending = None
                            u.memory = {
                                **u.memory,
                                "switch": {
                                    "dish_id": dish["id"],
                                    "quantity": q,
                                    "revision": cart["revision"],
                                    "expires": time.time() + 300,
                                    "filters": f.model_dump(exclude_defaults=True),
                                    "limit": limit,
                                },
                            }
                        return (
                            f"Replace your {items[0]['restaurant']} cart (₹{cart['total']}) with "
                            f"{q} × {dish['name']} from {dish['restaurant']} for ₹{q*dish['price']} "
                            f"({dish['eta_minutes']} min)? Reply “switch” to review the new cart or “no” to keep yours."
                        )
                    await call(
                        "add_to_cart",
                        dish_id=dish["id"],
                        quantity=q,
                        mode="replace" if editing else "add",
                        replace_id=old["id"] if editing else "",
                        revision=cart["revision"],
                    )
                    return describe(
                        await call("preview_order"),
                        filters=f.model_dump(exclude_defaults=True),
                        limit=limit,
                    )

                async def execute(state):
                    try:
                        return {"response": await act(state["intent"])}
                    except ValueError as e:
                        return {"response": str(e)}

                graph = StateGraph(State)
                graph.add_node("interpret", plan)
                graph.add_node("order", execute)
                graph.add_edge(START, "interpret")
                graph.add_edge("interpret", "order")
                graph.add_edge("order", END)
                return (await graph.compile().ainvoke({"text": text}))["response"]


async def stream(text, id, header, repeat=None):
    queue = asyncio.Queue()

    async def work():
        try:
            reply = await run_turn(text, id, header, queue.put_nowait, repeat)
            for word in re.findall(r"\S+\s*", reply):
                queue.put_nowait({"word": word})
                await asyncio.sleep(float(os.getenv("WORD_DELAY", "0.02")))
        except Exception as e:
            import logging

            logging.exception("Genie turn failed")
            queue.put_nowait(
                {
                    "error": "Could not complete this turn. Check the model and MCP services."
                }
            )
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(work())
    try:
        while (event := await queue.get()) is not None:
            yield json.dumps(event) + "\n"
    finally:
        task.cancel()
