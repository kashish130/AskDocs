import type { NextConfig } from "next";

// Where the FastAPI backend runs. The browser only ever talks to this Next.js server
// at /api/...; Next forwards those requests, so the backend needs no CORS settings.
const API_URL = process.env.ASKDOCS_API_URL ?? "http://localhost:8000";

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
    // The backend accepts 25 MB uploads; Next's proxy buffers only 10 MB by default.
    // Leave headroom for the multipart wrapper so the backend's own 413 message shows.
    proxyClientMaxBodySize: 30 * 1024 * 1024,
    // The first question loads the embedding model and an LLM answer can take a while:
    // don't let the proxy give up before the backend does.
    proxyTimeout: 180_000,
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/:path*` }];
  },
};

export default nextConfig;
