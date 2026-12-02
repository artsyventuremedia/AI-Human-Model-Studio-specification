/** @type {import('next').NextConfig} */
const isExport = process.env.NEXT_OUTPUT === "export";

const nextConfig = {
  // Desktop (Tauri) embeds the static export; Docker uses the standalone server.
  output: isExport ? "export" : "standalone",
  images: { unoptimized: true },
  trailingSlash: isExport,
  reactStrictMode: true,
  transpilePackages: ["@ims/api-client", "@ims/shared-types"],
  poweredByHeader: false,
};

export default nextConfig;
