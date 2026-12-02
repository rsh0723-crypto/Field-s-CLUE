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


def test_find_standard_scans_codes_by_crop_name():
    found = find_standard("고추", KEY, 1, 4, Fake({"00003": "고추(노지)"}), sleep=lambda _: None)
    assert found == [{"code": "00003", "name": "고추(노지)"}]


def test_other_hosts_and_echoed_keys_are_refused():
    with pytest.raises(ProbeError):
        call("https://example.invalid/x", {}, KEY, Fake({}))

    class Echo(Fake):
        def open(self, request, timeout):
            return Ctx(f"<r><item><a>{KEY}</a></item></r>")

    with pytest.raises(ProbeError, match="키"):
        call(soil_probe.STANDARD, {}, KEY, Echo({}))
