import asyncio, inspect, json, os
from contextlib import asynccontextmanager, suppress
from typing import get_args
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import FastAPI, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import create_model
from sqlalchemy.exc import IntegrityError
from .db import *
from .commerce import actor, tools, summary, latest, receipt, invalidate, advance
from .schemas import *
from .agent import stream, confirms_order
from . import groups
from .recommendations import recommend
from .addresses import NewAddress, as_profile, book, location, replace_profile


def simulate():
    with Session.begin() as db:
        for o in db.scalars(
            select(Order)
            .where(Order.status.notin_(["DELIVERED", "CANCELLED"]))
            .with_for_update(skip_locked=True)
        ):
            advance(o)


async def loop():
    while True:
        await asyncio.sleep(2)
        await asyncio.to_thread(simulate)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="Twiggy Commerce",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
hasher = PasswordHasher()


class Credentials(Strict):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=128)


class Registration(Credentials):
    profile: Profile


class RepeatRequest(Strict):
    order_id: str = Field(min_length=1, max_length=64)
    revision: int = Field(ge=0)
    allow_replace: bool = False


class Chat(Strict):
    repeat: RepeatRequest | None = None
    message: str = Field(min_length=1, max_length=500)


@app.exception_handler(ValueError)
async def error(req, exc):
    return JSONResponse({"detail": str(exc)}, 400)


def auth(authorization: str = Header("")):
    try:
        return identify(authorization)
    except ValueError as exc:
        raise HTTPException(401, str(exc))


@app.get("/api/options")
def options():
    return dict(
        cities=list(CENTERS), allergens=get_args(Allergen), diets=get_args(Diet)
    )


def register(p, email=None, password=None):
    try:
        with Session.begin() as db:
            u = User(email=email, password=password, profile=p.model_dump())
            db.add(u)
            db.flush()
            return {"token": token(u)}
    except IntegrityError:
        raise HTTPException(409, "Account already exists")


@app.post("/api/eval/token")
def evaluate(p: Profile):
    return register(p)


@app.post("/api/signup")
def signup(a: Registration):
    return register(a.profile, a.email.lower(), hasher.hash(a.password))


@app.post("/api/login")
def login(a: Credentials):
    with Session() as db:
        u = db.scalar(select(User).where(User.email == a.email.lower()))
        try:
            if u and hasher.verify(u.password, a.password):
                return {"token": token(u)}
        except VerifyMismatchError:
            pass
        raise HTTPException(401, "Incorrect email or password")


@app.get("/api/profile")
def profile(id=Depends(auth)):
    with Session() as db:
        return as_profile(owner(db, id).profile)


@app.put("/api/profile")
def edit(p: Profile, id=Depends(auth)):
    with Session.begin() as db:
        u = owner(db, id)
        u.profile = replace_profile(u.profile, p.model_dump())
        u.cart = {}
        invalidate(u)
        return as_profile(u.profile)


def address_list(entries):
    return [{**entry, "issue": location_issue(entry)} for entry in entries]


@app.get("/api/addresses")
def addresses(id=Depends(auth)):
    with Session() as db:
        return address_list(book(owner(db, id).profile))


def activate(u, entries, clear_cart):
    active = entries[0]
    issue = location_issue(active)
    if issue:
        raise HTTPException(422, issue)
    if active["city"] != u.profile["city"] and u.cart:
        if not clear_cart:
            raise HTTPException(409, "Changing cities clears your cart. Continue?")
        u.cart = {}
    if active["city"] != u.profile["city"]:
        u.profile = {**u.profile, "_group": None}
    u.profile = {**u.profile, **location(active), "addresses": entries}
    invalidate(u)
    return {"profile": as_profile(u.profile), "addresses": address_list(entries)}


@app.post("/api/addresses")
def add_address(address: NewAddress, clear_cart: bool = False, id=Depends(auth)):
    with Session.begin() as db:
        u = owner(db, id)
        entries = book(u.profile)
        entry = address.entry()
        if any(
            e["city"] == entry["city"]
            and e["address"].casefold() == entry["address"].casefold()
            for e in entries
        ):
            raise HTTPException(409, "This address is already saved.")
        return activate(u, [entry, *entries], clear_cart)


@app.put("/api/addresses/{address_id}")
def edit_address(
    address_id: str, address: NewAddress, clear_cart: bool = False, id=Depends(auth)
):
    with Session.begin() as db:
        u = owner(db, id)
        entries = list(book(u.profile))
        index = next((i for i, e in enumerate(entries) if e["id"] == address_id), None)
        if index is None:
            raise HTTPException(404, "Address not found.")
        entry = {**address.entry(), "id": address_id}
        if any(
            e["id"] != address_id
            and e["city"] == entry["city"]
            and e["address"].casefold() == entry["address"].casefold()
            for e in entries
        ):
            raise HTTPException(409, "This address is already saved.")
        old = entries[index]
        if old["city"] == entry["city"] and old["address"] == entry["address"]:
            entry.update(lat=old["lat"], lng=old["lng"])
        entries[index] = entry
        if index == 0:
            return activate(u, entries, clear_cart)
        u.profile = {**u.profile, "addresses": entries}
        return {"profile": as_profile(u.profile), "addresses": address_list(entries)}


@app.post("/api/addresses/{address_id}/select")
def select_address(address_id: str, clear_cart: bool = False, id=Depends(auth)):
    with Session.begin() as db:
        u = owner(db, id)
        entries = book(u.profile)
        chosen = next((a for a in entries if a["id"] == address_id), None)
        if not chosen:
            raise HTTPException(404, "Address not found.")
        return activate(
            u, [chosen, *[e for e in entries if e["id"] != address_id]], clear_cart
        )


def expose(name, fn):
    sig = inspect.signature(fn)
    model = create_model(
        name + "Input",
        __base__=Strict,
        **{
            k: (
                v.annotation,
                ... if v.default is inspect.Parameter.empty else v.default,
            )
            for k, v in sig.parameters.items()
        }
    )

    def endpoint(body: model, id=Depends(auth)):
        ctx = actor.set(id)
        try:
            return fn(**body.model_dump())
        finally:
            actor.reset(ctx)

    app.post("/api/" + name, name=name, response_model=sig.return_annotation)(endpoint)


for name, fn in tools.items():
    expose(name, fn)


def state(id, link=None):
    with Session.begin() as db:
        u = owner(db, id)
        o = latest(db, u)
        cart = summary(db, u)
        return json.dumps(
            {
                "cart": cart.model_dump(),
                "group": groups.shared(db, u, cart, link),
                "order": receipt(o).model_dump() if o else None,
            }
        )


@app.get("/api/events")
async def events(
    request: Request,
    id=Depends(auth),
    x_group_invite: str | None = Header(None, max_length=1024),
):
    async def generate():
        previous = ""
        while not await request.is_disconnected():
            current = await asyncio.to_thread(state, id, x_group_invite)
            yield (
                "data: " + current if current != previous else ": keepalive"
            ) + "\n\n"
            previous = current
            await asyncio.sleep(1.5)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


@app.post("/api/chat/new")
def new_chat(id=Depends(auth)):
    with Session.begin() as db:
        u = owner(db, id)
        u.pending = None
        u.memory = {}
        return {"reset": True}


@app.post("/api/chat")
async def chat(a: Chat, request: Request, id=Depends(auth)):
    link = request.headers.get("x-group-invite")
    if link and confirms_order(a.message):
        raise HTTPException(
            409, "Use Move my cart to group. Only the host confirms the shared order."
        )
    return StreamingResponse(
        stream(a.message, id, request.headers["authorization"], a.repeat),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no"},
    )


@app.post("/api/group/invite")
def invite(id=Depends(auth)):
    return groups.start(id)


@app.post("/api/group/contribute")
def contribute(body: groups.Contribution, id=Depends(auth)):
    return groups.contribute(body, id)


@app.post("/api/group/close")
def close_group(id=Depends(auth)):
    return groups.close(id)


@app.get("/api/recommendations")
def recommendations(restaurant_id: str = "", id=Depends(auth)):
    return recommend(id, restaurant_id)
