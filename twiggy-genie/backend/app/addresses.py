"""Saved locations live in the owner's JSONB profile. The first entry is active."""

from typing import Literal

from pydantic import Field, model_validator

from .schemas import CENTERS, Profile, Strict, delivery_issue
from .db import uid


class NewAddress(Strict):
    label: Literal["Home", "Work", "Other"]
    street: str = Field(min_length=1, max_length=135)
    area: str = Field(min_length=1, max_length=60)
    city: str

    @model_validator(mode="after")
    def validate_city(self):
        if self.city not in CENTERS:
            raise ValueError("Choose a supported delivery city.")
        issue = delivery_issue(f"{self.street}, {self.area}", self.city)
        if issue:
            raise ValueError(issue)
        return self

    def entry(self):
        return dict(
            id=uid(),
            label=self.label,
            area=self.area,
            city=self.city,
            address=f"{self.street}, {self.area}",
            lat=None,
            lng=None,
        )


def book(profile):
    # Existing accounts keep their original address and any coordinates.
    return profile.get("addresses") or [
        dict(id="home", label="Home", area="", **location(profile))
    ]


def location(p):
    return {key: p.get(key) for key in ("city", "address", "lat", "lng")}


def as_profile(p):
    return {k: p[k] for k in Profile.model_fields}


def replace_profile(old, new):
    entries = book(old)
    if location(old) != location(new):
        entries = [{**entries[0], **location(new), "area": ""}, *entries[1:]]
    return {**new, "addresses": entries}
