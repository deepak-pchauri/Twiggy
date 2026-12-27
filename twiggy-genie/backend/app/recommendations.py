"""Rank only live, eligible menu items. Weather is optional and city-level."""

import math, time
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo
import httpx
from sqlalchemy import select
from .commerce import item, summary
from .db import Session, Restaurant, Dish, Order, User
from .schemas import CENTERS

_cache = {}


def weather(city):
    now = time.monotonic()
    expiry, data = _cache.get(city, (0, None))
    if now < expiry:
        return data
    lat, lng = CENTERS[city]
    try:
        response = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lng,
                "current": "temperature_2m,precipitation",
            },
            timeout=3,
        )
        current = response.raise_for_status().json()["current"]
        temp = float(current["temperature_2m"])
        rain = float(current["precipitation"])
        if not math.isfinite(temp + rain):
            raise ValueError
        data = dict(
            temp=round(temp),
            condition=(
                "Rain"
                if rain > 0
                else "Hot" if temp >= 30 else "Cool" if temp < 20 else "Mild"
            ),
        )
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        data = None
    _cache[city] = (now + (900 if data else 60), data)
    return data


def meal_at(hour):
    if hour < 5 or hour >= 22:
        return "Late night", ("dosa", "roll", "rice", "noodles", "khichdi")
    if hour < 11:
        return "Breakfast", ("idli", "dosa", "upma", "vada", "paratha")
    if hour < 16:
        return "Lunch", ("thali", "biryani", "rice", "bowl", "salad")
    if hour < 19:
        return "Evening snacks", ("chaat", "puri", "pav", "roll", "vada")
    return "Dinner", ("biryani", "paneer", "dal", "curry", "khichdi")


def rank(dishes, history, hour, conditions):
    meal, keywords = meal_at(hour)
    favorite = Counter(
        i["name"].lower().split(" (")[0] for o in history for i in o["items"]
    )
    venues = Counter(i["restaurant_id"] for o in history for i in o["items"])
    weather_terms = {
        "Hot": ("salad", "fruit", "rasmalai", "chaat"),
        "Cool": ("dal", "curry", "biryani", "khichdi"),
        "Rain": ("pav", "vada", "manchurian", "noodles", "dosa", "biryani"),
    }
    condition = conditions["condition"] if conditions else None
    ranked = []
    for i in dishes:
        base = i.name.lower().split(" (")[0]
        score = i.rating - i.eta_minutes / 50
        reasons = []
        if favorite[base]:
            score += min(4, 1.5 + favorite[base] * 0.6)
            reasons.append("Ordered before")
        if venues[i.restaurant_id]:
            score += min(1.4, venues[i.restaurant_id] * 0.45)
            if not favorite[base]:
                reasons.append("Familiar restaurant")
        if any(w in base for w in keywords):
            score += 2
            reasons.append(meal + " pick")
        if any(w in base for w in weather_terms.get(condition, ())):
            score += 2.5
            reasons.append(
                {
                    "Hot": "Light for hot weather",
                    "Cool": "Cool-weather pick",
                    "Rain": "Rainy-day pick",
                }[condition]
            )
        ranked.append((score, base, i, reasons or ["Local pick"]))
    choices = {}
    for _, base, i, reasons in sorted(
        ranked, key=lambda row: (-row[0], row[2].price, row[2].id)
    ):
        if base not in choices:
            choices[base] = dict(**i.model_dump(), reasons=reasons)
        if len(choices) == 3:
            break
    return meal, list(choices.values())


def recommend(id, restaurant_id=""):
    with Session() as db:
        user = db.get(User, id)
        if not user:
            raise ValueError("Unknown account")
        p = user.profile
        cart = summary(db, user)
        history = db.scalars(
            select(Order.snapshot)
            .where(Order.user_id == id, Order.status != "CANCELLED")
            .order_by(Order.created.desc())
            .limit(20)
        ).all()
        stmt = (
            select(Restaurant.data, Dish.data)
            .join(Dish)
            .where(Restaurant.city == p["city"])
        )
        if cart.items:
            stmt = stmt.where(Restaurant.id == cart.items[0].restaurant_id)
        if restaurant_id:
            stmt = stmt.where(Restaurant.id == restaurant_id)
        remaining = (
            min(p["budget"], user.memory.get("limit") or p["budget"]) - cart.total
        )
        candidates = []
        for r, d in db.execute(stmt):
            i = item(d, r, p)
            if i.eligible and i.price <= remaining:
                candidates.append(i)
    conditions = weather(p["city"])
    meal, choices = rank(
        candidates, history, datetime.now(ZoneInfo("Asia/Kolkata")).hour, conditions
    )
    return dict(
        city=p["city"],
        meal=meal,
        weather=conditions,
        choices=choices,
        revision=cart.revision,
    )
