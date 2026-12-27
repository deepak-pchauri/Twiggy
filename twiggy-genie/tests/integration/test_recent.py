import json
from test_flows import account, call, add, chat


def repeat(c, order_id, replace=False):
    body = dict(
        order_id=order_id,
        revision=call(c, "view_cart")["revision"],
        allow_replace=replace,
    )
    events = [
        json.loads(line)
        for line in c.post(
            "chat", json={"message": "Repeat order", "repeat": body}
        ).iter_lines()
    ]
    assert not any("error" in event for event in events)
    return "".join(e.get("word", "") for e in events)


def test_recent_reset_and_repeat():
    a, b = account(), account()
    for n in range(11):
        add(a)
        if n == 1:
            call(a, "add_to_cart", dish_id="D0003", quantity=2)
        key = call(a, "preview_order")["confirmation_id"]
        placed = call(a, "place_order", confirmation_id=key)
        if n == 1:
            target = placed
    recent = call(a, "track_order", history_limit=10)
    assert (
        len(recent["previous"]) == 9
        and recent["previous"][-1]["order_id"] == target["order_id"]
    )
    assert "No matching order" in repeat(b, target["order_id"])
    cart = add(a)
    assert "Confirm replacing" in repeat(a, target["order_id"])
    assert call(a, "view_cart") == cart
    assert "yes" in repeat(a, target["order_id"], True)
    restored = call(a, "view_cart")
    assert restored["items"] == target["items"]
    assert call(a, "track_order")["order_id"] == recent["order_id"]
    call(a, "chat/new")
    assert call(a, "view_cart") == restored
    assert "first" in chat(a, "yes")
    assert call(a, "track_order")["order_id"] == recent["order_id"]
    assert "Order placed" in chat(a, "yes")
    assert call(a, "track_order")["items"] == target["items"]


def test_repeat_revalidates_delivery():
    c = account()
    add(c)
    order = call(
        c, "place_order", confirmation_id=call(c, "preview_order")["confirmation_id"]
    )
    call(c, "addresses", label="Work", street="Room 9", area="Bandra", city="Mumbai")
    assert "blocked" in repeat(c, order["order_id"])
    assert not call(c, "view_cart")["items"]
