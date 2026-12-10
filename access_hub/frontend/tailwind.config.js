/** @type {import('tailwindcss').Config} */

// AccessHub design tokens — Sparquer-inspired lavender / navy / pink.
// Raw scales (brand / iris / ink) are static so existing
// `isDarkMode ? 'bg-ink-800' : 'bg-white'` ternaries keep working.
// Semantic tokens (canvas / surface / line / fg) read CSS variables from
// index.css and flip automatically under `.dark` — prefer them in new code.
const rgbVar = (name) => `rgb(var(${name}) / <alpha-value>)`;

export default {
  content: [
    "./index.html",
    "./src/**/*.{js,jsx,ts,tsx}",
  ],
  darkMode: 'class',
  theme: {
    // Breakpoints at 0.75x the Tailwind defaults (640/768/1024/1280/1536), to go
    // with the 10.5px root in index.css: pages switch layout at the same screen
    // widths the old design did at 75% browser zoom.
    screens: {
      sm: '480px',
      md: '576px',
      lg: '768px',
      xl: '960px',
      '2xl': '1152px',
    },
    extend: {
      colors: {
        // Brand — Sparquer pink. Primary actions, focus, active states.
        // Use as an accent; never as a large background fill.
        brand: {
          50: '#FDF2F8',
          100: '#FCE7F3',
          200: '#FBCFE8',
          300: '#F9A8D4',
          400: '#F472B6',
          500: '#EC4899',
          600: '#DB2777',
          700: '#BE185D',
          800: '#9D174D',
          900: '#831843',
          950: '#500724',
        },
        // Purple — the far end of the brand gradient (#DB2777 → #9333EA).
        iris: {
          50: '#FAF5FF',
          100: '#F3E8FF',
          200: '#E9D5FF',
          300: '#D8B4FE',
          400: '#C084FC',
          500: '#A855F7',
          600: '#9333EA',
          700: '#7E22CE',
          800: '#6B21A8',
          900: '#581C87',
          950: '#3B0764',
        },
        // Navy-tinted neutrals: lavender surfaces → deep navy headings.
        ink: {
          50: '#F4F4FF',   // app background
          100: '#EEF0FF',  // secondary surface
          200: '#DDE3FF',  // borders
          300: '#C3C8F0',
          400: '#9C9FD6',
          500: '#62669F',  // muted text (4.9:1 on canvas, WCAG AA)
          600: '#5B5BA0',
          700: '#45458D',  // body text
          800: '#2D2D7E',
          900: '#191970',  // headings / primary text (navy)
          950: '#10104A',
        },

        // Semantic, theme-aware tokens
        canvas: rgbVar('--ah-canvas'),
        surface: {
          DEFAULT: rgbVar('--ah-surface'),
          muted: rgbVar('--ah-surface-muted'),
        },
        line: {
          DEFAULT: rgbVar('--ah-line'),
          strong: rgbVar('--ah-line-strong'),
        },
        fg: {
          DEFAULT: rgbVar('--ah-fg'),
          muted: rgbVar('--ah-fg-muted'),
          subtle: rgbVar('--ah-fg-subtle'),
        },

        // Status
        success: '#16A34A',
        warning: '#D97706',
        error: '#DC2626',
        info: '#45458D',
      },
      // text-xs is held at 0.857rem / 1.143rem (12px / 16px on the old 14px
      // root; 9px / 12px on today's 10.5px root) instead of the default 0.75rem.
      fontSize: {
        xs: ['0.857143rem', { lineHeight: '1.142857rem' }],
      },
      spacing: {
        '128': '32rem',
        '144': '36rem',
      },
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'Helvetica Neue', 'sans-serif'],
        display: ['"Plus Jakarta Sans"', 'Inter', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
      },
      backgroundImage: {
                // Brand gradient — use selectively (hero highlight, key CTA, logo)
        'aurora': 'linear-gradient(120deg, #DB2777 0%, #9333EA 100%)',
        'aurora-soft': 'linear-gradient(120deg, #FDF2F8 0%, #FAF5FF 100%)',
        'dot-grid': 'radial-gradient(circle, rgba(25,25,112,0.10) 1px, transparent 1px)',
      },
      backgroundSize: {
        'dot': '22px 22px',
      },
      animation: {
        'fadeIn': 'fadeIn 0.3s ease-out both',
        'fadeInUp': 'fadeInUp 0.6s cubic-bezier(0.2, 0.8, 0.2, 1) both',
        'slideIn': 'slideIn 0.3s ease-out both',
        'pulse-slow': 'pulse 3s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'float': 'float 6s ease-in-out infinite',
        'scan': 'scan 2.5s ease-in-out infinite',
        'scanline': 'scanline 3.2s ease-in-out infinite',
        'marquee': 'marquee 40s linear infinite',
        'feed-in': 'feedIn 0.45s cubic-bezier(0.2, 0.8, 0.2, 1) both',
        'aurora-shift': 'auroraShift 12s ease-in-out infinite',
        'shimmer': 'shimmer 1.6s ease-in-out infinite',
        'scale-in': 'scaleIn 0.2s cubic-bezier(0.2, 0.8, 0.2, 1) both',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0', transform: 'translateY(6px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        fadeInUp: {
          '0%': { opacity: '0', transform: 'translateY(20px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        slideIn: {
          '0%': { opacity: '0', transform: 'translateX(-10px)' },
          '100%': { opacity: '1', transform: 'translateX(0)' },
        },
        float: {
          '0%, 100%': { transform: 'translateY(0px)' },
          '50%': { transform: 'translateY(-8px)' },
        },
        scan: {
          '0%, 100%': { transform: 'translateY(-45%)', opacity: '0.2' },
          '50%': { transform: 'translateY(45%)', opacity: '0.9' },
        },
        scanline: {
          '0%': { top: '8%', opacity: '0' },
          '15%': { opacity: '1' },
          '85%': { opacity: '1' },
          '100%': { top: '88%', opacity: '0' },
        },
        marquee: {
          '0%': { transform: 'translateX(0)' },
          '100%': { transform: 'translateX(-50%)' },
        },
        feedIn: {
          '0%': { opacity: '0', transform: 'translateY(-8px) scale(0.98)' },
          '100%': { opacity: '1', transform: 'translateY(0) scale(1)' },
        },
        auroraShift: {
          '0%, 100%': { transform: 'translate3d(0, 0, 0) scale(1)' },
          '50%': { transform: 'translate3d(2%, -3%, 0) scale(1.06)' },
        },
        shimmer: {
          '0%': { backgroundPosition: '-200% 0' },
          '100%': { backgroundPosition: '200% 0' },
        },
        scaleIn: {
          '0%': { opacity: '0', transform: 'scale(0.96)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
      },
      boxShadow: {
        // Navy-tinted, soft elevation (cards stay calm; 2xl reserved for modals)
        'xs': '0 1px 2px 0 rgba(25, 25, 112, 0.04)',
        'sm': '0 1px 3px 0 rgba(25, 25, 112, 0.05)',
        'DEFAULT': '0 2px 8px -2px rgba(25, 25, 112, 0.06)',
        'md': '0 2px 12px -2px rgba(25, 25, 112, 0.07)',
        'lg': '0 8px 24px -10px rgba(25, 25, 112, 0.12), 0 2px 6px -2px rgba(25, 25, 112, 0.04)',
        'xl': '0 14px 32px -14px rgba(25, 25, 112, 0.16), 0 4px 10px -4px rgba(25, 25, 112, 0.05)',
        '2xl': '0 28px 60px -20px rgba(25, 25, 112, 0.28)',
        'brand': '0 4px 14px -4px rgba(219, 39, 119, 0.40)',
        'brand-lg': '0 10px 28px -8px rgba(219, 39, 119, 0.45)',
        'aurora': '0 8px 24px -8px rgba(219, 39, 119, 0.40), 0 6px 18px -8px rgba(147, 51, 234, 0.30)',
        'ring': '0 0 0 4px rgba(219, 39, 119, 0.14)',
      },
    },
  },
  plugins: [],
}
