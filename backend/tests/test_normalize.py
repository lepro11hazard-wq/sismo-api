from backend.app.fusion import normalize as n


def test_answers_to_mmi_takes_strongest_yes():
    assert n.answers_to_mmi({"felt": False}) == 1
    assert n.answers_to_mmi({"felt": True}) == 3
    assert n.answers_to_mmi({"felt": True, "hanging_objects_swung": True}) == 4
    assert n.answers_to_mmi({"felt": True, "woke_or_objects_fell": True}) == 5
    assert n.answers_to_mmi({"hard_to_stand": True}) == 6
    assert n.answers_to_mmi({"damage": True, "felt": True}) == 7
    assert n.answers_to_mmi(None) is None
    assert n.answers_to_mmi({}) is None


def test_sms_level_to_mmi():
    assert [n.sms_level_to_mmi(x) for x in range(1, 6)] == [2, 3, 4, 5, 6]
    assert n.sms_level_to_mmi(9) is None


def test_displacement_to_mmi_uses_lookup():
    assert n.displacement_to_mmi(0.01) == 1
    assert n.displacement_to_mmi(0.05) == 2
    assert n.displacement_to_mmi(1.0) == 4
    assert n.displacement_to_mmi(50) == 7


def test_pga_to_mmi():
    assert n.pga_to_mmi(0.0001) == 1
    assert n.pga_to_mmi(0.05) == 5


def test_quarter_location_is_case_insensitive():
    assert n.quarter_location("great soppo") == (4.162, 9.247)
    assert n.quarter_location("GREATSOPPO") == (4.162, 9.247)
    assert n.quarter_location("Atlantis") is None
    assert n.quarter_location(None) is None


def test_parse_sms_full_syntax():
    p = n.parse_sms("Q 4 great soppo RUMBLE ash glow")
    assert p == {"level": 4, "quarter": "Great Soppo", "sounds": True, "visible_signs": ["ash", "glow"]}


def test_parse_sms_rock_maps_to_rockfall_and_bad_text_is_none():
    assert n.parse_sms("q 2 Muea ROCK")["visible_signs"] == ["rockfall"]
    assert n.parse_sms("hello") is None
    assert n.parse_sms("Q x Muea") is None


def test_normalize_report_fills_mmi_and_location_from_sms():
    r = {"source": "sms", "raw_text": "Q 5 LIMBE", "mmi": None, "lat": None, "lon": None,
         "quarter": None, "answers": None, "sounds": False, "visible_signs": []}
    out = n.normalize_report(r)
    assert out["mmi"] == 6 and out["quarter"] == "Limbe"
    assert (out["lat"], out["lon"]) == (4.016, 9.211)


def test_normalize_report_keeps_gps_and_given_mmi():
    r = {"source": "web", "mmi": 5, "lat": 4.1, "lon": 9.2, "quarter": "Molyko", "answers": {"felt": True}}
    out = n.normalize_report(r)
    assert out["mmi"] == 5 and (out["lat"], out["lon"]) == (4.1, 9.2)


def test_normalize_report_phone_sensor_uses_peak_g():
    r = {"source": "phone_sensor", "mmi": None, "lat": 4.1, "lon": 9.2, "answers": {"peak_g": 0.05}}
    assert n.normalize_report(r)["mmi"] == 5
