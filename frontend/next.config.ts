import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  // Proxy API calls to backend in development — avoids CORS issues
  async rewrites() {
    if (process.env.NODE_ENV !== "production") {
      return [
        {
          source: "/api/:path*",
          destination: `${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}/api/:path*`,
        },
      ];
    }
    return [];
  },
  // Production hardening
  poweredByHeader: false,
  reactStrictMode: true,
  // Image optimisation (allow backend host if it serves images)
  images: {
    remotePatterns: [
      { protocol: "https", hostname: "**.agentos.io" },
    ],
  },
};

export default nextConfig;
