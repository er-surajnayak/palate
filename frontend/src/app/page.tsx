'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { SkeletonText } from '@carbon/react';
import { useAuth } from '@/context/AuthContext';

export default function HomePage() {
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
