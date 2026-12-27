import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

const envDir = fileURLToPath(new URL("../", import.meta.url));

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, envDir, ["DEV_API_TARGET", "VITE_API_BASE_URL"]);
  const configuredApi = env.VITE_API_BASE_URL?.trim();
  if (process.env.VERCEL === "1" && !configuredApi) {
    throw new Error("Set VITE_API_BASE_URL to the Render HTTPS origin before deploying.");
  }
  let api: URL | undefined;
  try {
    api = configuredApi ? new URL(configuredApi) : undefined;
  } catch {
    throw new Error("VITE_API_BASE_URL must be a valid origin.");
  }
  if (api && (
    api.username || api.password || api.pathname !== "/" || api.search || api.hash
    || (api.protocol !== "https:" && !(
      process.env.VERCEL !== "1" && api.protocol === "http:" && ["localhost", "127.0.0.1"].includes(api.hostname)
    ))
  )) {
    throw new Error("VITE_API_BASE_URL must be a bare HTTPS origin, or a loopback HTTP origin for local tests.");
  }
  const proxy = {
    "/api": env.DEV_API_TARGET || "http://127.0.0.1:8000",
  };

  return {
    envDir,
    envPrefix: [],
    define: { "import.meta.env.VITE_API_BASE_URL": JSON.stringify(api?.origin ?? "") },
    plugins: [react(), tailwindcss()],
    server: { port: 5173, strictPort: true, proxy },
    preview: { proxy },
  };
});
