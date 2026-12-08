/** @type {import('next').NextConfig} */
const nextConfig = {
  // Running `next dev` inside Docker with a bind-mounted `.next` folder can
  // lead to stale/partial artifacts and missing `/_next/static/*` files.
  // Allow overriding the build output dir to keep dev/prod artifacts separate.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  experimental: {
    typedRoutes: false
  }
};

export default nextConfig;
