import type { NextConfig } from "next";

// `standalone` gives the Docker image a self-contained server (web/Dockerfile); Vercel ignores it.
const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  images: { unoptimized: true },
};

export default config;
