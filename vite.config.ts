import { defineConfig } from 'vite';
import { sveltekit } from '@sveltejs/kit/vite';
import adapter from '@sveltejs/adapter-node';

export default defineConfig({
  plugins: [sveltekit({ adapter: adapter() })],
  // iPhone 7 runs iOS 15; Vite's default browser target starts at Safari 16.4.
  build: { target: ['es2020', 'safari15'], cssTarget: 'safari15' },
  // Keep the journal at its documented address; a second preview must use an explicit port.
  server: { strictPort: true }
});
