/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        wechat: {
          bg: '#ededed',
          bubble: '#95ec69',
          bubbleHover: '#89df5e',
          header: '#f5f5f5',
        },
      },
    },
  },
  plugins: [],
}
