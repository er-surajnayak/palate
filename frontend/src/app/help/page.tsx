import type { Metadata } from 'next';
import Link from 'next/link';
import { HelpCenterView } from '@/components/help/HelpCenterView';

export const metadata: Metadata = {
  title: 'Help Center — Palate by Nayak Labs',
  description:
    'Task-based guides for Palate: getting started, Menu Studio & imports, Ask Palate & AI credits, Tables/QR, billing, and troubleshooting.',
};

export default function PublicHelpPage() {
  return (
    <main className="min-h-screen bg-porcelain font-sans text-espresso">
      <header className="mx-auto flex max-w-5xl items-center justify-between px-5 py-5 sm:px-8">
        <Link
          href="/"
          className="leading-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
        >
          <span className="font-display text-3xl font-semibold">palate.</span>
          <span className="mt-1 block text-[10px] font-bold tracking-[0.22em] text-text-muted">
            A NAYAKLABS PRODUCT
          </span>
        </Link>
        <div className="flex items-center gap-5 text-sm font-semibold">
          <Link
            href="/privacy"
            className="text-text-muted hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
          >
            Privacy
          </Link>
          <Link
            href="/login"
            className="text-paprika hover:text-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
          >
            Sign in
          </Link>
        </div>
      </header>

      <div className="mx-auto max-w-5xl px-5 pb-20 pt-4 sm:px-8 sm:pt-8">
        <HelpCenterView basePath="/help" variant="public" />
      </div>

      <footer className="border-t border-border py-8">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4 px-5 text-sm text-text-muted sm:px-8">
          <p>
            <span className="font-display text-xl font-semibold text-espresso">
              palate.
            </span>{' '}
            A NayakLabs product
          </p>
          <div className="flex items-center gap-6">
            <Link href="/privacy" className="font-medium hover:text-paprika">
              Privacy
            </Link>
            <p>@nayaklabs.si</p>
          </div>
        </div>
      </footer>
    </main>
  );
}
