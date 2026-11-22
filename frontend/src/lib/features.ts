// 화면 기능 켜기·끄기. 값은 빌드할 때 정해진다(NEXT_PUBLIC_ 변수).

/**
 * 사례 사진 첨부. 2026-11-22 결정: 운영 서버에 영구 디스크(PHOTO_UPLOAD_DIR)를 붙여 다시 켠다.
 * 저장소가 없는 환경에서는 빌드 변수 `NEXT_PUBLIC_PHOTO_UPLOAD=off`로 끌 수 있다.
 */
export const PHOTO_UPLOAD_ENABLED = process.env.NEXT_PUBLIC_PHOTO_UPLOAD !== "off";
