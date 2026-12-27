import time, math, secrets, hashlib
from contextvars import ContextVar
from functools import wraps
from sqlalchemy import select
from .db import Session, Restaurant, Dish, Order, owner
from .schemas import *

actor = ContextVar("actor")
tools = {}


def tool(fn):
    @wraps(fn)
    def execute(*args, **kwargs):
        with Session.begin() as db:
            user = owner(db, actor.get())
            return fn(*args, **kwargs, _db=db, _user=user)

    import inspect

    sig = inspect.signature(fn)
    execute.__signature__ = sig.replace(
        parameters=[p for k, p in sig.parameters.items() if not k.startswith("_")]
    )
    execute.__annotations__ = {
        k: v for k, v in fn.__annotations__.items() if not k.startswith("_")
    }
    tools[fn.__name__] = execute
    return execute


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def safe(d, diet):
    return (
        diet in (None, "nonveg")
        or (diet == "eggetarian" and d["veg_type"] != "nonveg")
        or (d["veg_type"] == "veg" and (diet != "jain" or d["jain_friendly"]))
    )


def travel(r, p):
    a, b = CENTERS[p["city"]] if p["lat"] is None else (p["lat"], p["lng"])
    x, y, z, w = map(math.radians, (a, b, r["lat"], r["lng"]))
    h = (
        math.sin((z - x) / 2) ** 2
        + math.cos(x) * math.cos(z) * math.sin((w - y) / 2) ** 2
    )
    return math.ceil(2 * 6371 * math.asin(math.sqrt(min(h, 1))) * 60 / 25)


def item(d, r, p, q=1):
    eligible = (
        r["is_open"]
        and r["city"] == p["city"]
        and not location_issue(p)
        and safe(d, p["diet"])
        and not set(p["allergens"]).intersection(d["allergens"])
    )
    return Item(
        **d,
        restaurant=r["name"],
        cuisine=r["cuisine"],
        quantity=q,
        eta_minutes=d["prep_minutes"] + travel(r, p),
        eligible=eligible,
    )


def fits(i, f):
    return (
        i.eligible
        and safe(i.model_dump(), f.diet)
        and (not f.veg or i.veg_type == "veg")
        and not set(i.allergens).intersection(f.exclude)
        and (f.max_eta is None or i.eta_minutes <= f.max_eta)
        and (f.max_price is None or i.price <= f.max_price)
        and f.min_spice <= i.spice_level <= f.max_spice
    )


@tool
def search_restaurants(
    query: str = "",
    cuisine: str = "",
    veg: bool = False,
    max_price: int | None = None,
    min_rating: float = 0,
    max_eta: int | None = None,
    min_spice: int = 1,
    max_spice: int = 5,
    diet: Diet | None = None,
    exclude: list[Allergen] = [],
    restaurant_id: str = "",
    omit: str = "",
    light: bool = False,
    *,
    _db,
    _user,
) -> Results:
    """Find open local restaurants with best eligible dish each. Prices in INR, ETA in minutes."""
    f = Filters(**{k: v for k, v in locals().items() if not k.startswith("_")})
    p = _user.profile
    best = {}
    for r, d in _db.execute(
        select(Restaurant.data, Dish.data)
        .join(Dish)
        .where(Restaurant.city == p["city"])
        .order_by(Dish.id)
    ):
        if (
            not r["is_open"]
            or r["rating"] < min_rating
            or restaurant_id
            and r["id"] != restaurant_id
            or d["id"] == omit
        ):
            continue
        if (
            cuisine.lower() not in r["cuisine"].lower()
            or query.lower() not in (r["name"] + " " + d["name"]).lower()
        ):
            continue
        if light and not any(
            w in d["name"].lower()
            for w in ("salad", "sprouts", "upma", "idli", "khichdi")
        ):
            continue
        i = item(d, r, p)
        if fits(i, f) and (
            r["id"] not in best or i.rating > best[r["id"]].match.rating
        ):
            best[r["id"]] = Match(**r, match=i, eta_minutes=i.eta_minutes)
    return Results(
        restaurants=sorted(
            best.values(), key=lambda m: (-m.match.rating, -m.rating, m.match.price)
        )
    )


@tool
def get_menu(restaurant_id: str, *, _db, _user) -> Menu:
    """Read a menu including dietary eligibility and travel estimates."""
    r = _db.get(Restaurant, restaurant_id)
    require(r, "Unknown restaurant")
    return Menu(
        restaurant=r.data,
        dishes=[
            item(d.data, r.data, _user.profile)
            for d in _db.scalars(
                select(Dish)
                .where(Dish.restaurant_id == restaurant_id)
                .order_by(Dish.id)
            )
        ],
    )


def summary(db, u):
    items = []
    for id, q in u.cart.items():
        d = db.get(Dish, id)
        require(d, "Unknown dish")
        items.append(
            item(d.data, db.get(Restaurant, d.restaurant_id).data, u.profile, q)
        )
    return Cart(
        items=items,
        total=sum(i.price * i.quantity for i in items),
        eta_minutes=max((i.eta_minutes for i in items), default=0),
        revision=u.revision,
    )


def invalidate(u):
    u.pending = None
    u.revision += 1
    u.memory = {}


@tool
def add_to_cart(
    dish_id: str = "",
    quantity: int = 1,
    mode: Literal[
        "add", "set", "replace", "replace_cart", "clear", "remove", "repeat"
    ] = "add",
    replace_id: str = "",
    order_id: str = "",
    allow_replace: bool = False,
    revision: int | None = None,
    *,
    _db,
    _user,
) -> Cart:
    """Add portions, set absolute quantity, swap replace_id, remove or clear. Use replace_cart with current revision only after approval to switch restaurants. Repeat restores an owned order by order_id using current prices and requires revision and explicit replace_cart consent for nonempty carts."""
    u = _user
    require(revision is None or revision == u.revision, "Cart changed. Review again.")
    cart = dict(u.cart)
    if mode == "repeat":
        require(
            revision is not None and order_id,
            "Select an order and review the current cart.",
        )
        require(not cart or allow_replace, "Confirm replacing the existing cart first.")
        group = u.profile.get("_group")
        require(
            not (group and group["exp"] > time.time() and group["guests"]),
            "Close the shared order before replacing friends’ contributions.",
        )
        previous = latest(_db, u, order_id)
        require(previous, "No matching order")
        cart = {line["id"]: line["quantity"] for line in previous.snapshot["items"]}
        require(
            cart and all(1 <= q <= 99 for q in cart.values()),
            "Invalid past quantities.",
        )
    elif mode == "clear":
        cart = {}
    elif mode == "remove":
        require(dish_id in cart, "Unknown line")
        del cart[dish_id]
    else:
        if mode == "replace_cart":
            require(revision is not None, "Review the current cart before switching.")
            cart = {}
        if mode == "replace":
            require(replace_id in cart, "Select a dish to replace")
            del cart[replace_id]
        dish = _db.get(Dish, dish_id)
        require(dish, "Unknown dish")
        restaurant = _db.get(Restaurant, dish.restaurant_id)
        require(
            restaurant.city == u.profile["city"],
            f"{restaurant.data['name']} delivers only in {restaurant.city}. Your delivery city is {u.profile['city']}.",
        )
        issue = location_issue(u.profile)
        if issue:
            raise ValueError(issue)
        require(1 <= quantity <= 99, "Quantity must be 1–99")
        cart[dish_id] = quantity + (0 if mode == "set" else cart.get(dish_id, 0))
        require(cart[dish_id] <= 99, "Too many portions")
    # Host edits remove host units first, then guest units. Never resurrect
    # removed contributions when the host adds the same dish later.
    group = u.profile.get("_group")
    if group:
        remaining = cart.copy()
        guests = {}
        for person_id, person in group["guests"].items():
            lines = {}
            for key, qty in person["items"].items():
                kept = min(qty, remaining.get(key, 0))
                if kept:
                    remaining[key] -= kept
                    lines[key] = kept
            if lines:
                guests[person_id] = {**person, "items": lines}
        u.profile = {**u.profile, "_group": {**group, "guests": guests}}
    u.cart = cart
    invalidate(u)
    c = summary(_db, u)
    require(
        all(i.eligible for i in c.items),
        "Dish blocked by city, closure, diet or allergy",
    )
    require(
        len({i.restaurant_id for i in c.items}) <= 1,
        "Clear the cart before changing restaurants.",
    )
    return c


@tool
def view_cart(*, _db, _user) -> Cart:
    """Read your cart."""
    return summary(_db, _user)


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def reviewed(db, u):
    issue = location_issue(u.profile)
    if issue:
        raise ValueError(issue)
    c = summary(db, u)
    require(c.items and all(i.eligible for i in c.items), "Cart empty or unavailable")
    return dict(
        **c.model_dump(), address=u.profile["address"] + ", " + u.profile["city"]
    )


def issue(u, snapshot, second=False):
    key = secrets.token_urlsafe(32)
    u.pending = {
        "hash": digest(key),
        "expires": int(time.time()) + 300,
        "second": second,
        "snapshot": snapshot,
    }
    return key


@tool
def preview_order(*, _db, _user) -> Preview:
    """Show the full address and total. Ask the user to confirm delivery there before place_order."""
    c = reviewed(_db, _user)
    return Preview(
        **c,
        confirmation_id=issue(_user, c),
        expires_at=_user.pending["expires"],
        requires_second_confirmation=c["total"] > 2000,
    )


@tool
def place_order(confirmation_id: str, *, _db, _user) -> Receipt:
    """Requires explicit approval. For REQUIRES_SECOND_CONFIRMATION ask again with the returned new ID."""
    u = _user
    p = u.pending
    require(
        p and p["hash"] == digest(confirmation_id) and p["expires"] > time.time(),
        "Invalid or expired confirmation. Preview again.",
    )
    c = reviewed(_db, u)
    require(c == p["snapshot"], "Cart changed. Preview again.")
    if c["total"] > 2000 and not p["second"]:
        return Receipt(
            **c,
            status="REQUIRES_SECOND_CONFIRMATION",
            confirmation_id=issue(u, c, True),
        )
    o = Order(
        user_id=u.id,
        confirmation=p["hash"],
        snapshot=c,
        created=time.time_ns() // 1000000,
    )
    _db.add(o)
    u.cart = {}
    u.profile = {**u.profile, "_group": None}
    invalidate(u)
    _db.flush()
    return receipt(o)


STATES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def advance(o):
    if o.status != "CANCELLED":
        o.status = STATES[
            max(0, min(4, (time.time_ns() // 1000000 - o.created) // 15000))
        ]


def receipt(o):
    return Receipt(**o.snapshot, status=o.status, order_id=o.id, created_at=o.created)


def latest(db, u, id=""):
    stmt = select(Order).where(Order.user_id == u.id)
    if id:
        stmt = stmt.where(Order.id == id)
    o = db.scalar(stmt.order_by(Order.created.desc()).limit(1).with_for_update())
    if o:
        advance(o)
    return o


@tool
def track_order(order_id: str = "", history_limit: int = 1, *, _db, _user) -> Tracking:
    """Track one order or return the latest and previous orders (1–20 total), newest first."""
    require(1 <= history_limit <= 20, "Request between 1 and 20 orders")
    stmt = select(Order).where(Order.user_id == _user.id)
    if order_id:
        stmt = stmt.where(Order.id == order_id)
    rows = _db.scalars(
        stmt.order_by(Order.created.desc(), Order.id.desc())
        .limit(history_limit)
        .with_for_update()
    ).all()
    require(rows, "No matching order")
    for row in rows:
        advance(row)
    return Tracking(
        **receipt(rows[0]).model_dump(), previous=[receipt(o) for o in rows[1:]]
    )


@tool
def cancel_order(order_id: str = "", *, _db, _user) -> Receipt:
    """Cancel an order before preparation, default latest."""
    o = latest(_db, _user, order_id)
    require(o and o.status in STATES[:2], "No cancellable order")
    o.status = "CANCELLED"
    return receipt(o)
