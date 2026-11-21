"""Farm layout versions with synthetic farms only."""

from test_records import connect

ZONES = [
    {"crop": "pepper", "x": 0, "y": 0, "w": 18, "h": 11},
    {"crop": "eggplant", "x": 20, "y": 0, "w": 11, "h": 8},
]


def make_farm(client, name="합성 구역밭"):
    return client.post("/farms", json={"name": name, "planted_on": "2026-05-02"}).json()["id"]


def test_versions_append_and_conflicts_are_rejected(app_url):
    with connect(app_url) as client:
        farm, other = make_farm(client), make_farm(client, "다른 합성밭")
        path = f"/farms/{farm}/layout"
        assert client.get(path).json() is None

        first = client.post(
            path, json={"base_version": 0, "columns": 32, "rows": 20, "zones": ZONES}
        )
        assert first.status_code == 201 and first.json()["version"] == 1
        stale = client.post(path, json={"base_version": 0, "columns": 32, "rows": 20, "zones": []})
        assert stale.status_code == 409

        changed = ZONES[:1] + [{"crop": "napa", "x": 20, "y": 10, "w": 12, "h": 10}]
        second = client.post(
            path, json={"base_version": 1, "columns": 32, "rows": 20, "zones": changed}
        )
        assert second.status_code == 201 and second.json()["version"] == 2
        latest = client.get(path).json()
        assert latest["version"] == 2 and [z["crop"] for z in latest["zones"]] == ["pepper", "napa"]

        assert client.get(f"/farms/{other}/layout").json() is None
        empty = client.post(path, json={"base_version": 2, "columns": 32, "rows": 20, "zones": []})
        assert empty.status_code == 201 and empty.json()["zones"] == []


def test_invalid_layouts_and_unknown_farm(app_url):
    with connect(app_url) as client:
        farm = make_farm(client)
        path = f"/farms/{farm}/layout"
        outside = [{"crop": "pepper", "x": 30, "y": 0, "w": 5, "h": 2}]
        assert (
            client.post(
                path, json={"base_version": 0, "columns": 32, "rows": 20, "zones": outside}
            ).status_code
            == 422
        )
        bad_crop = [{"crop": "Pepper!", "x": 0, "y": 0, "w": 1, "h": 1}]
        assert (
            client.post(
                path, json={"base_version": 0, "columns": 32, "rows": 20, "zones": bad_crop}
            ).status_code
            == 422
        )
        too_many = [{"crop": "pepper", "x": 0, "y": 0, "w": 1, "h": 1}] * 41
        assert (
            client.post(
                path, json={"base_version": 0, "columns": 32, "rows": 20, "zones": too_many}
            ).status_code
            == 422
        )
        assert (
            client.post(
                path, json={"base_version": 0, "columns": 99, "rows": 20, "zones": []}
            ).status_code
            == 422
        )
        missing = "/farms/00000000-0000-0000-0000-000000000000/layout"
        assert client.get(missing).status_code == 404
        assert client.get(path).json() is None
