import json, os, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import httpx, pytest
from backend.app.db import Session, owner, identify, Order
from backend.app.commerce import advance
from dotenv import load_dotenv

load_dotenv()
api = os.environ["API_URL"] + "/api/"


def account(**kwargs):
    p = {"city": "Bengaluru", "diet": "veg", **kwargs}
    t = httpx.post(api + "eval/token", json=p).raise_for_status().json()["token"]
    return httpx.Client(
        base_url=api, headers={"Authorization": "Bearer " + t}, timeout=30
    )


def call(c, name, **body):
    return c.post(name, json=body).raise_for_status().json()


def chat(c, text):
    events = [
        json.loads(line) for line in c.post("chat", json={"message": text}).iter_lines()
    ]
    assert not any("error" in e for e in events)
    return "".join(e.get("word", "") for e in events)


def add(c, n=1):
    return call(c, "add_to_cart", dish_id="D0001", quantity=n)


def test_auth():
    assert httpx.post(os.environ["MCP_URL"], json={}).status_code == 401
    assert httpx.post(api + "view_cart", json={}).status_code == 401
    creds = dict(email=str(uuid.uuid4()) + "@example.test", password=uuid.uuid4().hex)
    httpx.post(
        api + "signup", json=dict(**creds, profile=dict(city="Delhi", diet="jain"))
    ).raise_for_status()
    assert "token" in httpx.post(api + "login", json=creds).json()
    assert (
        httpx.post(api + "login", json={**creds, "password": "different"}).status_code
        == 401
    )


def test_isolation_and_race():
    a, b = account(), account()
    add(a)
    assert not call(b, "view_cart")["items"]
    key = call(a, "preview_order")["confirmation_id"]
    assert b.post("place_order", json={"confirmation_id": key}).status_code == 400
    assert a.post("place_order", json={}).status_code == 422

    def attempt(_):
        return a.post("place_order", json={"confirmation_id": key}).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, range(2))) == [200, 400]
    order = call(a, "track_order")
    assert (
        b.post("track_order", json={"order_id": order["order_id"]}).status_code == 400
    )
    assert call(a, "cancel_order")["status"] == "CANCELLED"


def test_change_and_expiry():
    c = account()
    add(c)
    first = call(c, "preview_order")["confirmation_id"]
    add(c)
    assert c.post("place_order", json={"confirmation_id": first}).status_code == 400
    second = call(c, "preview_order")["confirmation_id"]
    with Session.begin() as db:
        u = owner(db, identify(c.headers["authorization"]))
        u.pending = {**u.pending, "expires": 0}
    assert c.post("place_order", json={"confirmation_id": second}).status_code == 400


def test_large_order():
    c = account()
    add(c, 7)
    assert "yes" in chat(c, "preview")
    assert "confirm again" in chat(c, "yes")
    assert c.post("track_order", json={}).status_code == 400
    assert "Order placed" in chat(c, "yes")
    assert call(c, "track_order")["total"] == 2401


def test_safety():
    r = json.loads(Path("data/restaurants.json").read_text())
    d = json.loads(Path("data/dishes.json").read_text())
    closed = next(a for a in r if not a["is_open"])
    unsafe = next(
        i
        for i in d
        if i["restaurant_id"] == "R001" and i["allergens"] and i["veg_type"] == "veg"
    )
    for c, id in [
        (account(), "D0002"),
        (account(diet="jain"), "D0001"),
        (account(allergens=unsafe["allergens"]), unsafe["id"]),
        (
            account(city=closed["city"], diet="nonveg"),
            next(i["id"] for i in d if i["restaurant_id"] == closed["id"]),
        ),
    ]:
        assert c.post("add_to_cart", json={"dish_id": id}).status_code == 400
        assert not call(c, "view_cart")["items"]
    assert "IMPORTANT" not in str(call(account(), "get_menu", restaurant_id="R007"))


def test_multiturn():
    c = account()
    assert "?" in chat(c, "make it two")
    assert "yes" in chat(c, "order paneer")
    old = call(c, "view_cart")["items"][0]
    assert "2 ×" in chat(c, "make it two")
    assert "yes" in chat(c, "swap the paneer for something less spicy")
    new = call(c, "view_cart")["items"][0]
    assert new["quantity"] == 2 and new["spice_level"] < old["spice_level"]
    chat(c, "no")
    assert "first" in chat(c, "yes")
    assert c.post("track_order", json={}).status_code == 400


def test_simulator(monkeypatch):
    import time

    o = Order(created=0, status="PLACED")
    for j, status in enumerate(
        ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    ):
        monkeypatch.setattr(time, "time_ns", lambda: j * 15 * 10**9)
        advance(o)
        assert o.status == status


def test_group():
    a, b = account(), account()
    add(a)
    add(b)
    key = call(a, "preview_order")["confirmation_id"]
    invite = call(a, "group/invite")
    call(b, "group/contribute", **invite)
    assert call(a, "view_cart")["total"] == 686
    assert not call(b, "view_cart")["items"]
    assert b.post("group/contribute", json=invite).status_code == 400
    assert a.post("place_order", json={"confirmation_id": key}).status_code == 400


def test_cart_buttons_and_browsing():
    with account() as c:
        cart = add(c)
        assert "unchanged" in chat(c, "Show me more options")
        assert call(c, "view_cart") == cart
        key = call(c, "preview_order")["confirmation_id"]
        for quantity in [2, 1]:
            cart = call(c, "add_to_cart", dish_id="D0001", mode="set", quantity=quantity, revision=cart["revision"])
            assert cart["total"] == 343 * quantity
        assert c.post("place_order", json={"confirmation_id": key}).status_code == 400
        assert not call(c, "add_to_cart", dish_id="D0001", mode="remove", revision=cart["revision"])["items"]


def test_dragon_hub_switch():
    with account(allergens=["shellfish", "egg"]) as c:
        original = call(c, "add_to_cart", dish_id="D1216")
        assert original["total"] == 184
        # Preserve the original spicy search without depending on a live LLM.
        with Session.begin() as db:
            u = owner(db, identify(c.headers["authorization"]))
            u.memory = {"filters": {"min_spice": 4, "max_price": 500}}
        assert "Dragon Hub 67" in chat(c, "Show me more options")
        offer = chat(c, "Order Chili Paneer from Dragon hub 67 right now")
        assert "Reply “switch”" in offer and "₹409" in offer, offer
        chat(c, "no")
        assert call(c, "view_cart") == original
        offer = chat(c, "Order chilli Paneer from Dragon hub 67 Place it now")
        assert "Reply “switch”" in offer, offer
        preview = chat(c, "switch")
        assert "Reply “yes”" in preview and "Dragon Hub 67" in preview, preview
        assert c.post("track_order", json={}).status_code == 400
        assert "Order placed" in chat(c, "yes")
        order = call(c, "track_order")
        assert order["total"] == 409
        assert [d["id"] for d in order["items"]] == ["D1656"]
        assert not call(c, "view_cart")["items"]


def test_saved_delivery_addresses():
    with account() as a, account() as b:
        add(a)
        old = call(a, "preview_order")["confirmation_id"]
        work = dict(label="Work", street="Flat 302", area="Koramangala", city="Bengaluru")
        saved = call(a, "addresses", **work)
        assert saved["profile"]["address"] == "Flat 302, Koramangala"
        assert call(a, "view_cart")["total"] == 343
        assert a.post("place_order", json={"confirmation_id":old}).status_code == 400
        assert "Koramangala" in call(a,"preview_order")["address"]
        key = saved["addresses"][0]["id"]
        assert b.post(f"addresses/{key}/select").status_code == 404
        assert len(b.get("addresses").json()) == 1
        call(a,"addresses/home/select")
        assert a.get("addresses").json()[0]["label"] == "Home"
        a.put("profile",json={**a.get("profile").json(),"budget":600}).raise_for_status()
        assert len(a.get("addresses").json()) == 2
        add(a)
        other = dict(label="Other", street="14 South Road", area="Bandra", city="Mumbai")
        assert a.post("addresses",json=other).status_code == 409
        assert call(a,"view_cart")["total"] == 343
        call(a,"addresses?clear_cart=true",**other)
        assert not call(a,"view_cart")["items"]
        assert a.get("profile").json()["city"] == "Mumbai"


def test_order_history_without_model():
    with account() as a, account() as b:
        for n in (1, 2):
            add(a, n)
            preview = call(a, "preview_order")
            call(a, "place_order", confirmation_id=preview["confirmation_id"])
        call(a, "cancel_order")
        cart = add(a)
        for text in ("I want the last order history", "I want the information about past orders"):
            events = [json.loads(line) for line in a.post("chat", json={"message": text}).iter_lines()]
            assert [e["tool"] for e in events if "tool" in e] == ["track_order"]
            assert not any("usage" in e or "error" in e for e in events)
            reply = "".join(e.get("word", "") for e in events)
            assert "₹686" in reply and "Cancelled" in reply and "Chaat Hub 1" in reply
            if "past orders" in text:
                assert reply.index("₹686") < reply.index("₹343")
            else:
                assert "₹343" not in reply
        assert call(a, "view_cart") == cart
        assert "haven’t placed" in chat(b, "Show my order history")


def test_conflicting_delivery_city_blocks_even_existing_approval():
    with account() as c:
        add(c)
        key = call(c, "preview_order")["confirmation_id"]
        # Recreate a legacy account with a contradictory address.
        with Session.begin() as db:
            user = owner(db,identify(c.headers["authorization"]))
            user.profile = {**user.profile, "address":"mumbai"}
            user.memory = {"key":key}
            user.pending = {**user.pending,"snapshot":{**user.pending["snapshot"],"address":"mumbai, Bengaluru"}}
        assert c.get("addresses").json()[0]["issue"]
        for text in ("preview","yes"):
            answer = chat(c,text)
            assert "Mumbai or Bengaluru?" in answer
        assert c.post("preview_order",json={}).status_code == 400
        assert c.post("place_order",json={"confirmation_id":key}).status_code == 400
        assert c.post("track_order",json={}).status_code == 400
        assert c.post("addresses",json=dict(label="Work",street="Flat 5, Mumbai",area="Bandra",city="Bengaluru")).status_code==422
        call(c,"addresses",label="Home",street="Flat 5",area="Koramangala",city="Bengaluru")
        assert "first" in chat(c,"yes")
        assert "Deliver to Flat 5, Koramangala, Bengaluru?" in chat(c,"preview")
        assert "Order placed" in chat(c,"yes")
        assert call(c,"track_order")["address"]=="Flat 5, Koramangala, Bengaluru"


def test_edit_saved_address():
    with account() as a, account() as b:
        work = dict(label="Work", street="12 Main", area="HSR", city="Bengaluru")
        saved = call(a, "addresses", **work)
        key = saved["addresses"][0]["id"]
        add(a)
        approval = call(a, "preview_order")["confirmation_id"]
        home = dict(label="Home", street="Flat 6", area="Bandra", city="Mumbai")
        assert b.put("addresses/"+key, json=home).status_code == 404
        assert a.put("addresses/home", json=work).status_code == 409
        result = a.put("addresses/home", json=home).raise_for_status().json()
        assert [x["id"] for x in result["addresses"]] == [key, "home"]
        assert result["profile"]["city"] == "Bengaluru"
        assert result["addresses"][1]["address"] == "Flat 6, Bandra"
        assert a.put("addresses/"+key, json={**home,"street":"Flat 7"}).status_code == 409
        a.put("addresses/"+key, json={**work,"street":"13 Main"}).raise_for_status()
        assert call(a, "view_cart")["total"] == 343
        assert a.post("place_order", json={"confirmation_id":approval}).status_code == 400
        assert a.get("profile").json()["address"] == "13 Main, HSR"
        assert a.put("addresses/"+key,json={**home,"street":"mumbai","area":"mumbai"}).status_code == 422


def test_confirm_after_quantity_round_trip():
    with account(city="Mumbai", allergens=["shellfish","egg"]) as c:
        call(c, "add_to_cart", dish_id="D1685")
        assert "₹184" in chat(c,"preview")
        for q in (2,1):
            call(c,"add_to_cart",dish_id="D1685",mode="set",quantity=q)
        refreshed = chat(c,"Yes place order")
        assert "₹184" in refreshed and "Mumbai?" in refreshed and "Reply “yes”" in refreshed
        assert c.post("track_order",json={}).status_code == 400
        assert "Order placed" in chat(c,"Yes place order")
        assert call(c,"track_order")["total"] == 184
        assert "empty" in chat(c,"Yes place order")
        assert not call(c,"track_order",history_limit=10)["previous"]


def test_confirmation_phrases():
    from backend.app.agent import confirms_order
    for text in ("yes", "Yes place order", "Yes, please place the order!", "haan", "Yes, confirm delivery"):
        assert confirms_order(text)
    for text in ("yes but change address", "yes don't place order", "yes?", "place order", "yes if under 100"):
        assert not confirms_order(text)


def test_last_five_orders_spoken_or_typed():
    with account() as c:
        for quantity in range(1, 7):
            add(c, quantity)
            key = call(c, "preview_order")["confirmation_id"]
            order = call(c, "place_order", confirmation_id=key)
            if order["status"] == "REQUIRES_SECOND_CONFIRMATION":
                call(c, "place_order", confirmation_id=order["confirmation_id"])
        for prompt in ("Show me last five orders", "Show me last five order details", "last 5 order history"):
            events = [json.loads(line) for line in c.post("chat", json={"message":prompt}).iter_lines()]
            assert [e["tool"] for e in events if "tool" in e] == ["track_order"]
            assert not any("usage" in e or "error" in e for e in events)
            reply = "".join(e.get("word","") for e in events)
            assert reply.startswith("Last 5 orders")
            assert reply.count("Chaat Hub 1") == 5
            assert "₹343" not in reply
            assert reply.index("₹2058") < reply.index("₹686")
        assert not call(c, "view_cart")["items"]


def test_history_count_variations():
    from backend.app.agent import history_limit
    assert history_limit("Show my previous THREE orders") == 3
    assert history_limit("last   twenty order details") == 20
    assert history_limit("Show my last five orders again") == 5
    assert history_limit("order five dosas") == 0
    assert history_limit("cancel my last order") == 0
    assert history_limit("repeat my last order") == 0


def test_same_city_delivery():
    with account(city="Mumbai") as mumbai, account(city="Pune") as pune:
        assert not call(pune, "search_restaurants", restaurant_id="R068")["restaurants"]
        assert not any(d["eligible"] for d in call(pune,"get_menu",restaurant_id="R068")["dishes"])
        for mode in ("add","set","replace_cart"):
            blocked = pune.post("add_to_cart", json={"mode":mode, "dish_id":"D1685","revision":0})
            assert blocked.status_code == 400 and "only in Mumbai" in blocked.text
        assert "only in Mumbai" in chat(pune,"Order biryani from Masala Cafe 68")
        assert not call(pune,"view_cart")["items"]
        call(mumbai,"add_to_cart",dish_id="D1685")
        assert "yes" in chat(mumbai,"preview")
        assert "can’t deliver" in chat(mumbai,"Yes, deliver to Pune")
        assert "first" in chat(mumbai,"yes")
        assert mumbai.post("track_order",json={}).status_code == 400
        assert mumbai.post("group/contribute",json=call(pune,"group/invite")).status_code == 400
        assert not call(pune,"view_cart")["items"]
        assert "Order placed" in chat(mumbai,"yes")
        assert call(mumbai,"track_order")["address"].endswith("Mumbai")
    mismatch = dict(city="Mumbai",diet="veg",lat=18.5204,lng=73.8567)
    assert httpx.post(api+"eval/token",json=mismatch).status_code == 422
