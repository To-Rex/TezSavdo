import { defineConfig, loadEnv } from "vite";
import { type PluginOption } from "vite";
import http from "node:http";
import https from "node:https";
import tailwindcss from "@tailwindcss/vite";
import tsConfigPaths from "vite-tsconfig-paths";
import { tanstackStart } from "@tanstack/react-start/plugin/vite";
import viteReact from "@vitejs/plugin-react";

function dynamicProxy(): PluginOption {
  return {
    name: "dynamic-proxy",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        if (!req.url?.startsWith("/proxy-1c")) return next();

        const urlObj = new URL(req.url, "http://localhost");
        const encoded = urlObj.searchParams.get("target");
        if (!encoded) {
          res.statusCode = 400;
          res.end("Missing target");
          return;
        }

        let targetBase: string;
        try {
          targetBase = decodeURIComponent(encoded);
        } catch {
          res.statusCode = 400;
          res.end("Invalid target encoding");
          return;
        }

        const targetPath = urlObj.searchParams.get("path") ?? "/";
        const fullTarget = targetBase.replace(/\/$/, "") + targetPath;

        const headers: Record<string, string> = { ...(req.headers as Record<string, string>) };
        delete headers.host;
        delete headers.connection;

        const requestModule = fullTarget.startsWith("https") ? https : http;
        const proxyReq = requestModule.request(
          fullTarget,
          { method: req.method, headers },
          (proxyRes) => {
            res.writeHead(proxyRes.statusCode!, proxyRes.headers as Record<string, string | string[]>);
            proxyRes.pipe(res);
          },
        );
        proxyReq.on("error", () => {
          res.statusCode = 502;
          res.end("Proxy error");
        });
        req.pipe(proxyReq);
      });
    },
  };
}

export default defineConfig(async ({ mode }) => {
  const internalPlugins: PluginOption[] = [];

  internalPlugins.push(tailwindcss());
  internalPlugins.push(tsConfigPaths({ projects: ["./tsconfig.json"] }));

  internalPlugins.push(
    tanstackStart({
      // SPA rejimi: build statik dist/client/_shell.html chiqaradi,
      // uni FastAPI backend (app.py) bitta domenda beradi.
      spa: { enabled: true },
      importProtection: {
        behavior: "error",
        client: {
          files: ["/server/"],
          specifiers: ["server-only"],
        },
      },
    }),
  );

  internalPlugins.push(viteReact());
  internalPlugins.push(dynamicProxy());

  const loadedEnv = loadEnv(mode, process.cwd(), "VITE_");
  const envDefine: Record<string, string> = {};
  for (const [key, value] of Object.entries(loadedEnv)) {
    envDefine[`import.meta.env.${key}`] = JSON.stringify(value);
  }

  const port = parseInt(process.env.PORT || loadedEnv.VITE_PORT || "8086", 10);

  return {
    base: "/",
    define: envDefine,
    environments: {
      client: {
        build: {
          rollupOptions: {
            output: {
              // Kutubxonalar ilova kodidan alohida fayllarda: ilova har deployda
              // o'zgaradi, kutubxonalar esa yo'q — brauzer ularni keshdan oladi
              // va deploydan keyin faqat o'zgargan kichik qismni yuklaydi.
              manualChunks(id: string) {
                if (!id.includes("/node_modules/")) return undefined;
                if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) return "react";
                // @tanstack/react-start kirmaydi: u kirish nuqtasi (entry) — ilova bilan qoladi.
                if (
                  /\/node_modules\/(@tanstack\/(router-core|react-router|history|store|react-store|query-core|react-query)|seroval|seroval-plugins)\//.test(
                    id,
                  )
                ) {
                  return "tanstack";
                }
                return undefined;
              },
            },
          },
        },
      },
    },
    resolve: {
      alias: {
        "@": `${process.cwd()}/src`,
      },
      dedupe: [
        "react",
        "react-dom",
        "react/jsx-runtime",
        "react/jsx-dev-runtime",
        "@tanstack/react-query",
        "@tanstack/query-core",
      ],
    },
    plugins: internalPlugins,
    server: {
      host: "::",
      port,
      // Fix for development mode
      allowedHosts: ["savdo.mxsoft.uz", "distr.mxsoft.uz"],
      watch: {
        awaitWriteFinish: {
          stabilityThreshold: 1000,
          pollInterval: 100,
        },
      },
    },
    preview: {
      host: "::",
      port,
      // Fix for production (npm run preview) mode
      allowedHosts: ["savdo.mxsoft.uz", "distr.mxsoft.uz"],
    },
  };
});