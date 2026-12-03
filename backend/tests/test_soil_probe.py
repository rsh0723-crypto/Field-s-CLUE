"""Soil/fertilizer OpenAPI probe with fake responses only; the key never appears."""

import io

import pytest

from app import soil_probe
from app.soil_probe import ProbeError, call, find_standard, flatten

KEY = "synthetic%2Bsoil%3Dkey"

XML = """<response><header><resultCode>00</resultCode><resultMsg>NORMAL</resultMsg></header>
<body><items><item><fstd_Crop_Code>{code}</fstd_Crop_Code><fstd_Crop_Nm>{name}</fstd_Crop_Nm>
<pre_Fert_N>5</pre_Fert_N></item></items></body></response>"""


class Ctx:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return io.BytesIO(self.body.encode())

    def __exit__(self, *exc):
        return False


class Fake:
    def __init__(self, names):
        self.names, self.requests = names, []

    def open(self, request, timeout):
        self.requests.append(request)
        code = request.full_url.split("fstd_Crop_Code=")[1][:5]
        return Ctx(XML.format(code=code, name=self.names.get(code, "합성작물")))


def test_flatten_reads_header_and_items():
    result = flatten(XML.format(code="00001", name="벼"))
    assert result["header"]["resultCode"] == "00"
    assert result["items"] == [{"fstd_Crop_Code": "00001", "fstd_Crop_Nm": "벼", "pre_Fert_N": "5"}]


def test_call_sends_decoded_key_over_https_without_accept_header():
    fake = Fake({})
    call(soil_probe.STANDARD, {"fstd_Crop_Code": "00001"}, KEY, fake)
    request = fake.requests[0]
    assert request.full_url.startswith("https://apis.data.go.kr/1390802/SoilEnviron/")
    assert "serviceKey=synthetic%2Bsoil%3Dkey" in request.full_url  # encoded once, not twice
    assert request.get_header("Accept") is None


def test_find_standard_reports_matches_every_crop_and_result_codes():
    report = find_standard("고추", KEY, "1-2,1001-1002", Fake({"01002": "고추(노지)"}),
                           sleep=lambda _: None)
    assert report["matches"] == [{"code": "01002", "name": "고추(노지)"}]
    assert [crop["code"] for crop in report["crops"]] == ["00001", "00002", "01001", "01002"]
    assert report["result_codes"] == {"00 NORMAL": 4} and report["stopped"] is None


def test_find_standard_stops_on_a_failed_request_and_says_where():
    class Missing(Fake):
        def open(self, request, timeout):
            from urllib.error import HTTPError
            raise HTTPError(request.full_url, 404, "Not Found", {}, None)

    report = find_standard("고추", KEY, "1-3", Missing({}), sleep=lambda _: None)
    assert report["stopped"].startswith("00001에서 멈춤: HTTP 404") and report["answered"] == 0


def test_other_hosts_and_echoed_keys_are_refused():
    with pytest.raises(ProbeError):
        call("https://example.invalid/x", {}, KEY, Fake({}))

    class Echo(Fake):
        def open(self, request, timeout):
            return Ctx(f"<r><item><a>{KEY}</a></item></r>")

    with pytest.raises(ProbeError, match="키"):
        call(soil_probe.STANDARD, {}, KEY, Echo({}))


def test_gateway_errors_show_their_message_without_the_key():
    from urllib.error import HTTPError

    body = (b"<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg>"
            b"<returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg>"
            b"<returnReasonCode>30</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>")

    class Rejecting(Fake):
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(body))

    with pytest.raises(ProbeError) as caught:
        call(soil_probe.STANDARD, {"fstd_Crop_Code": "00001"}, KEY, Rejecting({}))
    message = str(caught.value)
    assert "HTTP 400" in message and "SERVICE_KEY_IS_NOT_REGISTERED_ERROR" in message
    assert "synthetic" not in message


def test_plain_error_text_is_shortened_and_scrubbed():
    from urllib.error import HTTPError

    class Plain(Fake):
        def open(self, request, timeout):
            text = f"Bad request for key {KEY} " + "x" * 500
            raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(text.encode()))

    with pytest.raises(ProbeError) as caught:
        call(soil_probe.STANDARD, {}, KEY, Plain({}))
    assert "[키]" in str(caught.value) and "synthetic" not in str(caught.value)


def test_discover_marks_paths_the_gateway_does_not_know():
    from urllib.error import HTTPError

    from app.soil_probe import discover

    missing = (b"<r><errMsg>NO_OPENAPI_SERVICE_ERROR</errMsg>"
               b"<returnReasonCode>12</returnReasonCode></r>")

    class Gateway(Fake):
        def open(self, request, timeout):
            if request.full_url.split("?")[0].endswith("/getSoilExamInfo"):
                return Ctx("<r><header><resultCode>03</resultCode></header></r>")
            raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(missing))

    found = discover("SoilExam/V2", KEY, Gateway({}), sleep=lambda _: None)
    assert [item["path"] for item in found if item["exists"]] == ["SoilExam/V2/getSoilExamInfo"]


def test_unfamiliar_responses_come_with_a_preview():
    class Odd(Fake):
        def open(self, request, timeout):
            return Ctx("<response><body><data><PNU_CD>1</PNU_CD></data></body></response>")

    found = call(soil_probe.CHEMISTRY, {"STDG_CD": "5271033000"}, KEY, Odd({}))
    assert "<PNU_CD>1</PNU_CD>" in found["raw_preview"]


def test_find_prescription_codes_use_the_parcel_and_crop_code():
    class Rx(Fake):
        def open(self, request, timeout):
            self.requests.append(request)
            code = request.full_url.split("crop_Code=")[1][:5]
            name = {"04011": "고추(노지)"}.get(code, "합성작물")
            return Ctx(f"<r><header><result_Code>200</result_Code></header><items><item>"
                       f"<crop_Nm>{name}</crop_Nm></item></items></r>")

    fake = Rx({})
    report = find_standard("고추", KEY, "4010-4011", fake, sleep=lambda _: None,
                           url=soil_probe.PRESCRIPTION, code_param="crop_Code",
                           extra={"PNU_Code": soil_probe.SAMPLE_PNU})
    assert report["matches"] == [{"code": "04011", "name": "고추(노지)"}]
    assert "PNU_Code=5271033027106720012" in fake.requests[0].full_url
    assert "/FrtlzrUse/getSoilFrtlzrExamInfo?" in fake.requests[0].full_url
