'use client';

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  apiFetch,
  configureApiAuth,
  type ChefRestaurantSummary,
  type MenuResponse,
  type RestaurantResponse,
  type UserProfileResponse,
} from '@/lib/api-client';
import { getSupabaseClient } from '@/lib/supabase';

export interface AuthModeInfo {
  // Backend has returned 'live', 'development' and (on Render) 'production';
  // only 'development' changes UI behaviour, so tolerate any string.
  mode: string;
  dev_auth_enabled: boolean;
  google_oauth_ready: boolean;
}

export interface SignUpResult {
  /** True when signup returned a session immediately (email confirmation off). */
  hasSession: boolean;
}

interface AuthContextValue {
  ready: boolean;
  authMode: AuthModeInfo | null;
  accessToken: string | null;
  user: UserProfileResponse | null;
  isChef: boolean;
  chefRestaurants: ChefRestaurantSummary[];
  restaurants: RestaurantResponse[];
  activeRestaurant: RestaurantResponse | null;
  menus: MenuResponse[];
  activeMenu: MenuResponse | null;
  setActiveRestaurantId: (id: string) => void;
  setActiveMenuId: (id: string) => void;
  refreshWorkspaces: () => Promise<void>;
  devLogin: (email: string, fullName?: string) => Promise<void>;
  chefLogin: (email: string, password: string) => Promise<void>;
  liveLogin: (email: string, password: string) => Promise<void>;
  liveSignUp: (email: string, password: string, fullName?: string) => Promise<SignUpResult>;
  /** Error from an OAuth redirect return (e.g. Google sign-in failed/expired). */
  authError: string | null;
  clearAuthError: () => void;
  recoverPassword: (email: string) => Promise<void>;
  logout: () => void;
  canManageMenus: boolean;
  canManageSettings: boolean;
  canUpdateAvailability: boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const TOKEN_STORAGE_KEY = 'palate_access_token';
const REFRESH_STORAGE_KEY = 'palate_refresh_token';
const ACTIVE_REST_KEY = 'palate_active_restaurant_id';
const ACTIVE_MENU_KEY = 'palate_active_menu_id';

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [ready, setReady] = useState(false);
  const [authMode, setAuthMode] = useState<AuthModeInfo | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);
  const [user, setUser] = useState<UserProfileResponse | null>(null);
  const [chefRestaurants, setChefRestaurants] = useState<ChefRestaurantSummary[]>([]);
  const [restaurants, setRestaurants] = useState<RestaurantResponse[]>([]);
  const [activeRestaurantId, setActiveRestaurantIdState] = useState<string | null>(null);
  const [menus, setMenus] = useState<MenuResponse[]>([]);
  const [activeMenuId, setActiveMenuIdState] = useState<string | null>(null);
  const refreshPromiseRef = useRef<Promise<string | null> | null>(null);
  const switchSeqRef = useRef<number>(0);

  const logout = useCallback(() => {
    const token =
      typeof window !== 'undefined' ? sessionStorage.getItem(TOKEN_STORAGE_KEY) : null;
    if (token) {
      apiFetch('/api/v1/auth/logout', { method: 'POST', headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
    }
    const supabase = getSupabaseClient();
    if (supabase) {
      supabase.auth.signOut().catch(() => {});
    }
    setAccessToken(null);
    setUser(null);
    setChefRestaurants([]);
    setRestaurants([]);
    setMenus([]);
    setActiveRestaurantIdState(null);
    setActiveMenuIdState(null);
    if (typeof window !== 'undefined') {
      sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      sessionStorage.removeItem(REFRESH_STORAGE_KEY);
      localStorage.removeItem(ACTIVE_REST_KEY);
      localStorage.removeItem(ACTIVE_MENU_KEY);
    }
    queryClient.clear();
  }, [queryClient]);

  const tryRefresh = useCallback(async (): Promise<string | null> => {
    if (refreshPromiseRef.current) {
      return refreshPromiseRef.current;
    }
    const run = (async () => {
      const refresh =
        typeof window !== 'undefined' ? sessionStorage.getItem(REFRESH_STORAGE_KEY) : null;
      if (!refresh || refresh.startsWith('dev-refresh-')) {
        logout();
        return null;
      }
      try {
        const supabase = getSupabaseClient();
        if (supabase) {
          const { data, error } = await supabase.auth.refreshSession({ refresh_token: refresh });
          if (!error && data.session) {
            sessionStorage.setItem(TOKEN_STORAGE_KEY, data.session.access_token);
            sessionStorage.setItem(REFRESH_STORAGE_KEY, data.session.refresh_token);
            setAccessToken(data.session.access_token);
            return data.session.access_token;
          }
        }
        const res = await apiFetch<{ access_token: string; refresh_token?: string }>(
          '/api/v1/auth/refresh',
          {
            method: 'POST',
            skipAuth: true,
            body: JSON.stringify({ refresh_token: refresh }),
          }
        );
        sessionStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
        if (res.refresh_token) sessionStorage.setItem(REFRESH_STORAGE_KEY, res.refresh_token);
        setAccessToken(res.access_token);
        return res.access_token;
      } catch {
        logout();
        return null;
      } finally {
        refreshPromiseRef.current = null;
      }
    })();
    refreshPromiseRef.current = run;
    return run;
  }, [logout]);

  useEffect(() => {
    configureApiAuth(() => accessToken, tryRefresh);
  }, [accessToken, tryRefresh]);

  const loadWorkspaces = useCallback(async (tokenOverride?: string) => {
    const hdrs = tokenOverride ? { Authorization: `Bearer ${tokenOverride}` } : undefined;
    const me = await apiFetch<UserProfileResponse>('/api/v1/auth/me', { headers: hdrs });
    setUser(me);
    if (me.account_role === 'chef') {
      const assigned = await apiFetch<ChefRestaurantSummary[]>('/api/v1/chef/restaurants', {
        headers: hdrs,
      });
      setChefRestaurants(assigned);
      setRestaurants([]);
      setMenus([]);
      setActiveRestaurantIdState(null);
      setActiveMenuIdState(null);
      return;
    }
    setChefRestaurants([]);
    const rests = await apiFetch<RestaurantResponse[]>('/api/v1/restaurants', { headers: hdrs });
    setRestaurants(rests);

    const savedRest =
      typeof window !== 'undefined' ? localStorage.getItem(ACTIVE_REST_KEY) : null;
    const chosenRest = rests.find((r) => r.id === savedRest)?.id ?? rests[0]?.id ?? null;
    setActiveRestaurantIdState(chosenRest);

    if (chosenRest) {
      const menuList = await apiFetch<MenuResponse[]>(
        `/api/v1/restaurants/${chosenRest}/menus`,
        { headers: hdrs }
      );
      setMenus(menuList);
      const savedMenu =
        typeof window !== 'undefined' ? localStorage.getItem(ACTIVE_MENU_KEY) : null;
      const chosenMenu = menuList.find((m) => m.id === savedMenu)?.id ?? menuList[0]?.id ?? null;
      setActiveMenuIdState(chosenMenu);
    } else {
      setMenus([]);
      setActiveMenuIdState(null);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const modeInfo = await apiFetch<AuthModeInfo>('/api/v1/auth/mode', { skipAuth: true });
        if (active) setAuthMode(modeInfo);
      } catch {
        if (active) setAuthMode({ mode: 'live', dev_auth_enabled: false, google_oauth_ready: false });
      }

      // OAuth return (e.g. Google via Supabase): tokens or an error arrive in
      // the URL hash. Consume them here so both /login and legacy /dashboard
      // returns complete sign-in, then clean the hash from the URL.
      let oauthToken: string | null = null;
      if (
        typeof window !== 'undefined' &&
        window.location.pathname !== '/reset-password' &&
        window.location.hash.length > 1
      ) {
        const hash = new URLSearchParams(window.location.hash.slice(1));
        const hashError = hash.get('error_description') || hash.get('error');
        const hashAccess = hash.get('access_token');
        const hashRefresh = hash.get('refresh_token');
        if (hashError || hashAccess) {
          window.history.replaceState(
            null,
            '',
            `${window.location.pathname}${window.location.search}`
          );
        }
        if (hashError && active) {
          setAuthError(
            'Google sign-in did not complete. Please try again, or sign in with your email and password.'
          );
        } else if (hashAccess) {
          sessionStorage.setItem(TOKEN_STORAGE_KEY, hashAccess);
          if (hashRefresh) sessionStorage.setItem(REFRESH_STORAGE_KEY, hashRefresh);
          oauthToken = hashAccess;
        }
      }

      const stored =
        oauthToken ??
        (typeof window !== 'undefined' ? sessionStorage.getItem(TOKEN_STORAGE_KEY) : null);
      if (stored && active) {
        setAccessToken(stored);
        try {
          await loadWorkspaces(stored);
        } catch {
          logout();
          if (oauthToken && active) {
            setAuthError(
              'That sign-in link had expired or was invalid. Please sign in again.'
            );
          }
        }
      }
      if (active) setReady(true);
    })();
    return () => {
      active = false;
    };
  }, [loadWorkspaces, logout]);

  const setActiveRestaurantId = (id: string) => {
    const seq = ++switchSeqRef.current;
    setActiveRestaurantIdState(id);
    setMenus([]);
    setActiveMenuIdState(null);
    if (typeof window !== 'undefined') {
      localStorage.setItem(ACTIVE_REST_KEY, id);
      localStorage.removeItem(ACTIVE_MENU_KEY);
    }
    queryClient.removeQueries();
    apiFetch<MenuResponse[]>(`/api/v1/restaurants/${id}/menus`)
      .then((menuList) => {
        if (switchSeqRef.current !== seq) return;
        setMenus(menuList);
        const nextMenu = menuList[0]?.id ?? null;
        setActiveMenuIdState(nextMenu);
        if (typeof window !== 'undefined' && nextMenu) {
          localStorage.setItem(ACTIVE_MENU_KEY, nextMenu);
        }
      })
      .catch(() => {
        if (switchSeqRef.current !== seq) return;
        setMenus([]);
        setActiveMenuIdState(null);
      });
  };

  const setActiveMenuId = (id: string) => {
    setActiveMenuIdState(id);
    if (typeof window !== 'undefined') localStorage.setItem(ACTIVE_MENU_KEY, id);
    queryClient.invalidateQueries();
  };

  const devLogin = async (email: string, fullName?: string) => {
    const res = await apiFetch<{ access_token: string; refresh_token: string }>(
      '/api/v1/auth/dev-login',
      {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify({ email, full_name: fullName }),
      }
    );
    sessionStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
    sessionStorage.setItem(REFRESH_STORAGE_KEY, res.refresh_token);
    setAccessToken(res.access_token);
    await loadWorkspaces(res.access_token);
  };

  const chefLogin = async (email: string, password: string) => {
    const res = await apiFetch<{
      access_token: string;
      refresh_token?: string;
      restaurants?: ChefRestaurantSummary[];
    }>('/api/v1/auth/chef-login', {
      method: 'POST',
      skipAuth: true,
      body: JSON.stringify({ email, password }),
    });
    sessionStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
    if (res.refresh_token) sessionStorage.setItem(REFRESH_STORAGE_KEY, res.refresh_token);
    setAccessToken(res.access_token);
    await loadWorkspaces(res.access_token);
  };

  const liveLogin = async (email: string, password: string) => {
    const res = await apiFetch<{ access_token: string; refresh_token?: string }>(
      '/api/v1/auth/login',
      {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify({ email, password }),
      }
    );
    sessionStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
    if (res.refresh_token) sessionStorage.setItem(REFRESH_STORAGE_KEY, res.refresh_token);
    setAccessToken(res.access_token);
    await loadWorkspaces(res.access_token);
  };

  const liveSignUp = async (
    email: string,
    password: string,
    fullName?: string
  ): Promise<SignUpResult> => {
    const res = await apiFetch<{ access_token?: string; refresh_token?: string }>(
      '/api/v1/auth/signup',
      {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify({
          email,
          password,
          full_name: fullName,
          redirect_to: `${window.location.origin}/login`,
        }),
      }
    );
    // When email confirmation is disabled Supabase returns a session right
    // away; store it so the new owner lands signed-in. Otherwise the caller
    // routes them to Sign in to verify first.
    if (res?.access_token) {
      sessionStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
      if (res.refresh_token) sessionStorage.setItem(REFRESH_STORAGE_KEY, res.refresh_token);
      setAccessToken(res.access_token);
      await loadWorkspaces(res.access_token);
      return { hasSession: true };
    }
    return { hasSession: false };
  };

  const recoverPassword = async (email: string) => {
    await apiFetch('/api/v1/auth/recover', {
      method: 'POST',
      skipAuth: true,
      body: JSON.stringify({
        email,
        redirect_to: `${window.location.origin}/reset-password`,
      }),
    });
  };

  const activeRestaurant = restaurants.find((r) => r.id === activeRestaurantId) ?? null;
  const activeMenu = menus.find((m) => m.id === activeMenuId) ?? null;
  const role = activeRestaurant?.role ?? null;

  return (
    <AuthContext.Provider
      value={{
        ready,
        authMode,
        accessToken,
        user,
        isChef: user?.account_role === 'chef',
        chefRestaurants,
        restaurants,
        activeRestaurant,
        menus,
        activeMenu,
        setActiveRestaurantId,
        setActiveMenuId,
        refreshWorkspaces: () => loadWorkspaces(),
        devLogin,
        chefLogin,
        liveLogin,
        liveSignUp,
        authError,
        clearAuthError: () => setAuthError(null),
        recoverPassword,
        logout,
        canManageMenus: role === 'owner' || role === 'manager',
        canManageSettings: role === 'owner',
        canUpdateAvailability: role === 'owner' || role === 'manager' || role === 'staff',
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
