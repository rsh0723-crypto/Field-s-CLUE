"""D5 probe with fake responses only; no network, no database."""

import io
import json
from urllib.error import HTTPError, URLError

import pytest

from app.config import Settings
from app.pesticide_probe import ENDPOINT, ProbeError, main, run

KEY = "synthetic-psis-key-123"
XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<service><totalCount>3</totalCount><buildTime>{KEY}</buildTime>
<list>
<item><cropName>고추</cropName><diseaseWeedName>탄저병</diseaseWeedName><useName>살균제</useName>
<pestiKorName>합성품목A</pestiKorName><pestiBrandName>합성상표A</pestiBrandName>
<compName>합성회사</compName><engName>synthetic-a</engName><pestiCode>1</pestiCode>
<diseaseUseSeq>10</diseaseUseSeq></item>
<item><cropName>고추</cropName><diseaseWeedName>역병</diseaseWeedName><useName>살균제</useName>
<pestiKorName>합성품목B</pestiKorName><pestiCode>2</pestiCode><diseaseUseSeq>11</diseaseUseSeq></item>
<item><cropName>오이</cropName><diseaseWeedName>탄저병</diseaseWeedName><useName>살균제</useName>
<pestiKorName>합성품목C</pestiKorName><pestiCode>3</pestiCode><diseaseUseSeq>12</diseaseUseSeq></item>
</list></service>""".encode()


class Response(io.BytesIO):
    status = 200
    headers = {"Content-Type": "text/xml;charset=UTF-8"}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Opener:
    def __init__(self, result):
        self.result, self.urls = result, []

    def open(self, request, timeout):
        self.urls.append(request.full_url)
        if isinstance(self.result, Exception):
            raise self.result
        return Response(self.result)


def settings(key=KEY):
    return Settings(_env_file=None, Pesticide_Registration_OPENAPI_KEY=key)


def test_probe_writes_fields_and_matching_rows_without_the_key(tmp_path):
    out = tmp_path / "probe.json"
    opener = Opener(XML)
    result = run(["--out", str(out)], settings(), opener)
    url = opener.urls[0]
    assert url.startswith(ENDPOINT + "?") and url.startswith("https://")
    assert "serviceCode=SVC01" in url and "apiKey=" in url
    written = out.read_text(encoding="utf-8")
    assert KEY not in written and result["header"]["buildTime"] == "[apiKey]"
    assert result["format"] == "xml" and result["item_count"] == 3
    assert result["matching_crop_and_disease"] == 1 and result["other_rows"] == 2
    assert result["sample_items"][0]["pestiBrandName"] == "합성상표A"
    assert result["guide_fields_missing"] == []
    assert json.loads(written)["request"]["apiKey"].startswith("<")


def test_file_mode_needs_no_key_or_network(tmp_path):
    saved = tmp_path / "saved.xml"
    saved.write_bytes(XML)
    result = run(["--file", str(saved), "--out", str(tmp_path / "o.json")], settings(""), None)
    assert result["source_mode"] == "operator_file" and result["endpoint"] is None
    assert result["matching_crop_and_disease"] == 1


@pytest.mark.parametrize("failure", [
    HTTPError(ENDPOINT, 403, "Forbidden", {}, None), URLError("refused"), TimeoutError(),
])
def test_failures_stop_without_falling_back_to_http(tmp_path, failure):
    opener = Opener(failure)
    with pytest.raises(ProbeError) as raised:
        run(["--out", str(tmp_path / "o.json")], settings(), opener)
    assert len(opener.urls) == 1 and opener.urls[0].startswith("https://")
    assert KEY not in str(raised.value) and "DB는 변경하지 않았습니다" in str(raised.value)
    assert not (tmp_path / "o.json").exists()


def test_missing_key_and_bad_param_are_refused(tmp_path, capsys, monkeypatch):
    with pytest.raises(ProbeError, match="Pesticide_Registration_OPENAPI_KEY"):
        run(["--out", str(tmp_path / "o.json")], settings(""), Opener(XML))
    with pytest.raises(ProbeError):
        run(["--out", str(tmp_path / "o.json"), "--param", "apiKey=x"], settings(), Opener(XML))
    monkeypatch.setenv("Pesticide_Registration_OPENAPI_KEY", "")
    assert main(["--out", str(tmp_path / "o.json"), "--file", str(tmp_path / "none")]) == 1
    assert "failed" in capsys.readouterr().out


def test_non_list_responses_keep_a_short_preview(tmp_path):
    error_body = f"<html><body>인증키 오류 {KEY}</body></html>".encode()
    result = run(["--out", str(tmp_path / "o.json")], settings(), Opener(error_body))
    assert result["item_count"] == 0 and KEY not in result["body_preview"]
    json_body = json.dumps({"service": {"total": 1, "list": [
        {"cropName": "고추", "diseaseWeedName": "탄저병", "pestiKorName": "합성"}]}}).encode()
    parsed = run(["--out", str(tmp_path / "j.json")], settings(), Opener(json_body))
    assert parsed["format"] == "json" and parsed["matching_crop_and_disease"] == 1
