import type { NextConfig } from "next";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8001";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  experimental: {
    // Dify Agent 응답(RAG + tool call + 로컬 LLM)은 10~60초 걸릴 수 있다. 기본 30초 → 3분
    proxyTimeout: 180_000,
    // 오디오 업로드가 rewrite 프록시를 지난다. 기본 10MB면 긴 회의 녹음이 잘려 socket hang up(500)이 난다.
    // backend AUDIO_MAX_UPLOAD_MB(기본 200)와 맞춘다 — 실제 크기 검증은 backend가 한다.
    proxyClientMaxBodySize: "200mb",
  },
  // 브라우저(클라이언트 컴포넌트)의 /api/* 요청을 FastAPI backend로 전달
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/api/:path*` }];
  },
};

export default nextConfig;
