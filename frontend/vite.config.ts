import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: "127.0.0.1",  // "localhost" binds IPv6 only on Windows (Node 17+), so http://127.0.0.1:5173 would not answer
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        // backend not running: a clear message instead of a bare 500 "Internal Server Error"
        configure: (proxy: { on: (e: string, f: (err: Error, req: unknown, res: { headersSent?: boolean; writeHead: (s: number, h: object) => void; end: (b: string) => void }) => void) => void }) => {
          proxy.on("error", (_err, _req, res) => {
            if (res.headersSent) return;
            res.writeHead(503, { "Content-Type": "application/json" });
            res.end(JSON.stringify({ detail: "The PlanCo backend is not running on port 8000. Start it (start.bat, or uvicorn in the backend folder), then try again." }));
          });
        },
      },
    },
  },
  // the 3D view's chunk (three.js, about 720 kB) loads only when a plan is opened; the first page load is the small main chunk
  build: { chunkSizeWarningLimit: 800 },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
} as never);
