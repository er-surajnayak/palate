'use client';

import { ManagerShell } from '@/components/ManagerShell';
import { HelpCenterView } from '@/components/help/HelpCenterView';

export default function DashboardHelpPage() {
  return (
    <ManagerShell>
      <HelpCenterView basePath="/dashboard/help" variant="dashboard" />
    </ManagerShell>
  );
}
