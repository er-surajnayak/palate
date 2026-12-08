import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  allowedDevOrigins: [
    'localhost',
    '127.0.0.1',
    ...(process.env.PALATE_LAN_IP ? [process.env.PALATE_LAN_IP] : []),
  ],
};

export default nextConfig;
