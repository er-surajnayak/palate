/**
 * Style-boundary navigation between Modern Gastronomy (zero-Carbon) routes
 * and legacy IBM Carbon dashboard routes.
 *
 * Carbon's global stylesheet (imported by PortalProviders) is unlayered and
 * overrides Tailwind utilities. Next.js client-side navigation never unloads
 * a stylesheet, so crossing between the two worlds in the same document —
 * including via browser Back after a client-side crossing — leaves Carbon
 * CSS active on redesigned pages and breaks their layout (collapsed
 * sidebar, blue links, stacked cards; reproduced 2026-12-26).
 *
 * Rule: any navigation that crosses this boundary must be a full-page
 * (hard) navigation so each side loads in a clean document. Back/Forward
 * then restore the previous clean document instead of a polluted one.
 * As routes are redesigned, move them into NON_CARBON_ROUTES below and the
 * boundary follows automatically.
 */

// Redesigned dashboard routes that bypass the Carbon shell. `/dashboard`
// itself is handled exactly in isNonCarbonRoute so sub-routes stay Carbon
// until their own redesign slices land.
const NON_CARBON_DASHBOARD_ROUTES = [
  '/dashboard/restaurants',
  '/dashboard/onboarding',
  '/dashboard/tables',
  '/dashboard/qr',
  '/dashboard/analytics',
  '/dashboard/settings',
  '/dashboard/profile',
  '/dashboard/menu',
  '/dashboard/studio',
  '/dashboard/import',
  '/dashboard/review',
  '/dashboard/revisions',
  '/dashboard/orders',
  '/dashboard/service-requests',
  '/dashboard/staff',
  '/dashboard/billing',
  '/dashboard/subscription',
  '/dashboard/help',
];

// Redesigned routes outside the dashboard.
const NON_CARBON_PUBLIC_ROUTES = ['/', '/login', '/privacy', '/terms', '/reset-password', '/help'];

function stripQueryAndHash(path: string): string {
  return path.split(/[?#]/)[0] || '/';
}

export function isNonCarbonRoute(pathname: string | null | undefined): boolean {
  if (!pathname) return false;
  const path = stripQueryAndHash(pathname);
  if (path === '/dashboard' || path === '/dashboard/') return true;
  if (path === '/chef' || path.startsWith('/chef/')) return true;
  if (NON_CARBON_PUBLIC_ROUTES.includes(path)) return true;
  return NON_CARBON_DASHBOARD_ROUTES.some(
    (route) => path === route || path.startsWith(`${route}/`),
  );
}

export function isCarbonRoute(pathname: string | null | undefined): boolean {
  if (!pathname) return false;
  const path = stripQueryAndHash(pathname);
  return path.startsWith('/dashboard/') && !isNonCarbonRoute(path);
}

/** True when navigating from -> to crosses the Carbon/Tailwind boundary. */
export function crossesStyleBoundary(
  fromPathname: string | null | undefined,
  toHref: string,
): boolean {
  if (!toHref.startsWith('/')) return false; // external / hash links: untouched
  const fromCarbon = isCarbonRoute(fromPathname);
  const fromNonCarbon = isNonCarbonRoute(fromPathname);
  if (!fromCarbon && !fromNonCarbon) return false; // e.g. guest /m/[slug]
  const toCarbon = isCarbonRoute(toHref);
  const toNonCarbon = isNonCarbonRoute(toHref);
  if (!toCarbon && !toNonCarbon) return false;
  return fromCarbon !== toCarbon;
}

/** Programmatic equivalent of a hard link for cross-boundary redirects. */
export function hardNavigate(href: string, options?: { replace?: boolean }): void {
  if (typeof window === 'undefined') return;
  if (options?.replace) {
    window.location.replace(href);
  } else {
    window.location.assign(href);
  }
}

/**
 * Whether Carbon's stylesheet is present in the current document. Used by
 * the safety-net guard on redesigned routes; fresh documents for those
 * routes never contain it.
 */
export function documentHasCarbonStyles(): boolean {
  if (typeof document === 'undefined') return false;
  for (const sheet of Array.from(document.styleSheets)) {
    try {
      for (const rule of Array.from(sheet.cssRules)) {
        if (rule.cssText.includes('.cds--')) return true;
      }
    } catch {
      // Cross-origin sheet we cannot inspect; Carbon ships same-origin.
    }
  }
  return false;
}
