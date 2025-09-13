// svelte.config.js
import adapter from '@sveltejs/adapter-static';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';

/** @type {import('@sveltejs/kit').Config} */
const config = {
  preprocess: vitePreprocess(),

  kit: {
    // Fully static build for embedded devices
    adapter: adapter({
      precompress: true,  // generates .gz files automatically
      pages: 'build',
      assets: 'build',
      fallback: null
    })
  }
};

export default config;
