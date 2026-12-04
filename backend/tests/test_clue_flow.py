"""0006 Clue flow: narrowing sign, one save with the person's record/alert choice, retries."""

import uuid

from sqlalchemy import func, insert, select
from test_checklists import farm
from test_records import connect
from test_symptoms import SPOT, prepare
from test_weather_pattern import JULY, Fake

from app.cases.models import cases
from app.farm_location import farm_locations
from app.models import Record
from app.rules.candidates import Relation, next_sign

RINGS = "CLUE_FRUIT_CONCENTRIC_RINGS"


def clue(candidate, sign):
    return Relation(candidate, "has_clue", sign, "CROP", "reviewed", "support")


def test_next_sign_splits_the_candidates_most_evenly_and_skips_answered():
    knowledge = [clue("A", "S"), clue("B", "S"), clue("C", "S"),
                 clue("A", "T"), clue("A", "U"), clue("B", "U"), clue("C", "V")]
    found = next_sign("CROP", knowledge, ["A", "B", "C"])
    assert (found.clue_id, found.linked_count, found.other_count) == ("T", 1, 2)
    assert next_sign("CROP", knowledge, ["A", "B", "C"], {"S", "T", "U", "V"}) is None
    assert next_sign("CROP", knowledge, ["A"]) is None  # nothing to split
    draft = [Relation("A", "has_clue", "T", "CROP", "draft", "support"), clue("A", "S"),
             clue("B", "S")]
    assert next_sign("CROP", draft, ["A", "B"]) is None  # drafts are never asked


def located(engine, fid):
    with engine.begin() as connection:
        connection.execute(insert(farm_locations).values(
            farm_id=fid, latitude=36.5, longitude=128.7, grid_nx=91, grid_ny=106, version=1))


def body(**extra):
    return {"text": "열매에 움푹한 반점", "observations": [{"clue_id": SPOT, "state": "support"}],
            **extra}


def test_assessment_says_whether_alerts_can_work_here(app_url):
    engine = prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        before = client.get(f"/farms/{fid}/symptoms/assess", params={"obs": f"{SPOT}:support"})
        located(engine, fid)
        after = client.get(f"/farms/{fid}/symptoms/assess", params={"obs": f"{SPOT}:support"})
    assert before.json()["has_location"] is False and after.json()["has_location"] is True
    assert after.json()["next_sign"] is None  # one disease already fits


def test_alert_choice_turns_on_alerts_in_the_same_save(app_url):
    engine = prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        client.app.state.weather_pattern = Fake(JULY)
        refused = client.post(f"/farms/{fid}/symptoms", json=body(alerts=True, keep_record=False))
        assert refused.status_code == 409 and "밭 위치" in refused.json()["detail"]
        assert client.get(f"/farms/{fid}/alerts/settings").json()["own_record_alerts"] is False
        nothing = client.post(f"/farms/{fid}/symptoms", json=body(alerts=False, keep_record=False))
        assert nothing.status_code == 422
        located(engine, fid)
        saved = client.post(f"/farms/{fid}/symptoms", json=body(alerts=True, keep_record=False))
        settings = client.get(f"/farms/{fid}/alerts/settings").json()
    assert saved.status_code == 201
    assert saved.json()["saved"]["alerts_on"] is True and saved.json()["saved"]["record_id"] is None
    assert settings["own_record_alerts"] is True
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(cases)) == 1
        assert connection.scalar(select(func.count()).select_from(Record)) == 0  # alert only


def test_a_repeated_request_saves_once(app_url):
    engine = prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        located(engine, fid)
        client.app.state.weather_pattern = Fake(JULY)
        request_id = str(uuid.uuid4())
        first = client.post(f"/farms/{fid}/symptoms", json=body(request_id=request_id)).json()
        again = client.post(f"/farms/{fid}/symptoms", json=body(request_id=request_id)).json()
        other = client.post(f"/farms/{fid}/symptoms", json=body(request_id=str(uuid.uuid4())))
    assert again["saved"]["case_id"] == first["saved"]["case_id"]
    assert again["saved"]["record_id"] == first["saved"]["record_id"]
    assert again["saved"]["repeated"] is True and again["saved"]["pattern"] == JULY
    assert other.status_code == 201
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(cases)) == 2
        assert connection.scalar(select(func.count()).select_from(Record)) == 2


def test_a_photo_only_check_still_leaves_a_record_of_the_confirmed_signs(app_url):
    # The photo card sends no sentence; '기록만 하기' must still record (it saved only the case).
    engine = prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        saved = client.post(f"/farms/{fid}/symptoms", json=body(text="", keep_record=True)).json()
    record_id = saved["saved"]["record_id"]
    assert record_id
    with engine.connect() as connection:
        notes = connection.scalar(select(Record.notes).where(Record.id == record_id))
    assert notes.startswith("사진으로 확인한 단서: ") and "움푹" in notes


def test_signs_that_fit_one_disease_together_name_it(app_url):
    # Rings and the sunken spot are both anthracnose signs: still one disease.
    prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        obs = f"{SPOT}:support,{RINGS}:support"
        result = client.get(f"/farms/{fid}/symptoms/assess", params={"obs": obs}).json()
    assert result["judgment"]["title"] == "탄저병 의심"


def test_narrowing_asks_only_among_diseases_that_fit_every_seen_sign():
    from app.agent.symptoms import narrowing
    from app.rules.candidates import Candidate, Ranking

    knowledge = [clue("A", "S"), clue("B", "S"), clue("A", "T"), clue("C", "W"), clue("C", "X")]
    ranking = Ranking((Candidate("A", 1, True), Candidate("B", 1, True),
                       Candidate("C", 0, False)), (), (), 1.0, "shown", None, None)
    usable = [{"clue_id": "S", "state": "support"}]
    asked = narrowing(knowledge, "CROP", ranking, usable, set(), {"T": "열매에 테두리"})
    assert asked["id"] == "T" and asked["question"].startswith("열매에 테두리")
    assert narrowing(knowledge, "CROP", ranking, usable, {"T"}, {}) is None  # answered 모름
