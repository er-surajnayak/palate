'use client';

import React, { createContext, useContext, useState } from 'react';
import { GlobalTheme } from '@carbon/react';

type CarbonTheme = 'g10' | 'g90';

interface ThemeContextValue {
  theme: CarbonTheme;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: 'g10',
  toggleTheme: () => {},
});

export function PalateThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = useState<CarbonTheme>(() => {
    if (typeof window !== 'undefined') {
      const saved = localStorage.getItem('palate_theme');
      if (saved === 'g10' || saved === 'g90') return saved;
    }
    return 'g10';
  });

  const toggleTheme = () => {
    setTheme((prev) => {
      const next = prev === 'g10' ? 'g90' : 'g10';
      if (typeof window !== 'undefined') {
        localStorage.setItem('palate_theme', next);
      }
      return next;
    });
  };

  return (
    <ThemeContext.Provider value={{ theme, toggleTheme }}>
      <GlobalTheme theme={theme}>{children}</GlobalTheme>
    </ThemeContext.Provider>
  );
}

export function usePalateTheme() {
  return useContext(ThemeContext);
}
