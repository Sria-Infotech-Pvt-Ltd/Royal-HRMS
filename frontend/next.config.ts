import path from "node:path";
import { fileURLToPath } from "node:url";
import type { NextConfig } from "next";

// Destination for the /api/* proxy, called server-side by the Next.js
// process itself - NOT the same thing as the public origin the browser
// talks to. In local dev there's no reverse proxy in front of anything, so
// NEXT_PUBLIC_API_URL (e.g. http://localhost:8000) happens to be correct for
// both. In production, Nginx sits in front of both this Next.js server and
// Django, and NEXT_PUBLIC_API_URL is the public https://<domain> the browser
// uses - if this rewrite also targeted that public origin, the request would
// round-trip back out through Nginx and land on this same Next.js server
// again instead of reaching Django, looping forever. INTERNAL_API_URL (server
// env only, never NEXT_PUBLIC_-prefixed so it's never sent to the browser)
// must be set to Django's direct address (e.g. http://127.0.0.1:8003) in any
// environment that sits behind a reverse proxy.
const API_HOST =
  process.env.INTERNAL_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  // The browser (end-to-end) tests run their own dev server from this folder; a separate build folder keeps it from clashing with
  // the one you run yourself. Unset (the normal case) means the usual `.next`.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  // Pins the workspace root to this directory. Without this, Turbopack walks
  // up looking for lockfiles and finds the repo-root package-lock.json above
  // frontend/ too, so it guesses the wrong root and warns on every dev/build.
  turbopack: {
    root: path.dirname(fileURLToPath(import.meta.url)),
  },
  experimental: {
    // `next dev` keeps its compile cache in memory only. The on-disk one (.next/dev/cache, on by default since Next 16.1) is
    // never trimmed: it reached 14 GB in five days and filled the disk, after which every page failed with a 500 and
    // "Another write batch or compaction is already active". The cost: pages compile afresh after the dev server is restarted.
    turbopackFileSystemCacheForDev: false,
  },
  // Prevent Next.js from 308-redirecting /api/login/ → /api/login before the
  // rewrite runs. Without this, Django's APPEND_SLASH raises a RuntimeError on
  // POST because it cannot redirect and preserve the request body.
  skipTrailingSlashRedirect: true,
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${API_HOST}/api/:path*/`,
      },
    ];
  },
  images: {
    remotePatterns: [
      {
        protocol: "https",
        hostname: "res.cloudinary.com",
      },
      {
        // Actual media provider (see backend .env.example IMAGEKIT_* vars) -
        // without this, next/image refuses to render any uploaded file.
        protocol: "https",
        hostname: "ik.imagekit.io",
      },
    ],
  },
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Frame-Options",           value: "DENY" },
          { key: "X-Content-Type-Options",     value: "nosniff" },
          { key: "Referrer-Policy",            value: "strict-origin-when-cross-origin" },
          // HTTPS only for a year (the site is served over HTTPS by nginx; browsers ignore this header on plain-HTTP localhost).
          { key: "Strict-Transport-Security",  value: "max-age=31536000; includeSubDomains" },
          // Camera is used by Face ID punching and microphone by the voice assistant, on this site only; nothing else is allowed.
          { key: "Permissions-Policy",         value: "camera=(self), microphone=(self), geolocation=(self), payment=(), usb=(), interest-cohort=()" },
          // The directives below cannot break the app's own scripts or styles: no framing, no plugins, no <base> hijack, and
          // forms post only to this site. A full script/style policy needs nonces from proxy.ts and is a separate change.
          { key: "Content-Security-Policy",    value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'" },
        ],
      },
      {
        // Face-recognition model weights (public/models/): pinned, never-changing files that are ~7 MB in total.
        // Cached for 30 days so each browser downloads them once; swapping the recognition model also means
        // re-enrolling every employee (see FACE_RECOGNITION_MODEL_VERSION), at which point the files are renamed.
        source: "/models/:path*",
        headers: [
          { key: "Cache-Control", value: "public, max-age=2592000, stale-while-revalidate=86400" },
        ],
      },
    ];
  },
};

export default nextConfig;
