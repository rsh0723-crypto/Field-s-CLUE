"""D5 snapshots from fake registry pages; rows are shown exactly as stored."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import func, select
from test_checklists import farm
from test_pesticide_probe import Response
from test_records import connect

from app import pesticide_registry
from app.database import database_engine
from app.pesticide_registry import RegistryError, load, snapshots, summary

KEY = "synthetic-psis-key-123"
NOW = datetime(2026, 11, 23, 2, tzinfo=UTC)


def item(code, crop="고추(단고추류 포함)", disease="탄저병"):
    return (f"<item><pestiCode>{code}</pestiCode><diseaseUseSeq>{code}0</diseaseUseSeq>"
            f"<cropName>{crop}</cropName><diseaseWeedName>{disease}</diseaseWeedName>"
            f"<useName>살균</useName><pestiKorName>합성품목{code}</pestiKorName>"
            f"<pestiBrandName>합성상표{code}</pestiBrandName><compName>합성회사</compName>"
            f"<pestiUse>발병 초부터 경엽처리</pestiUse><dilutUnit>1000배 -</dilutUnit>"
            f"<useSuittime>수확 7일 전까지</useSuittime><useNum>3회 이내</useNum>"
            f"<secret>{KEY}</secret></item>")


class Pages:
    def __init__(self, items, total=None):
        self.items, self.total, self.starts = items, total, []

    def open(self, request, timeout):
        query = parse_qs(urlparse(request.full_url).query)
        assert request.full_url.startswith("https://")
        start, size = int(query["startPoint"][0]), int(query["displayCount"][0])
        self.starts.append(start)
        page = "".join(self.items[start - 1:start - 1 + size])
        total = self.total if self.total is not None else len(self.items)
        return Response(f"<service><totalCount>{total}</totalCount><list>{page}</list>"
                        "</service>".encode())


def test_load_pages_filters_and_keeps_registry_text(app_url, monkeypatch):
    monkeypatch.setattr(pesticide_registry, "PAGE", 2)
    pages = Pages([item(1), item(2), item(3, crop="오이"), item(4, disease="역병"), item(1),
                   item(5)])
    engine = database_engine(app_url)
    result = load(engine, KEY, "고추", "탄저병", now=NOW, opener=pages)
    assert pages.starts == [1, 3, 5]
    assert result["kept"] == 3 and result["excluded"] == 3 and result["total_count"] == 6
    with engine.connect() as connection:
        rows = connection.scalar(select(snapshots.c.rows))
    assert [row["pestiCode"] for row in rows] == ["1", "2", "5"]
    assert rows[0]["dilutUnit"] == "1000배 -" and rows[0]["useSuittime"] == "수확 7일 전까지"
    assert "secret" not in rows[0] and KEY not in str(rows)
    assert summary(engine)[0]["total_count"] == 6


@pytest.mark.parametrize("pages, message", [
    (Pages([item(1)], total=3), "1건만"),
    (Pages([item(1)], total=5000), "넘습니다"),
])
def test_incomplete_or_empty_results_change_nothing(app_url, pages, message):
    engine = database_engine(app_url)
    with pytest.raises(RegistryError, match=message):
        load(engine, KEY, "고추", "탄저병", now=NOW, opener=pages)
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(snapshots)) == 0
    with pytest.raises(RegistryError, match="Pesticide_Registration_OPENAPI_KEY"):
        load(engine, "", "고추", "탄저병", opener=pages)


def test_farm_endpoint_shows_latest_snapshot_as_stored(app_url):
    engine = database_engine(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        path = f"/farms/{fid}/pesticide-registrations"
        empty = client.get(path, params={"disease": "탄저병"}).json()
        assert empty["available"] is False and empty["lookup_url"]
        load(engine, KEY, "고추", "탄저병", now=NOW, opener=Pages([item(1)]))
        load(engine, KEY, "고추", "탄저병", now=NOW.replace(hour=5),
             opener=Pages([item(1), item(2)]))
        body = client.get(path, params={"disease": "탄저병"}).json()
        assert client.get(path, params={"disease": "합성없는병"}).status_code == 404
        assert client.get(path).status_code == 422
    assert body["available"] and body["total_count"] == 2 and len(body["rows"]) == 2
    assert body["fetched_at"].startswith("2026-11-23T05:00")
    assert body["rows"][0]["pestiBrandName"] == "합성상표1"
    assert "추천이 아니에요" in body["notice"] and "라벨" in body["notice"]


def test_load_all_covers_every_disease_of_the_crop(app_url, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", app_url)
    calls = []

    def fake_load(engine, key, crop, disease, now=None, opener=None):
        calls.append(disease)
        if disease == "역병":
            raise pesticide_registry.RegistryError("합성 실패")
        return {"status": "loaded", "crop": crop, "disease": disease}

    monkeypatch.setattr(pesticide_registry, "load", fake_load)
    assert pesticide_registry.main(["load", "--crop", "고추", "--all"]) == 1  # one failed
    assert calls[:2] == ["탄저병", "역병"]
    assert '"disease": "역병"' in capsys.readouterr().out


def test_vector_load_merges_search_names_and_keeps_only_that_insect(app_url):
    engine = database_engine(app_url)

    class ByName(Pages):
        def open(self, request, timeout):
            name = parse_qs(urlparse(request.full_url).query)["diseaseWeedName"][0]
            self.items = {"진딧물": [item(1, disease="진딧물"), item(2, disease="목화진딧물")],
                          "복숭아혹진딧물": [item(3, disease="복숭아혹진딧물")],
                          "목화진딧물": [item(2, disease="목화진딧물")]}[name]
            return super().open(request, timeout)

    result = pesticide_registry.load_vector(engine, KEY, "고추", "진딧물", now=NOW,
                                            opener=ByName([]))
    assert result["kept"] == 3 and result["vector"] == "진딧물"
    with engine.connect() as connection:
        stored = connection.execute(select(snapshots.c.disease, snapshots.c.rows)).one()
    assert stored.disease == "진딧물"
    assert sorted(row["pestiCode"] for row in stored.rows) == ["1", "2", "3"]
    with pytest.raises(RegistryError, match="disease-vectors"):
        pesticide_registry.load_vector(engine, KEY, "고추", "합성나방", opener=ByName([]))
    with connect(app_url) as client:
        body = client.get(f"/farms/{farm(client)}/pesticide-registrations",
                          params={"disease": "진딧물"}).json()
    assert body["vector"] is True and body["available"] and len(body["rows"]) == 3


class ByDisease(Pages):
    """Fake registry answering each searched name with its own rows (the real search is partial)."""

    def __init__(self, answers):
        super().__init__([])
        self.answers, self.asked = answers, []

    def open(self, request, timeout):
        name = parse_qs(urlparse(request.full_url).query)["diseaseWeedName"][0]
        self.asked.append(name)
        self.items = self.answers.get(name, [])
        return super().open(request, timeout)


def test_a_disease_keeps_only_its_own_name_and_every_name_of_its_topic(app_url):
    # 2026-12-05: 점무늬병 must not show 세균점무늬병·갈색점무늬병 products; a topic naming two
    # diseases ('점무늬병, 흰별무늬병') is searched by each name.
    engine = database_engine(app_url)
    spots = [item(1, disease="점무늬병"), item(2, disease="세균점무늬병"),
             item(3, disease="갈색점무늬병")]
    pages = ByDisease({"점무늬병": spots, "흰별무늬병": [item(4, disease="흰별무늬병")]})
    result = load(engine, KEY, "고추", "점무늬병", now=NOW, opener=pages)
    assert result["kept"] == 1 and result["excluded"] == 2
    result = load(engine, KEY, "고추", "점무늬병, 흰별무늬병", now=NOW, opener=pages)
    assert pages.asked[-2:] == ["점무늬병", "흰별무늬병"]
    with engine.connect() as connection:
        rows = pesticide_registry.latest(connection, "고추", "점무늬병, 흰별무늬병")["rows"]
    assert sorted(row["pestiCode"] for row in rows) == ["1", "4"]


def test_nothing_registered_is_recorded_but_never_hides_earlier_rows(app_url):
    engine = database_engine(app_url)
    result = load(engine, KEY, "고추", "검은곰팡이병", now=NOW, opener=ByDisease({}))
    assert result["status"] == "none_registered" and result["kept"] == 0
    with connect(app_url) as client:
        body = client.get(f"/farms/{farm(client)}/pesticide-registrations",
                          params={"disease": "검은곰팡이병"}).json()
    assert body["available"] is True and body["rows"] == [] and body["fetched_at"]
    load(engine, KEY, "고추", "탄저병", now=NOW, opener=Pages([item(1)]))
    with pytest.raises(RegistryError, match="일치하는"):
        load(engine, KEY, "고추", "탄저병", now=NOW, opener=ByDisease({}))


def test_rows_of_other_names_replace_a_wrong_earlier_snapshot(app_url):
    # The registry answered (total 217) but none of it is 점무늬병 itself: the earlier snapshot,
    # kept by a partial-name match, is replaced by 'nothing registered'.
    engine = database_engine(app_url)
    wrong = [item(1, disease="세균점무늬병"), item(2, disease="갈색점무늬병")]
    with engine.begin() as connection:
        connection.execute(pesticide_registry.insert(snapshots).values(
            id="old", crop="고추", disease="점무늬병", fetched_at=NOW, total_count=2,
            excluded_count=0, rows=[pesticide_registry.clean({"pestiCode": "1"})],
            source="psis_api"))
    result = load(engine, KEY, "고추", "점무늬병", now=datetime(2026, 12, 5, tzinfo=UTC),
                  opener=ByDisease({"점무늬병": wrong}))
    assert result["status"] == "none_registered" and result["total_count"] == 2
    assert result["excluded"] == 2
    with engine.connect() as connection:
        assert pesticide_registry.latest(connection, "고추", "점무늬병")["rows"] == []
    other = load(engine, KEY, "고추", "탄저병", now=NOW, opener=Pages([item(1, crop="오이")]))
    assert other["status"] == "none_registered"
