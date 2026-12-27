from backend.app.agent import parse


def test_time_is_not_a_budget():
    intent = parse("order somthing spicy under 30 min")
    assert intent.max_eta == 30
    assert intent.min_spice == 4
    assert intent.max_total is None
    for text in ("under 30 minutes under ₹300", "under 300 within 30 min"):
        intent = parse(text)
        assert (intent.max_eta, intent.max_total) == (30, 300)


def test_gemini_spice_is_a_filter():
    from backend.app.agent import merge_search, Intent

    result = merge_search(
        parse("order somthing spicy under 30 min"), Intent(query="spicy", min_spice=2)
    )
    assert (result.query, result.min_spice, result.max_eta) == ("", 4, 30)
