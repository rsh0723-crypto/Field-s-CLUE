import type { NextConfig } from "next";

const config: NextConfig = {
  poweredByHeader: false,
  output: process.env.FIELD_CLUE_ANDROID_EXPORT === "1" ? "export" : undefined,
};
export default config;
