import { Suspense } from 'react';
import type { Metadata, Viewport } from 'next';
import { Fraunces, Manrope } from 'next/font/google';
import { QueryProvider } from '@/components/QueryProvider';
import { CarbonLeakGuard } from '@/components/CarbonLeakGuard';
import '@/styles/tokens.css';
import '@/styles/print.css';

const fraunces = Fraunces({ subsets: ['latin'], variable: '--font-fraunces' });
const manrope = Manrope({ subsets: ['latin'], variable: '--font-manrope' });

export const metadata: Metadata = {
  title: 'Palate — Digital Dining Platform',
  description: 'Palate by NayakLabs — AI-powered menu ingestion, management, and mobile dining experience',
  manifest: '/manifest.webmanifest',
  appleWebApp: {
    capable: true,
    statusBarStyle: 'default',
    title: 'Palate',
  },
  icons: {
    apple: '/icons/apple-touch-icon.png',
  },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: '#FAF7F2' },
    { media: '(prefers-color-scheme: dark)', color: '#141210' },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${fraunces.variable} ${manrope.variable}`}>
      <body>
        <QueryProvider>
          <Suspense fallback={null}>
            <CarbonLeakGuard />
          </Suspense>
          {children}
        </QueryProvider>
      </body>
    </html>
  );
}
