"""Group state is private JSONB on the host, locked together with their cart."""

import os, time, jwt
from copy import deepcopy
from pydantic import Field

from .db import Session, owner, uid
from .schemas import Strict
from .commerce import invalidate, summary, require


class Contribution(Strict):
    invite: str = Field(max_length=1024)
    name: str = Field("Guest", min_length=1, max_length=32)
    revision: int | None = None


def active(user):
    group = user.profile.get("_group")
    return group if group and group["exp"] > time.time() else None


def signed(host, group):
    return jwt.encode(
        dict(host=host, nonce=group["nonce"], exp=group["exp"], aud="group"),
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )


def decode(link):
    try:
        return jwt.decode(
            link,
            os.environ["JWT_SECRET"],
            algorithms=["HS256"],
            audience="group",
            options={"require": ["host", "nonce", "exp"]},
        )
    except jwt.InvalidTokenError:
        raise ValueError("Invalid or expired group link.")


def start(id):
    with Session.begin() as db:
        u = owner(db, id)
        group = active(u) or dict(nonce=uid(), exp=int(time.time()) + 3600, guests={})
        u.profile = {**u.profile, "_group": group}
        return {"invite": signed(id, group)}


def close(id):
    with Session.begin() as db:
        u = owner(db, id)
        u.profile = {**u.profile, "_group": None}
        return {"closed": True}


def validate(host, guest, claims):
    group = active(host)
    require(group and group["nonce"] == claims["nonce"], "This group has closed.")
    require(
        host.profile["city"] == guest.profile["city"],
        "Group orders require the same delivery city.",
    )
    return group


def public_cart(host, cart, group, viewer):
    # Never expose host profile, user IDs, approval, or private order history.
    remaining = {i.id: i.quantity for i in cart.items}
    participants = []

    def add(name, quantities, mine):
        lines = []
        for i in cart.items:
            count = min(remaining[i.id], quantities.get(i.id, 0))
            if count:
                lines.append(dict(name=i.name, quantity=count, total=count * i.price))
                remaining[i.id] -= count
        if lines or name == "Host":
            participants.append(
                dict(
                    name=name,
                    mine=mine,
                    items=lines,
                    total=sum(i["total"] for i in lines),
                )
            )

    for key, g in group["guests"].items():
        add(g["name"], g["items"], key == viewer)
    add("Host", remaining.copy(), host.id == viewer)
    participants.insert(0, participants.pop())
    restaurant = cart.items[0] if cart.items else None
    return dict(
        host=viewer == host.id,
        expires=group["exp"],
        participants=participants,
        restaurant=restaurant.restaurant if restaurant else None,
        restaurant_id=restaurant.restaurant_id if restaurant else None,
        city=host.profile["city"],
        total=cart.total,
        revision=cart.revision,
    )


def shared(db, viewer, cart, link):
    try:
        if link:
            claims = decode(link)
            from .db import User

            host = db.get(User, claims["host"])
            require(host, "Group unavailable.")
            group = validate(host, viewer, claims)
            return public_cart(host, summary(db, host), group, viewer.id)
        group = active(viewer)
        if group:
            return public_cart(viewer, cart, group, viewer.id)
    except ValueError as err:
        return {"error": str(err)}


def contribute(body, id):
    claims = decode(body.invite)
    host = claims["host"]
    require(host != id, "Share this link with another user.")
    with Session.begin() as db:
        users = {key: owner(db, key) for key in sorted([host, id])}
        u, g = users[host], users[id]
        group = deepcopy(validate(u, g, claims))
        require(not active(g), "Close your own group before contributing.")
        require(
            body.revision is None or body.revision == g.revision,
            "Your cart changed. Review and retry.",
        )
        guest = summary(db, g)
        require(
            guest.items and all(i.eligible for i in guest.items),
            "Choose eligible food first.",
        )
        require(body.name.casefold() != "host", "Choose another display name.")
        names = {v["name"].casefold() for k, v in group["guests"].items() if k != id}
        name = body.name
        index = 2
        while name.casefold() in names:
            name = f"{body.name} {index}"
            index += 1
        person = group["guests"].setdefault(id, dict(name=name, items={}))
        person["name"] = name
        quantities = person["items"]
        cart = dict(u.cart)
        for k, q in g.cart.items():
            cart[k] = cart.get(k, 0) + q
            quantities[k] = quantities.get(k, 0) + q
        u.cart = cart
        c = summary(db, u)
        require(
            len({i.restaurant_id for i in c.items}) == 1,
            "Choose dishes from the group's restaurant.",
        )
        require(
            all(i.eligible and i.quantity <= 99 for i in c.items),
            "Dishes do not meet group restrictions or quantity limits.",
        )
        u.profile = {**u.profile, "_group": group}
        invalidate(u)
        g.cart = {}
        invalidate(g)
        return {"added": len(guest.items)}
