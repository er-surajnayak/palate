import type { NextConfig } from 'next';
import withSerwistInit from '@serwist/next';

const withSerwist = withSerwistInit({
  swSrc: 'src/app/sw.ts',
  swDest: 'public/sw.js',
  reloadOnOnline: false,
  disable: process.env.NODE_ENV === 'development',
});

const workersStaging = process.env.NEXT_PUBLIC_PALATE_STAGING === 'true';

const nextConfig: NextConfig = {
  cacheComponents: !workersStaging,
  partialPrefetching: !workersStaging,
  allowedDevOrigins: [
    'localhost',
    '127.0.0.1',
    ...(process.env.PALATE_LAN_IP ? [process.env.PALATE_LAN_IP] : []),
  ],
};

export default withSerwist(nextConfig);
