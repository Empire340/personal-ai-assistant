import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  ...(process.env.CF_PAGES ? { output: "export" as const } : {}),
};
export default nextConfig;
