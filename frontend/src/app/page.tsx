'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { SkeletonText } from '@carbon/react';
import { PortalProviders } from '@/components/PortalProviders';
import { useAuth } from '@/context/AuthContext';

function HomeRedirect() {
  const router = useRouter();
  const { ready, user } = useAuth();

  useEffect(() => {
    if (!ready) return;
    router.replace(user ? '/dashboard' : '/login');
  }, [ready, user, router]);

  return (
    <div style={{ padding: '4rem 2rem' }}>
      <SkeletonText paragraph lineCount={3} />
    </div>
  );
}

export default function HomePage() {
  return (
    <PortalProviders>
      <HomeRedirect />
    </PortalProviders>
  );
}
