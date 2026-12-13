import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
import {viteSingleFile} from 'vite-plugin-singlefile';

// The app builds to one HTML file inside the Python package, so `pip install`
// ships it and the server needs no Node at run time.
export default defineConfig({
  plugins: [react(), viteSingleFile()],
  build: {
    outDir: '../harbor/site/app',
    emptyOutDir: true,
  },
  server: {
    // `npm run dev` talks to a Harbor server on port 8000.
    proxy: {
      '/v1': 'http://127.0.0.1:8000',
      '/health': 'http://127.0.0.1:8000',
      '/demo': 'http://127.0.0.1:8000',
    },
  },
});
