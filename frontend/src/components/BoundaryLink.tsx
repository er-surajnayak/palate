'use client';

import React from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { crossesStyleBoundary } from '@/lib/navigation-boundary';

type BoundaryLinkProps = React.AnchorHTMLAttributes<HTMLAnchorElement> & {
  href: string;
};

/**
 * Drop-in replacement for next/link at the Carbon/Tailwind style boundary.
 * Same-side navigation stays client-side; crossing between a Carbon route
 * and a redesigned (zero-Carbon) route renders a plain anchor so the
 * browser performs a full-page navigation and Carbon's global stylesheet
 * never leaks into the redesigned document (or vice versa). See
 * lib/navigation-boundary.ts.
 */
export const BoundaryLink = React.forwardRef<HTMLAnchorElement, BoundaryLinkProps>(
  function BoundaryLink({ href, children, ...rest }, ref) {
    const pathname = usePathname();
    if (crossesStyleBoundary(pathname, href)) {
      return (
        <a ref={ref} href={href} {...rest}>
          {children}
        </a>
      );
    }
    return (
      <Link ref={ref} href={href} {...rest}>
        {children}
      </Link>
    );
  },
);
