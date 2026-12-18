const API_URL = process.env.API_URL ?? "http://127.0.0.1:8010";

/** @type {import('next').NextConfig} */
const nextConfig = {
  // Balasan agent bisa lebih dari 30 detik (batas bawaan proxy).
  experimental: { proxyTimeout: 90_000 },
  // Akar proyek frontend adalah folder ini, bukan folder induk repository.
  turbopack: { root: import.meta.dirname },
  // Browser hanya bicara ke Next.js; /api diteruskan ke FastAPI sehingga cookie tetap satu origin.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;
