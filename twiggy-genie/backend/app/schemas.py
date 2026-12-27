import math
import re
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator

Diet = Literal["veg", "jain", "nonveg", "eggetarian"]
Allergen = Literal["peanut", "tree_nut", "dairy", "gluten", "soy", "shellfish", "egg"]
CENTERS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.076, 72.8777),
    "Delhi": (28.6139, 77.209),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
    "Hyderabad": (17.385, 78.4867),
}


CITY_NAMES = {city.casefold(): city for city in CENTERS}
CITY_NAMES.update(
    {
        "bangalore": "Bengaluru",
        "bombay": "Mumbai",
        "madras": "Chennai",
        "new delhi": "Delhi",
    }
)


def delivery_issue(address, city):
    # Only detect explicit city names. This does not geocode arbitrary addresses.
    parts = re.findall(r"\b[\w]+\b", address.casefold())
    for part in parts:
        other = CITY_NAMES.get(part)
        if other and other != city:
            return (
                f"Your address mentions {other}, but your selected city is {city}. "
                f"Should I deliver to {other} or {city}? Choose a matching address under Home before ordering."
            )
    if (
        not parts
        or all(part in CITY_NAMES for part in parts)
        or " ".join(parts) in CITY_NAMES
    ):
        return "Please add a street or building and area under Home before ordering."
    return None


def location_issue(profile):
    city = profile["city"]
    issue = delivery_issue(profile["address"], city)
    if issue or profile.get("lat") is None:
        return issue
    # Detect conflicting coordinates among the six supported city centres.
    lat, lng = profile["lat"], profile["lng"]

    def distance(name):
        a, b = CENTERS[name]
        return (a - lat) ** 2 + ((b - lng) * math.cos(math.radians(lat))) ** 2

    nearest = min(CENTERS, key=distance)
    if nearest != city:
        return (
            f"Coordinates are closer to {nearest} than {city}. Check the delivery city."
        )
    return None


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Profile(Strict):
    city: str
    diet: Diet
    allergens: list[Allergen] = []
    budget: int = Field(500, gt=0)
    address: str = Field("City centre", min_length=1, max_length=200)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @model_validator(mode="after")
    def valid(self):
        if self.city not in CENTERS or (self.lat is None) != (self.lng is None):
            raise ValueError(
                "Select a supported city and supply both coordinates or neither"
            )
        issue = location_issue(self.model_dump())
        if issue:
            raise ValueError(issue)
        return self


class Filters(Strict):
    query: str = ""
    cuisine: str = ""
    veg: bool = False
    diet: Diet | None = None
    exclude: list[Allergen] = []
    max_price: int | None = None
    min_rating: float = 0
    max_eta: int | None = None
    min_spice: int = 1
    max_spice: int = 5
    restaurant_id: str = ""
    omit: str = ""
    light: bool = False


class Item(BaseModel):
    id: str
    name: str
    restaurant_id: str
    restaurant: str
    cuisine: str
    price: int
    rating: float
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    prep_minutes: int
    eta_minutes: int
    eligible: bool
    quantity: int = 1


class Place(BaseModel):
    id: str
    name: str
    rating: float
    cuisine: str
    city: str
    is_open: bool
    open_hours: str


class Match(Place):
    match: Item
    eta_minutes: int


class Results(BaseModel):
    restaurants: list[Match]


class Menu(BaseModel):
    restaurant: Place
    dishes: list[Item]


class Cart(BaseModel):
    items: list[Item]
    total: int
    eta_minutes: int
    revision: int


class Preview(Cart):
    confirmation_id: str
    expires_at: int
    address: str
    requires_second_confirmation: bool


class Receipt(Cart):
    address: str
    status: str
    order_id: str | None = None
    confirmation_id: str | None = None
    created_at: int | None = None


class Tracking(Receipt):
    previous: list[Receipt] = []
