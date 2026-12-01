/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        background: 'var(--bg-base)',
        surface: {
          raised: 'var(--surface-raised)',
          'raised-2': 'var(--surface-raised-2)',
          inset: 'var(--surface-inset)',
        },
        border: {
          subtle: 'var(--border-subtle)',
          strong: 'var(--border-strong)',
        },
        text: {
          primary: 'var(--text-primary)',
          secondary: 'var(--text-secondary)',
          tertiary: 'var(--text-tertiary)',
        },
        accent: {
          DEFAULT: 'var(--accent)',
          line: 'var(--accent-line)',
          soft: 'var(--accent-soft)',
          ink: 'var(--accent-ink)',
        },
        warning: {
          DEFAULT: 'var(--warning)',
          soft: 'var(--warning-soft)',
        },
        risk: {
          critical: 'var(--risk-critical)',
          line: 'var(--risk-critical-line)',
          soft: 'var(--risk-critical-soft)',
        },
        value: {
          negative: 'var(--value-negative)',
          positive: 'var(--value-positive)',
        },
        state: {
          stale: 'var(--state-stale)',
          'stale-soft': 'var(--state-stale-soft)',
          offline: 'var(--state-offline)',
        },
        candle: {
          up: 'var(--candle-up)',
          down: 'var(--candle-down)',
        }
      },
      fontFamily: {
        sans: ['var(--font-ui)'],
        mono: ['var(--font-numeric)'],
      },
      spacing: {
        1: '4px',
        2: '8px',
        3: '12px',
        4: '16px',
        5: '24px',
        6: '32px',
      },
      borderRadius: {
        sm: '4px',
        md: '6px',
        lg: '10px',
      }
    },
  },
  plugins: [],
}