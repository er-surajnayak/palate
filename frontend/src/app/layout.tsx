import type { Metadata } from 'next';
import '@carbon/styles/css/styles.css';
import '@/styles/globals.scss';
import { Providers } from '@/components/Providers';

export const metadata: Metadata = {
  title: 'Palate — Restaurant Management Dashboard',
  description: 'Palate by NayakLabs — AI-powered menu ingestion & management platform',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
