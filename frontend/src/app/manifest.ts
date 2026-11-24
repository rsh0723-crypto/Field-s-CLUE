import type { MetadataRoute } from "next";

export const dynamic = "force-static";

/** Lets phones install the site as an app icon that opens full screen (홈 화면에 추가). */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "밭의단서",
    short_name: "밭의단서",
    description: "내 밭의 기록에서 찾는 다음 계절의 단서",
    lang: "ko",
    start_url: "/",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#f7f6f0",
    theme_color: "#f7f6f0",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
