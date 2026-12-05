# 내 사진으로 사진 확인 평가하기

직접 찍은 고추 사진으로 앱의 사진 확인이 얼마나 맞는지 한 번에 잰다. 사진은 **내 컴퓨터의 `backend/data/local/` 아래**에만 두며 저장소에 올라가지 않는다(.gitignore). 저장소에는 합계 숫자만 남는다.

## 준비 (Windows PowerShell, 저장소 폴더에서)

```powershell
git pull
mkdir backend\data\local\photo-eval
```

사진 5~10장을 `backend\data\local\photo-eval\`에 복사한다.

| 종류(kind) | 뜻 | 권장 장수 |
| --- | --- | --- |
| healthy | 멀쩡한 고추 열매 | 2 |
| anthracnose | 탄저병 증상(움푹 꺼진 자국, 겹무늬, 주황 포자) | 2~3 |
| blight | 역병 증상(줄기 밑동 썩음, 포기 시듦) | 1~2 |
| unclear | 흐리거나 멀리서 찍은 사진 | 1 |
| not_crop | 밭 작물이 아닌 사진(예전 이름 `not_pepper`도 읽음) | 1 |

### 고추 병 전체(0006) 사진 · 2026-12-03

`kind`에 고추 병 이름(NCPMS 이름 그대로, 예: `흰가루병`, `모자이크병`, `점무늬병`)이나 `바이러스병`을 적을 수 있다.
바이러스 묶음의 병(누른모자이크병·모자이크병·옆맥투명병·위조병·원형반점병)은 기대 판정이 `바이러스병`이다.
병 이름이 하나라도 있으면 그 실행은 검토된 고추 관계 전체로 판정한다(이력 jsonl의 `cases: pepper`).
탄저병·역병 판정은 병이 많아지면 보류가 늘 수 있으니, 예전 이력과 비교할 때는 `cases`가 같은 줄끼리 본다.

사진이 1~2장뿐일 때는 단서가 한눈에 보이는 병을 고른다.

| 우선 | kind | 찍는 법 | expected_signs |
| --- | --- | --- | --- |
| 1 | `흰가루병` | 잎 뒷면을 뒤집어 흰 가루가 화면 절반 이상 차게, 그늘에서 | `CLUE_LEAF_WHITE_POWDER` |
| 2 | `바이러스병`(또는 `모자이크병`) | 얼룩덜룩한 새 잎 한두 장을 가까이, 잎맥이 보이게 | `CLUE_LEAF_MOSAIC` |

- 한 장에 한 부위만 담는다(잎이면 잎만). 앱의 '비슷한 병'도 같은 부위끼리 비교한다.
- 진단이 확인된 사진만 쓴다(농업기술센터 확인, 또는 증상이 원문과 분명히 같은 경우). 아니면 `note`에 '미확인'을 적고 판정 점수에서는 참고만 한다.
- 사진은 `backend\data\local\photo-eval\`에만 두고, 이력에는 합계만 남는다.

## 실행

1. 정답표 만들기: 사진 목록이 담긴 `labels.csv`가 생긴다.

   ```powershell
   py -m uv run --directory backend --no-sync python -m app.evaluation.photo_eval --dir data/local/photo-eval --template
   ```

2. `backend\data\local\photo-eval\labels.csv`를 엑셀로 열어 `kind` 칸을 채운다. `expected_signs`는 선택(예: `CLUE_FRUIT_SUNKEN_ROUND_SPOT`, 여러 개는 `;`).
3. AI를 부르지 않고 점검: 정답표·사진 형식·보낼 크기를 확인한다.

   ```powershell
   py -m uv run --directory backend --no-sync python -m app.evaluation.photo_eval --dir data/local/photo-eval --dry-run
   ```

4. 실행: 사진 1장당 OpenAI 1번 호출. 키는 루트 `.env`의 `OPENAI_API_KEY`, `OPENAI_MODEL`을 쓴다(채팅·문서에 붙이지 않는다).

   ```powershell
   py -m uv run --directory backend --no-sync python -m app.evaluation.photo_eval --dir data/local/photo-eval --label "사진 1차"
   ```

## 결과

- `backend\data\local\photo-eval\photo-eval.md`: 사진별로 AI가 본 상태·문장·단서·판정. 내 컴퓨터에만 있다.
- `docs/evaluation/photo-history.md`: 합계 한 줄(사진 상태 맞힘, 판정 일치, 병든 사진 맞힘, 멀쩡한 사진 보류, 다시 찍기 안내, 엉뚱한 병명). 이 파일만 커밋한다.
- 판정은 사람이 단서를 고치기 전, AI 제안을 그대로 둔 값이다.

## 다른 모델로 비교하기

사진 확인에만 쓸 모델을 `OPENAI_VISION_MODEL`로 바꿔 같은 사진을 다시 돌린다(비우면 `OPENAI_MODEL`). 이름표에 모델을 적을 필요는 없다. 이력 표에 모델·응답 시간·1장당 추정 비용이 함께 남는다.

```powershell
$env:OPENAI_VISION_MODEL = "gpt-5.4-mini"
py -m uv run --directory backend --no-sync python -m app.evaluation.photo_eval --dir data/local/photo-eval --label "사진 1차"
```

- 생각(추론)형 모델(gpt-5 계열, o 계열)은 생각 단계 ‘낮음’과 넉넉한 답 길이로 부른다. 답이 잘리면 `응답 미완료: max_output_tokens`가 실패 이유로 나온다.
- 추정 비용은 실제 토큰 수에 가격표(2026-11-26 확인, 1달러 1,400원)를 곱한 값이다. 정확한 금액은 OpenAI 사용량 화면에서 확인한다.
- 앱에 적용하려면 Render 환경변수에 `OPENAI_VISION_MODEL`을 넣는다. 글 단서 제안·자유 질문은 `OPENAI_MODEL`을 그대로 쓴다.

## 지식그래프 vs AI 단독 (같은 사진·문장, 2026-12-04)

같은 사진을 A(앱 방식: AI는 단서만 고르고 지식그래프 규칙이 판정)와 B(AI에게 바로 "무슨 병이고 어떻게 하나요?")로 3번씩 묻는다.
`kind`에 탄저병·역병 외의 병 이름이 하나라도 있으면 검토된 고추 관계 전체로 판정한다. B의 답은 NCPMS 병 이름·기록된 별칭으로 읽고, 바이러스 묶음은 묶음 안 병 이름도 맞음으로 센다.

```powershell
py -m uv run --directory backend --no-sync python -m app.evaluation.kg_ablation --photos data/local/photo-eval --photos-only --label "새 병 사진"
py -m uv run --directory backend --no-sync python -m app.evaluation.kg_ablation --cases pepper --label "고추 병 전체 문장"
```

결과 합계는 `docs/evaluation/kg-history.md`에 쌓인다(입력 칸에 '고추 병 전체' 표시). 사례별 답은 사진 폴더(또는 임시 폴더)의 `kg-ablation.md`에만 남는다.

채점 방법을 고친 뒤에는 AI를 다시 부르지 않고 저장된 답으로 다시 채점한다(2026-12-05, `--rescore`). B의 병 이름을 다시 읽고 모든 지표를 다시 계산해 `kg-ablation.md`·`.json`을 고쳐 쓴다.

```powershell
.\.venv\Scripts\python.exe -m app.evaluation.kg_ablation --rescore data\local\photo-eval-3\kg-ablation.json --label "새 병 사진 16장 (재채점)"
```
