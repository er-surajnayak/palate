'use client';

import React, { useEffect, useState } from 'react';
import { BoundaryLink as Link } from '@/components/BoundaryLink';
import { hardNavigate } from '@/lib/navigation-boundary';
import { usePathname } from 'next/navigation';
import {
  Header,
  HeaderContainer,
  HeaderGlobalAction,
  HeaderGlobalBar,
  HeaderMenuButton,
  HeaderName,
  InlineNotification,
  Select,
  SelectItem,
  SideNav,
  SideNavItems,
  SideNavLink,
  SkeletonText,
  Tag,
} from '@carbon/react';
import {
  Analytics,
  Asleep,
  Building,
  Compare,
  Dashboard,
  DocumentImport,
  Grid,
  Light,
  Logout,
  MagicWand,
  QrCode,
  Restaurant,
  Settings,
  Store,
  Version,
} from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { usePalateTheme } from '@/context/ThemeContext';

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const {
    ready,
    user,
    isChef,
    authMode,
    restaurants,
    activeRestaurant,
    menus,
    activeMenu,
    setActiveRestaurantId,
    setActiveMenuId,
    logout,
    canManageMenus,
    canManageSettings,
  } = useAuth();
  const { theme, toggleTheme } = usePalateTheme();
  const [isSideNavExpanded, setIsSideNavExpanded] = useState(true);

  useEffect(() => {
    if (!ready) return;
    if (!user) {
      hardNavigate('/login', { replace: true });
    } else if (isChef) {
      hardNavigate('/chef', { replace: true });
    }
  }, [ready, user, isChef]);

  if (!ready || !user || isChef) {
    return (
      <div style={{ padding: '4rem 2rem' }}>
        <SkeletonText paragraph lineCount={4} />
      </div>
    );
  }

  return (
    <HeaderContainer
      render={() => (
        <>
          <Header aria-label="Palate Restaurant Dashboard">
            <HeaderMenuButton
              aria-label={isSideNavExpanded ? 'Close menu' : 'Open menu'}
              onClick={() => setIsSideNavExpanded((p) => !p)}
              isActive={isSideNavExpanded}
            />
            <HeaderName as={Link} href="/dashboard" prefix="Palate">
              by NayakLabs
            </HeaderName>
            <HeaderGlobalBar>
              {activeRestaurant && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', paddingRight: '0.5rem' }}>
                  <Tag type="blue" size="sm">
                    {activeRestaurant.role?.toUpperCase()}
                  </Tag>
                </div>
              )}
              <HeaderGlobalAction
                aria-label="Toggle light or dark theme"
                tooltipAlignment="end"
                onClick={toggleTheme}
              >
                {theme === 'g10' ? <Asleep size={20} /> : <Light size={20} />}
              </HeaderGlobalAction>
              <HeaderGlobalAction
                aria-label="Sign out"
                tooltipAlignment="end"
                onClick={() => {
                  logout();
                  hardNavigate('/login');
                }}
              >
                <Logout size={20} />
              </HeaderGlobalAction>
            </HeaderGlobalBar>

            <SideNav
              aria-label="Dashboard navigation"
              expanded={isSideNavExpanded}
              onOverlayClick={() => setIsSideNavExpanded(false)}
            >
              <div style={{ padding: '1rem', borderBottom: '1px solid var(--cds-border-subtle)' }}>
                {restaurants.length > 0 && (
                  <Select
                    id="workspace-restaurant-select"
                    labelText="Restaurant"
                    size="sm"
                    value={activeRestaurant?.id ?? ''}
                    onChange={(e) => setActiveRestaurantId(e.target.value)}
                  >
                    {restaurants.map((r) => (
                      <SelectItem key={r.id} value={r.id} text={r.name} />
                    ))}
                  </Select>
                )}
                {menus.length > 0 && (
                  <div style={{ marginTop: '0.75rem' }}>
                    <Select
                      id="workspace-menu-select"
                      labelText="Active Menu"
                      size="sm"
                      value={activeMenu?.id ?? ''}
                      onChange={(e) => setActiveMenuId(e.target.value)}
                    >
                      {menus.map((m) => (
                        <SelectItem key={m.id} value={m.id} text={m.name} />
                      ))}
                    </Select>
                  </div>
                )}
              </div>

              <SideNavItems>
                <SideNavLink
                  as={Link}
                  href="/dashboard/restaurants"
                  renderIcon={Store}
                  isActive={pathname === '/dashboard/restaurants'}
                >
                  All Restaurants
                </SideNavLink>
                <SideNavLink
                  as={Link}
                  href="/dashboard"
                  renderIcon={Dashboard}
                  isActive={pathname === '/dashboard'}
                >
                  Overview
                </SideNavLink>
                {canManageMenus && (
                  <SideNavLink
                    as={Link}
                    href="/dashboard/studio"
                    renderIcon={MagicWand}
                    isActive={pathname === '/dashboard/studio'}
                  >
                    AI Menu Studio
                  </SideNavLink>
                )}
                <SideNavLink
                  as={Link}
                  href="/dashboard/profile"
                  renderIcon={Building}
                  isActive={pathname === '/dashboard/profile'}
                >
                  Restaurant Profile
                </SideNavLink>
                {canManageMenus && (
                  <SideNavLink
                    as={Link}
                    href="/dashboard/import"
                    renderIcon={DocumentImport}
                    isActive={pathname === '/dashboard/import'}
                  >
                    Import Menu
                  </SideNavLink>
                )}
                <SideNavLink
                  as={Link}
                  href="/dashboard/menu"
                  renderIcon={Restaurant}
                  isActive={pathname === '/dashboard/menu'}
                >
                  Menu Editor
                </SideNavLink>
                {canManageMenus && (
                  <SideNavLink
                    as={Link}
                    href="/dashboard/review"
                    renderIcon={Compare}
                    isActive={pathname === '/dashboard/review'}
                  >
                    Change Review
                  </SideNavLink>
                )}
                <SideNavLink
                  as={Link}
                  href="/dashboard/revisions"
                  renderIcon={Version}
                  isActive={pathname === '/dashboard/revisions'}
                >
                  Publish &amp; History
                </SideNavLink>
                <SideNavLink
                  as={Link}
                  href="/dashboard/tables"
                  renderIcon={Grid}
                  isActive={pathname === '/dashboard/tables'}
                >
                  Tables
                </SideNavLink>
                <SideNavLink
                  as={Link}
                  href="/dashboard/qr"
                  renderIcon={QrCode}
                  isActive={pathname === '/dashboard/qr'}
                >
                  QR Codes
                </SideNavLink>
                <SideNavLink
                  as={Link}
                  href="/dashboard/analytics"
                  renderIcon={Analytics}
                  isActive={pathname === '/dashboard/analytics'}
                >
                  Analytics
                </SideNavLink>
                {canManageSettings && (
                  <SideNavLink
                    as={Link}
                    href="/dashboard/settings"
                    renderIcon={Settings}
                    isActive={pathname === '/dashboard/settings'}
                  >
                    Restaurant Settings
                  </SideNavLink>
                )}
              </SideNavItems>
            </SideNav>
          </Header>

          <main className={`palate-main ${isSideNavExpanded ? 'palate-main-with-nav' : ''}`}>
            {authMode?.mode === 'development' && (
              <div style={{ marginBottom: '1rem' }}>
                <InlineNotification
                  kind="info"
                  lowContrast
                  hideCloseButton
                  title="Development Authentication Active"
                  subtitle="Using isolated local RS256 development tokens (PALATE_ENV=local). Live Supabase Auth is disabled."
                />
              </div>
            )}
            {children}
          </main>
        </>
      )}
    />
  );
}
