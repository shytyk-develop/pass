import type { NextConfig } from "next";

// Without NEXT_PUBLIC_ENGINE: the real API when its address is known, otherwise the scripted demo.
const engine = process.env.NEXT_PUBLIC_ENGINE || (process.env.PASS_API_URL ? "api" : "mock");

/** Address of the Pass API (backend/). It stays on the server: the browser only ever sees /api. */
function apiUrl() {
  const url = process.env.PASS_API_URL?.trim().replace(/\/+$/, "");
  if (url) return url;
  if (process.env.NODE_ENV === "development") return "http://127.0.0.1:8000";
  throw new Error("Set PASS_API_URL to the Pass API's address, or NEXT_PUBLIC_ENGINE=mock for the demo.");
}

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  env: { NEXT_PUBLIC_ENGINE: engine },
  // The site and the API are on different domains, and browsers may refuse the API's cookie there.
  // Through /api it belongs to the site itself.
  rewrites() {
    if (engine !== "api") return [];
    return [{ source: "/api/:path*", destination: `${apiUrl()}/:path*` }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
