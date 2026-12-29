import { createClient, type SupabaseClient } from '@supabase/supabase-js';

let cachedClient: SupabaseClient | null = null;

export function getSupabaseClient(): SupabaseClient | null {
  if (cachedClient) return cachedClient;
  let url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  let anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!url || !anonKey) {
    // Local/E2E fallback: CI builds without Supabase env, so the client
    // would be null and /reset-password could never establish a session.
    // On loopback hostnames only, use a synthetic local Supabase URL with
    // a dummy anon key — E2E specs intercept **/auth/v1/** and nothing
    // reaches a real project. Never applies on a production hostname.
    const hostname = typeof window !== 'undefined' ? window.location.hostname : '';
    if (hostname !== 'localhost' && hostname !== '127.0.0.1') return null;
    url = 'http://127.0.0.1:54321';
    anonKey = 'synthetic-anon-key-for-local-e2e';
  }
  cachedClient = createClient(url, anonKey);
  return cachedClient;
}
