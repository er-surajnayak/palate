'use client';

import { useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { documentHasCarbonStyles, isNonCarbonRoute } from '@/lib/navigation-boundary';

const RELOAD_GUARD_KEY = 'palate-carbon-leak-reload-at';

/**
 * Safety net for the Carbon/Tailwind style boundary: if a redesigned
 * (zero-Carbon) route ever renders in a document that already contains
 * Carbon's stylesheet — a missed cross-boundary link, a bfcache restore of
 * a polluted document, a future route — reload once into a clean document
 * instead of showing the broken layout. Cross-boundary links should use
 * BoundaryLink/hardNavigate so this never triggers in normal flow; the
 * sessionStorage timestamp prevents any reload loop.
 */
export function CarbonLeakGuard() {
  const pathname = usePathname();

  useEffect(() => {
    if (!isNonCarbonRoute(pathname)) return;

    const check = () => {
      if (!documentHasCarbonStyles()) return;
      const last = Number(sessionStorage.getItem(RELOAD_GUARD_KEY) ?? 0);
      if (Date.now() - last < 10_000) return; // already reloaded; never loop
      sessionStorage.setItem(RELOAD_GUARD_KEY, String(Date.now()));
      window.location.reload();
    };

    check();
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) check();
    };
    window.addEventListener('pageshow', onPageShow);
    return () => window.removeEventListener('pageshow', onPageShow);
  }, [pathname]);

  return null;
}
