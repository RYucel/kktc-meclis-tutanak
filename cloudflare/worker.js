const UPSTREAM = "https://stevevaius-kktc-meclis-tutanak-arama.static.hf.space";
const ALLOWED_EVENTS = new Set(["search", "compare", "wing", "term", "topic", "speech_read", "export", "webmcp"]);

function cleanStr(val, maxLen = 64) {
  if (typeof val !== "string") return "";
  return val.replace(/[\r\n\t]+/g, " ").trim().slice(0, maxLen);
}

function classifyDevice(ua) {
  const s = (ua || "").toLowerCase();
  if (/ipad|tablet|playbook|silk/.test(s)) return "tablet";
  if (/mobile|android|iphone|ipod|blackberry|opera mini/.test(s)) return "mobile";
  return "desktop";
}

function isAllowedOrigin(request) {
  const origin = request.headers.get("Origin") || "";
  const referer = request.headers.get("Referer") || "";
  const check = origin || referer;
  if (!check) return false;
  try {
    const h = new URL(check).hostname;
    return h === "kktcmeclisarsivi.org" || h === "www.kktcmeclisarsivi.org";
  } catch {
    return false;
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.hostname === "www.kktcmeclisarsivi.org") {
      url.hostname = "kktcmeclisarsivi.org";
      return Response.redirect(url.toString(), 301);
    }

    // Cookie-less, anonymous Workers Analytics Engine event ingestion
    if (url.pathname === "/api/event") {
      if (request.method === "OPTIONS") {
        return new Response(null, { status: 204 });
      }
      if (request.method !== "POST") {
        return new Response("Method Not Allowed", { status: 405 });
      }
      if (!isAllowedOrigin(request)) {
        return new Response(null, { status: 204 });
      }
      try {
        const raw = await request.text();
        if (raw.length > 0 && raw.length <= 1024) {
          const body = JSON.parse(raw);
          const evType = cleanStr(body?.type, 24);
          if (ALLOWED_EVENTS.has(evType) && env.ANALYTICS) {
            const wing = cleanStr(body?.wing, 16);
            const target = cleanStr(body?.target, 48);
            const speaker = cleanStr(body?.speaker, 64);
            const query = cleanStr(body?.query, 64).toLowerCase();
            const country = cleanStr(request.cf?.country || "", 8);
            const device = classifyDevice(request.headers.get("User-Agent"));
            const count = Number.isFinite(Number(body?.count)) ? Math.max(0, Number(body.count)) : 0;
            const ms = Number.isFinite(Number(body?.ms)) ? Math.max(0, Math.min(300000, Number(body.ms))) : 0;
            env.ANALYTICS.writeDataPoint({
              indexes: [evType],
              blobs: [evType, wing, target, speaker, query, country, device],
              doubles: [1, count, ms],
            });
          }
        }
      } catch {
        // Never fail client beacons
      }
      return new Response(null, {
        status: 204,
        headers: { "Cache-Control": "no-store" },
      });
    }

    const path = url.pathname === "/" ? "/index.html" : url.pathname;
    const upstreamUrl = UPSTREAM + path + url.search;
    const isImage = /\.(png|jpg|jpeg|webp|ico|svg)$/i.test(path);
    const resp = await fetch(upstreamUrl, {
      method: request.method,
      headers: { "User-Agent": request.headers.get("User-Agent") || "Mozilla/5.0" },
      cf: { cacheTtl: isImage ? 86400 : 300, cacheEverything: true },
    });
    const headers = new Headers(resp.headers);
    headers.delete("x-frame-options");
    headers.delete("link");
    headers.set("X-Content-Type-Options", "nosniff");
    headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
    return new Response(resp.body, { status: resp.status, headers });
  },
};
