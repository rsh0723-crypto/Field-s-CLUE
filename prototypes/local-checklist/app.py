import json
import os
from pathlib import Path
import secrets
import tempfile
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STATE = DATA / "checklist-responses.json"

LABELS = {
    "pending": "미확인",
    "done": "했어요",
    "later": "나중에",
    "unsure": "모르겠어요",
}

TOKEN = secrets.token_urlsafe(32)
KST = timezone(timedelta(hours=9))

HTML = """<!doctype html>
<html lang="ko">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>밭의단서 점검함</title>
<style>
body {
    font: 18px/1.6 system-ui;
    background: #f3f5ee;
    color: #243d2e;
    margin: 0;
}
main { max-width: 760px; margin: auto; padding: 24px 16px; }
article {
    background: white;
    padding: 20px;
    margin: 16px 0;
    border-radius: 14px;
}
button {
    font: inherit;
    padding: 10px;
    margin: 4px;
    border: 1px solid #78927e;
    border-radius: 8px;
    cursor: pointer;
}
button[aria-pressed=true] { background: #285b3d; color: white; }
.meta { font-size: 14px; color: #526457; overflow-wrap: anywhere; }
.evidence { white-space: pre-wrap; }
#error { color: #a22; }
#notice { color: #805309; }
summary { cursor: pointer; }
</style>

<main>
<h1>밭의단서 · 점검함</h1>
<button id="refresh">새로고침</button>
<p id="meta" class="meta"></p>
<p id="notice"></p>
<p id="message" role="status"></p>
<p id="error" role="alert"></p>
<section id="items"></section>
<p class="meta">
공식 자료와 예보를 참고한 점검 안내입니다.
병 진단·발병 확률·농약 처방을 제공하지 않습니다.<br>
기본 점검의 완료 상태는 직접 초기화할 때까지 유지됩니다.
</p>
</main>

<script>
const token = '__TOKEN__';
let current, busy = false;
const el = id => document.getElementById(id);

function add(tag, value, parent) {
    const e = document.createElement(tag);
    e.textContent = value;
    parent.append(e);
    return e;
}

async function request(path, options = {}) {
    const r = await fetch(path, options);
    const d = await r.json();
    if (!r.ok) throw Error(d.error);
    return d;
}

function render(d) {
    current = d;
    el('items').replaceChildren();

    el('meta').textContent =
        d.farm.name + ' · 남은 점검 ' + d.remaining +
        '개 · 예보 발표 ' + d.forecast.issued_at_kst;

    el('notice').textContent = d.forecast_expired
        ? '저장된 예보 기간이 지났습니다. 최신 예보와 점검표를 생성하세요.'
        : '저장된 점검표입니다. 새 예보 수집과 점검표 생성은 별도로 실행하세요.';

    for (const item of d.items) {
        const card = document.createElement('article');
        add('h2', item.title, card);
        add('p', '상태: ' + item.status, card);

        const choices = [
            ['done', '했어요'],
            ['later', '나중에'],
            ['unsure', '모르겠어요'],
            ['pending', '미확인으로 되돌리기']
        ];

        for (const [code, label] of choices) {
            const b = add('button', label, card);
            b.disabled = busy;
            b.setAttribute(
                'aria-pressed',
                String(item.status_code === code)
            );
            b.onclick = () => save(item.id, code);
        }

        const details = document.createElement('details');
        add('summary', '점검 근거 보기', details);
        add(
            'p',
            (item.evidence?.source || 'NCPMS') +
            ' · ' + (item.evidence?.field || ''),
            details
        );
        add(
            'p',
            item.evidence?.text || '제공된 근거 없음',
            details
        ).className = 'evidence';

        for (const p of item.forecast_evidence || []) {
            add(
                'p',
                p.time_kst +
                ' · 강수형태 ' + p.precipitation_type +
                ' · 강수량 원문 ' + p.precipitation_raw,
                details
            );
        }

        card.append(details);
        el('items').append(card);
    }
}

async function load() {
    if (busy) return;
    el('error').textContent = '';
    try {
        render(await request('/api/checklist'));
    } catch (e) {
        el('error').textContent = e.message;
    }
}

async function save(id, status) {
    if (busy) return;
    busy = true;
    render(current);
    el('error').textContent = '';
    el('message').textContent = '저장 중…';

    try {
        current = await request('/api/respond', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-Local-Token': token
            },
            body: JSON.stringify({
                filename: current.filename,
                item_id: id,
                status: status
            })
        });
        el('message').textContent = '응답을 저장했습니다.';
    } catch (e) {
        el('error').textContent = e.message;
        el('message').textContent = '저장하지 못했습니다.';
    } finally {
        busy = false;
        render(current);
    }
}

el('refresh').onclick = load;
load();
</script>
</html>
"""


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def state():
    result = (
        read(STATE)
        if STATE.exists()
        else {"schema_version": 1, "responses": []}
    )

    if (
        result.get("schema_version") != 1
        or not isinstance(result.get("responses"), list)
    ):
        raise ValueError(
            "응답 저장 파일 형식 오류. 기존 파일은 보존했습니다."
        )

    keys = set()

    for entry in result["responses"]:
        key = entry.get("key")

        if (
            not isinstance(key, str)
            or key in keys
            or entry.get("status_code") not in LABELS
        ):
            raise ValueError(
                "응답 저장 파일에 중복 또는 잘못된 상태가 있습니다."
            )

        keys.add(key)

    return result


def response_key(doc, item):
    farm = doc["farm"]

    prefix = (
        f"farm:{farm['stdg_cd']}:{farm['nx']}:{farm['ny']}"
        "|disease:D00000195"
    )

    if item["id"] in (
        "inspect-fruit",
        "check-previous-disease",
    ):
        return prefix + "|basic:" + item["id"]

    if item["id"] == "rain-fruit-check":
        return prefix + "|rain:" + doc["forecast"]["issued_at_kst"]

    raise ValueError("지원하지 않는 점검 항목입니다.")


def latest():
    files = sorted(DATA.glob("checklist-live-*.json"))

    if not files:
        raise ValueError(
            "data 폴더에 checklist-live 점검표가 없습니다."
        )

    path = files[-1]
    doc = read(path)

    if doc.get("mode") != "live" or doc.get("test_data") is not False:
        raise ValueError("실제 live 점검표만 사용할 수 있습니다.")

    farm = doc["farm"]

    if (
        str(farm["stdg_cd"]),
        str(farm["nx"]),
        str(farm["ny"]),
    ) != ("4717031022", "91", "107"):
        raise ValueError("안동 테스트 밭의 점검표가 아닙니다.")

    ids = [item["id"] for item in doc["items"]]

    if len(ids) != len(set(ids)):
        raise ValueError("점검 항목이 중복됩니다.")

    for item in doc["items"]:
        response_key(doc, item)

    return path, doc


def view():
    path, doc = latest()

    saved = {
        response["key"]: response
        for response in state()["responses"]
    }

    for item in doc["items"]:
        entry = saved.get(response_key(doc, item), {})
        code = entry.get("status_code", "pending")
        item.update(status_code=code, status=LABELS[code])

    doc["filename"] = path.name
    doc["remaining"] = sum(
        item["status_code"] != "done"
        for item in doc["items"]
    )

    doc["forecast_expired"] = (
        datetime.fromisoformat(doc["forecast"]["last_point_kst"])
        < datetime.now(KST)
    )

    return doc


def respond(payload):
    path, doc = latest()

    if payload["filename"] != path.name:
        raise ValueError(
            "새 점검표가 생겼습니다. 새로고침하세요."
        )

    code = payload["status"]

    if code not in LABELS:
        raise ValueError("잘못된 응답 상태입니다.")

    item = next(
        (
            item
            for item in doc["items"]
            if item["id"] == payload["item_id"]
        ),
        None,
    )

    if item is None:
        raise ValueError("점검 항목을 찾을 수 없습니다.")

    result = state()
    key = response_key(doc, item)

    result["responses"] = [
        response
        for response in result["responses"]
        if response["key"] != key
    ] + [
        {
            "key": key,
            "item_id": item["id"],
            "status_code": code,
            "updated_at_kst": datetime.now(KST).isoformat(),
        }
    ]

    fd, temp = tempfile.mkstemp(dir=DATA, suffix=".tmp")

    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig") as file:
            json.dump(result, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())

        os.replace(temp, STATE)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

    return view()


class Handler(BaseHTTPRequestHandler):
    def send(self, status, data, html=False):
        body = (
            data if html else json.dumps(data, ensure_ascii=False)
        ).encode("utf-8")

        self.send_response(status)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8"
            if html
            else "application/json; charset=utf-8",
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self):
        return self.headers.get("Host") == (
            f"127.0.0.1:{self.server.server_port}"
        )

    def do_GET(self):
        if not self.host_ok():
            return self.send(
                403, {"error": "잘못된 호스트입니다."}
            )

        if self.path == "/":
            return self.send(
                200,
                HTML.replace("__TOKEN__", TOKEN),
                html=True,
            )

        if self.path == "/api/checklist":
            try:
                return self.send(200, view())
            except (ValueError, KeyError, TypeError, OSError) as error:
                return self.send(400, {"error": str(error)})

        self.send(404, {"error": "없는 경로입니다."})

    def do_POST(self):
        if (
            not self.host_ok()
            or self.headers.get("X-Local-Token") != TOKEN
        ):
            return self.send(
                403, {"error": "페이지를 새로고침하세요."}
            )

        if self.path != "/api/respond":
            return self.send(
                404, {"error": "없는 경로입니다."}
            )

        try:
            length = int(self.headers.get("Content-Length", "0"))

            if not 0 < length <= 4096:
                raise ValueError("요청 크기 오류")

            payload = json.loads(self.rfile.read(length))
            self.send(200, respond(payload))

        except (ValueError, KeyError, TypeError, OSError) as error:
            self.send(400, {"error": str(error)})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", 8765), Handler)

    print("Server running: port 8765. Stop: Ctrl+C", flush=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()