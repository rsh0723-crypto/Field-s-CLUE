// 화면 기능 켜기·끄기. 값은 빌드할 때 정해진다(NEXT_PUBLIC_ 변수).

/**
 * 사례 사진 첨부. 2026-11-21 결정: 제출 데모는 사진 없이 동작한다(서버에 영구 디스크가 없어
 * 재배포 때 파일이 사라짐, docs/fixed-demo.md). 저장소를 마련하면 `on`으로 다시 켠다.
 */
export const PHOTO_UPLOAD_ENABLED = process.env.NEXT_PUBLIC_PHOTO_UPLOAD === "on";
