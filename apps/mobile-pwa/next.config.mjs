/** @type {import('next').NextConfig} */
const nextConfig = {
  // Static export served by the Hub gateway (FastAPI) at /app — ADR 0006.
  output: "export",
  basePath: "/app",
  // Directory-style URLs so StaticFiles(html=True) resolves /app/ → index.html.
  trailingSlash: true,
};

export default nextConfig;
