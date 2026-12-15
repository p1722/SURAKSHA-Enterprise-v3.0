/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        suraksha: {
          bg: '#070e1a',
          panel: '#0f1b2e',
          border: '#20324c',
          accent: '#3b82f6',
          mint: '#10b981',
        },
      },
    },
  },
  plugins: [],
}
