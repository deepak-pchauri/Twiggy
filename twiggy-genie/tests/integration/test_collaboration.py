from test_flows import account, call, add
from backend.app.recommendations import rank, meal_at
from backend.app.schemas import Item
import json


def event(c, invite):
    with c.stream("GET", "events", headers={"X-Group-Invite": invite}) as response:
        response.raise_for_status()
        return json.loads(next(response.iter_lines())[6:])["group"]


def test_reuse_and_live_updates():
    host, one, two = account(), account(), account()
    add(host)
    link = call(host, "group/invite")["invite"]
    assert link == call(host, "group/invite")["invite"]
    assert event(two, link)["total"] == 343
    for guest, name in [(one, "Asha"), (two, "Raj"), (one, "Asha")]:
        add(guest)
        guest.post(
            "group/contribute", json=dict(invite=link, name=name)
        ).raise_for_status()
    group = event(two, link)
    assert group["total"] == 1372
    assert {g["name"]: g["total"] for g in group["participants"]} == {
        "Host": 343,
        "Asha": 686,
        "Raj": 343,
    }
    assert "address" not in json.dumps(group)
    assert [member["name"] for member in group["participants"] if member["mine"]] == [
        "Raj"
    ]
    assert one.post("preview_order", json={}).status_code == 400
    call(host, "group/close")
    assert "error" in event(two, link)
    add(one)
    assert one.post("group/contribute", json={"invite": link}).status_code == 400
    assert call(one, "view_cart")["total"] == 343


def test_close_on_checkout():
    host, guest = account(), account()
    add(host)
    link = call(host, "group/invite")["invite"]
    key = call(host, "preview_order")["confirmation_id"]
    call(host, "place_order", confirmation_id=key)
    assert "error" in event(guest, link)


def test_recommendations():
    c = account(budget=350, allergens=["peanut", "dairy"])
    data = c.get("recommendations").raise_for_status().json()
    assert data["choices"]
    for dish in data["choices"]:
        assert dish["eligible"] and dish["price"] <= 350
        assert not set(dish["allergens"]) & {"peanut", "dairy"}
        assert dish["veg_type"] == "veg"
    assert not call(c, "view_cart")["items"]
    sample = Item(**data["choices"][0])
    a = sample.model_copy(update={"name": "Fruit Salad"})
    b = sample.model_copy(update={"name": "Medu Vada"})
    assert rank([a, b], [], 9, None)[1][0]["name"] == "Medu Vada"
    assert rank([a, b], [], 9, {"condition": "Hot"})[1][0]["name"] == "Fruit Salad"
    assert rank([a, b], [], 13, {"condition": "Rain"})[1][0]["name"] == "Medu Vada"
    assert (
        rank([a, b], [{"items": [a.model_dump()]}], 9, None)[1][0]["name"]
        == "Fruit Salad"
    )
    assert meal_at(2)[0] == "Late night"


def test_open_stream_gets_contribution():
    host, friend = account(), account()
    invite = call(host, "group/invite")["invite"]
    add(friend)
    with host.stream("GET", "events", timeout=8) as stream:
        events = (
            json.loads(line[6:])
            for line in stream.iter_lines()
            if line.startswith("data: ")
        )
        assert next(events)["group"]["total"] == 0
        call(friend, "group/contribute", invite=invite)
        update = next(events)
        assert update["group"]["total"] == update["cart"]["total"] == 343
    assert (
        friend.post(
            "chat", json={"message": "yes"}, headers={"X-Group-Invite": invite}
        ).status_code
        == 409
    )


def test_weather_failure_falls_back(monkeypatch):
    from backend.app import recommendations

    def offline(*args, **kwargs):
        raise recommendations.httpx.TimeoutException("test")

    monkeypatch.setattr(recommendations.httpx, "get", offline)
    monkeypatch.setattr(recommendations, "_cache", {})
    assert recommendations.weather("Pune") is None
