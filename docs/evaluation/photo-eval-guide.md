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
| not_pepper | 고추가 아닌 사진 | 1 |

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
