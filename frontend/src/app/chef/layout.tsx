import { PortalProviders } from '@/components/PortalProviders';

export default function ChefLayout({ children }: { children: React.ReactNode }) {
  return <PortalProviders>{children}</PortalProviders>;
}
