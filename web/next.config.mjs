const API_URL = process.env.API_URL ?? "http://127.0.0.1:8010";

/** @type {import('next').NextConfig} */
const nextConfig = {
  // Balasan agent bisa lebih dari 30 detik (batas bawaan proxy).
  experimental: { proxyTimeout: 90_000 },
  // Akar proyek frontend adalah folder ini, bukan folder induk repository.
  turbopack: { root: import.meta.dirname },
  // Browser hanya bicara ke Next.js; /api diteruskan ke FastAPI sehingga cookie tetap satu origin.
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_URL}/api/:path*` },
      // Server MCP online dan metadata OAuth-nya. Alamat ini yang ditempel pengguna di Claude.
      { source: "/mcp", destination: `${API_URL}/api/mcp` },
      { source: "/.well-known/oauth-protected-resource", destination: `${API_URL}/api/oauth/protected-resource` },
      { source: "/.well-known/oauth-protected-resource/mcp", destination: `${API_URL}/api/oauth/protected-resource` },
      { source: "/.well-known/oauth-authorization-server", destination: `${API_URL}/api/oauth/server-metadata` },
    ];
  },
  // Halaman izin tidak boleh ditampilkan di dalam situs lain (clickjacking).
  async headers() {
    return [{
      source: "/otorisasi",
      headers: [
        { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "no-referrer" },
      ],
    }];
  },
};

export default nextConfig;
