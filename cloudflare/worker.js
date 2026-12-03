const UPSTREAM = "https://stevevaius-kktc-meclis-tutanak-arama.static.hf.space";
const SITE_ORIGIN = "https://kktcmeclisarsivi.org";
const ALLOWED_EVENTS = new Set(["search", "compare", "wing", "term", "topic", "speech_read", "export", "webmcp"]);

const MILESTONES = [
  { id: "kurulus_1960", label: "1960–62 Kuruluş & Belediyeler", q: "belediye", from: "1960", to: "1962",
    note: "Kıbrıs Cumhuriyeti kuruluş dönemi: belediyeler, bütçe ve anayasal yetki paylaşımı (Temsilciler Meclisi 1960–62 tutanakları)." },
  { id: "kriz_1963", label: "1963–64 Anayasa Krizi", q: "anayasa", from: "1963", to: "1964",
    note: "1963–1964 Anayasa Krizi: Türk Cemaat Meclisi ile Temsilciler Meclisi eşzamanlı tutanakları." },
  { id: "toplumlararasi_1968", label: "1968–70 Toplumlararası Görüşmeler", q: "görüşme", from: "1968", to: "1970",
    note: "1968–1970 Denktaş–Klerides Toplumlararası Görüşmeleri döneminde Kıbrıs Türk Yönetimi (KTY) ve Temsilciler Meclisi (Α΄ Dönem) tartışmaları." },
  { id: "darbe_1974", label: "1974–75 Kıbrıs Krizi & Yeni Düzen", q: "barış", from: "1974", to: "1975",
    note: "1974 darbesi, Barış Harekâtı ve 1975 KTFD Kurucu Meclisi sürecinde Kuzey ve Güney meclisleri (KTY/KTFD & Β΄ Dönem Temsilciler Meclisi)." },
  { id: "doruk_1977", label: "1977–79 Denktaş–Makarios", q: "federasyon", from: "1977", to: "1979",
    note: "1977–1979 Denktaş–Makarios ve Denktaş–Kiprianu Doruk Anlaşmaları döneminde KTFD Meclisi ve Temsilciler Meclisi (Γ΄ Dönem) tartışmaları." },
  { id: "kktc_1983", label: "1983–84 KKTC’nin İlanı", q: "bağımsızlık", from: "1983", to: "1984",
    note: "15 Kasım 1983 KKTC’nin ilanı ve BM Güvenlik Konseyi kararları her iki mecliste (KKTC Kurucu Meclisi & Δ΄ Dönem Temsilciler Meclisi) yan yana." },
  { id: "vasiliu_1988", label: "1988–90 Denktaş–Vasiliu", q: "federasyon", from: "1988", to: "1990",
    note: "1988–1990 Denktaş–Vasiliu doğrudan görüşmeleri ve New York zirvesi her iki mecliste (KKTC & Ε΄ Dönem Temsilciler Meclisi) yan yana." },
  { id: "gali_1992", label: "1992–93 Gali Fikirler Dizisi", q: "Gali", from: "1992", to: "1993",
    note: "1992–1993 BM Genel Sekreteri Butros Gali’nin Fikirler Dizisi ve güven artırıcı önlemler her iki mecliste (KKTC & ΣΤ΄ Dönem Temsilciler Meclisi) yan yana." },
  { id: "ab_1997", label: "1997–99 AB Katılım & S-300", q: "Avrupa", from: "1997", to: "1999",
    note: "1997–1999 Lüksemburg Zirvesi, AB katılım müzakereleri ve S-300 krizi her iki mecliste (KKTC & Ζ΄ Dönem Temsilciler Meclisi) yan yana." },
  { id: "annan_2002", label: "2002–04 Annan Planı", q: "Annan", from: "2002", to: "2004",
    note: "2002–2004 Annan Planı, referandum ve AB üyeliği görüşmeleri her iki mecliste (KKTC & Η΄ Dönem Temsilciler Meclisi) yan yana." },
  { id: "hristofyas_2008", label: "2008–10 Hristofyas–Talat", q: "federasyon", from: "2008", to: "2010",
    note: "2008–2010 Hristofyas–Talat doğrudan müzakereleri ve yakınlaşma belgeleri her iki mecliste (KKTC & Θ΄ Dönem Temsilciler Meclisi) yan yana." },
  { id: "kriz_2013", label: "2013–14 Bankacılık Krizi", q: "banka", from: "2013", to: "2014",
    note: "2013 Eurogroup/Troyka mevduat kesintisi ve bankacılık krizi tartışmaları her iki mecliste (KKTC & Ι΄ Dönem Temsilciler Meclisi) yan yana." },
  { id: "crans_2015", label: "2015–17 Crans-Montana", q: "müzakere", from: "2015", to: "2017",
    note: "2015–2017 Crans-Montana Kıbrıs Konferansı ve federasyon müzakereleri her iki mecliste (KKTC & Ι΄–ΙΑ΄ Dönem Temsilciler Meclisi) yan yana." },
  { id: "mulkiyet_su", label: "Mülkiyet & Su Politikaları", q: "mülkiyet", from: "1960", to: "2026",
    note: "1960’tan günümüze taşınmaz mülkiyet, koçan, iskan ve su temini tartışmaları." },
];

function slugifyTr(s) {
  const map = {
    "Ç": "c", "ç": "c", "Ğ": "g", "ğ": "g", "İ": "i", "I": "i", "ı": "i",
    "Ö": "o", "ö": "o", "Ş": "s", "ş": "s", "Ü": "u", "ü": "u",
    "Â": "a", "â": "a", "Î": "i", "î": "i", "Û": "u", "û": "u",
  };
  return String(s || "")
    .replace(/[ÇçĞğİIıÖöŞşÜüÂâÎîÛû]/g, (ch) => map[ch] || ch)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

function escHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function escXml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function fmtTr(n) {
  return Number(n || 0).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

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

async function fetchUpstreamJson(path, ttl = 3600) {
  const resp = await fetch(UPSTREAM + path, {
    headers: { "User-Agent": "kktcmeclisarsivi-worker/2.0" },
    cf: { cacheTtl: ttl, cacheEverything: true },
  });
  if (!resp.ok) throw new Error(`Upstream ${path} returned ${resp.status}`);
  return resp.json();
}

function buildNotFoundResponse(message, isHead = false) {
  const html = `<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sayfa Bulunamadı · Kıbrıs Meclis Tutanakları Arşivi</title><meta name="robots" content="noindex"></head><body style="font-family:system-ui,sans-serif;max-width:680px;margin:48px auto;padding:0 20px;line-height:1.6"><h1>Arşiv Sayfası Bulunamadı</h1><p>${escHtml(message)}</p><p><a href="/">Ana sayfaya ve tam metin aramaya dön →</a></p></body></html>`;
  return new Response(isHead ? null : html, {
    status: 404,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "public, max-age=300",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

function breadcrumbLd(items) {
  return {
    "@type": "BreadcrumbList",
    itemListElement: items.map((it, idx) => ({
      "@type": "ListItem",
      position: idx + 1,
      name: it.name,
      item: it.url,
    })),
  };
}

async function resolveSeoMeta(pathname) {
  const m = pathname.match(/^\/(konusmaci|donem|karsilastir|gundem)\/([^/]+)\/?$/);
  if (!m) return null;
  const kind = m[1];
  const rawSlug = decodeURIComponent(m[2]).toLowerCase();

  if (kind === "konusmaci") {
    const [spkData, biosData, termsData] = await Promise.all([
      fetchUpstreamJson("/speakers_index.json"),
      fetchUpstreamJson("/mp_bios.json").catch(() => ({})),
      fetchUpstreamJson("/terms_index.json").catch(() => ({ terms: [] })),
    ]);
    const list = spkData?.speakers || [];
    const sp = list.find((s) => s.v && !s.r && slugifyTr(s.n) === rawSlug)
      || list.find((s) => slugifyTr(s.n) === rawSlug);
    if (!sp) return { notFound: `“${rawSlug}” ile eşleşen meclis konuşmacısı bulunamadı.` };

    const canonicalSlug = slugifyTr(sp.n);
    const canonical = `${SITE_ORIGIN}/konusmaci/${canonicalSlug}`;
    const y0 = String(sp.a || "").slice(0, 4);
    const y1 = String(sp.b || "").slice(0, 4);
    const yrSpan = y0 && y1 ? (y0 === y1 ? y0 : `${y0}–${y1}`) : "1960–2026";
    const bioObj = (biosData?.bios || {})[sp.n] || null;
    const bioText = bioObj?.bio || "";
    const servedTerms = (termsData?.terms || [])
      .filter((t) => (t.members || []).some((mb) => mb.n === sp.n && mb.s > 0))
      .map((t) => {
        const mb = t.members.find((x) => x.n === sp.n);
        return {
          id: t.id,
          slug: t.id.replace(/:/g, "-"),
          label: t.label,
          years: t.years,
          party: mb?.p || "",
          speeches: mb?.s || 0,
        };
      });

    const title = `${sp.n} Meclis Konuşmaları (${yrSpan}) · Kıbrıs Meclis Arşivi`;
    const bioLead = bioText ? ` ${bioText.replace(/\s+/g, " ").slice(0, 140)}…` : "";
    const description = `${sp.n}: Kıbrıs meclis tutanaklarında ${fmtTr(sp.s)} konuşma, ${fmtTr(sp.w)} kelime, ${fmtTr(sp.d)} birleşim (${yrSpan}).${bioLead}`;
    const termPills = servedTerms.map((t) =>
      `<a href="/donem/${escHtml(t.slug)}">${escHtml(t.label)} (${escHtml(t.years)}) · ${fmtTr(t.speeches)}</a>`
    ).join("");
    const ssrHtml = `<section class="seo-ssr-card" aria-label="Konuşmacı Özeti">
      <h2>${escHtml(sp.n)} — Meclis Konuşma Profili</h2>
      <div class="seo-ssr-meta">${fmtTr(sp.s)} konuşma · ${fmtTr(sp.w)} kelime · ${fmtTr(sp.d)} birleşim · ${escHtml(yrSpan)}${(sp.c || []).length ? ` · Seçim bölgesi: ${escHtml(sp.c.join(", "))}` : ""}</div>
      ${bioText ? `<p class="seo-ssr-bio">${escHtml(bioText.slice(0, 520))}${bioText.length > 520 ? "…" : ""}</p>` : `<p class="seo-ssr-bio">${escHtml(sp.n)} hakkında ${escHtml(yrSpan)} dönemine ait tüm meclis konuşmaları ve birleşim bağlamı aşağıda tarayıcı içi DuckDB-WASM ile listelenmektedir.</p>`}
      ${termPills ? `<div class="seo-ssr-links">${termPills}</div>` : ""}
    </section>`;

    return {
      title,
      description,
      canonical,
      ssrHtml,
      jsonLd: {
        "@context": "https://schema.org",
        "@graph": [
          {
            "@type": "Person",
            "@id": `${canonical}#person`,
            name: sp.n,
            url: canonical,
            description,
            jobTitle: (sp.t || []).join(", ") || "Milletvekili / Meclis Konuşmacısı",
            memberOf: servedTerms.slice(0, 8).map((t) => ({ "@type": "Organization", name: `${t.label} (${t.years})` })),
          },
          breadcrumbLd([
            { name: "Ana Sayfa", url: `${SITE_ORIGIN}/` },
            { name: sp.n, url: canonical },
          ]),
        ],
      },
    };
  }

  if (kind === "donem") {
    const termsData = await fetchUpstreamJson("/terms_index.json");
    const terms = termsData?.terms || [];
    const tm = terms.find((t) => t.id.replace(/:/g, "-").toLowerCase() === rawSlug || slugifyTr(t.id) === rawSlug);
    if (!tm) return { notFound: `“${rawSlug}” kodlu yasama dönemi bulunamadı.` };

    const canonicalSlug = tm.id.replace(/:/g, "-");
    const canonical = `${SITE_ORIGIN}/donem/${canonicalSlug}`;
    const topMembers = (tm.members || []).filter((mb) => mb.s > 0).slice(0, 30);
    const isKc = tm.meclis === "KC";
    const title = `${tm.label} (${tm.years}) Vekilleri & Tutanakları · Kıbrıs Meclis Arşivi`;
    const description = `${tm.label} (${tm.years}): ${fmtTr(tm.docs)} birleşim, ${fmtTr(tm.speeches)} konuşma (${tm.min_date || tm.years} – ${tm.max_date || ""}). ${isKc ? "Türkçe çevirili ve Yunanca özgün metinle" : "Tam metin arama ile"} milletvekili listesi.`;
    const mpLinks = topMembers.map((mb) =>
      `<a href="/konusmaci/${escHtml(slugifyTr(mb.n))}">${escHtml(mb.n)}${mb.p ? ` (${escHtml(mb.p)})` : ""} · ${fmtTr(mb.s)}</a>`
    ).join("");
    const ssrHtml = `<section class="seo-ssr-card" aria-label="Dönem Özeti">
      <h2>${escHtml(tm.label)} (${escHtml(tm.years)})</h2>
      <div class="seo-ssr-meta">${fmtTr(tm.docs)} birleşim · ${fmtTr(tm.speeches)} konuşma · ${escHtml(tm.min_date || "")} – ${escHtml(tm.max_date || "")}${isKc ? " · Yunanca aslı + Türkçe çevirisi" : ""}</div>
      <p class="seo-ssr-bio">Bu yasama döneminde görev yapan milletvekilleri ve konuşma sayıları aşağıdadır.</p>
      ${mpLinks ? `<div class="seo-ssr-links">${mpLinks}</div>` : ""}
    </section>`;

    return {
      title,
      description,
      canonical,
      ssrHtml,
      jsonLd: {
        "@context": "https://schema.org",
        "@graph": [
          {
            "@type": "Dataset",
            "@id": `${canonical}#dataset`,
            name: `${tm.label} (${tm.years}) Meclis Tutanakları`,
            description,
            url: canonical,
            isPartOf: `${SITE_ORIGIN}/#dataset`,
            creator: {
              "@type": "Organization",
              name: "Kıbrıs Meclis Tutanakları Açık Veri Arşivi",
              url: `${SITE_ORIGIN}/`,
            },
            publisher: {
              "@type": "Organization",
              name: isKc ? "Kıbrıs Cumhuriyeti Temsilciler Meclisi" : "KKTC Cumhuriyet Meclisi",
              url: isKc ? "https://www.parliament.cy/" : "https://cm.gov.ct.tr/",
            },
            license: "https://creativecommons.org/licenses/by/4.0/",
            isAccessibleForFree: true,
            spatialCoverage: { "@type": "Place", name: "Cyprus" },
            temporalCoverage: tm.min_date && tm.max_date ? `${tm.min_date}/${tm.max_date}` : tm.years,
            inLanguage: isKc ? ["tr", "el"] : ["tr"],
            distribution: [
              {
                "@type": "DataDownload",
                encodingFormat: "application/vnd.apache.parquet",
                contentUrl: `https://huggingface.co/datasets/stevevaius/KKTC_Meclis_Tutanak/resolve/main/terms_cache/${tm.id.replace(/:/g, "_")}.parquet`,
              },
            ],
          },
          breadcrumbLd([
            { name: "Ana Sayfa", url: `${SITE_ORIGIN}/` },
            { name: `${tm.label} (${tm.years})`, url: canonical },
          ]),
        ],
      },
    };
  }

  if (kind === "karsilastir") {
    const ms = MILESTONES.find((x) => x.id.replace(/_/g, "-").toLowerCase() === rawSlug || slugifyTr(x.id) === rawSlug);
    if (!ms) return { notFound: `“${rawSlug}” başlıklı tarihsel karşılaştırma bulunamadı.` };

    const canonicalSlug = ms.id.replace(/_/g, "-");
    const canonical = `${SITE_ORIGIN}/karsilastir/${canonicalSlug}`;
    const title = `${ms.label} İki Meclis Karşılaştırması · Kıbrıs Meclis Arşivi`;
    const description = `${ms.label} (${ms.from}–${ms.to}): ${ms.note} Kıbrıs Türk Meclisleri ile Kıbrıs Cumhuriyeti Temsilciler Meclisi tutanaklarını yan yana okuyun.`;
    const siblingLinks = MILESTONES.filter((x) => x.id !== ms.id).slice(0, 10).map((x) =>
      `<a href="/karsilastir/${escHtml(x.id.replace(/_/g, "-"))}">${escHtml(x.label)}</a>`
    ).join("");
    const ssrHtml = `<section class="seo-ssr-card" aria-label="Tarihsel Karşılaştırma">
      <h2>${escHtml(ms.label)} (${escHtml(ms.from)}–${escHtml(ms.to)})</h2>
      <div class="seo-ssr-meta">İki Toplumlu Karşılaştırma · Odak: “${escHtml(ms.q)}” · Kıbrıs Türk Meclisleri vs Kıbrıs Cumhuriyeti Temsilciler Meclisi</div>
      <p class="seo-ssr-bio">${escHtml(ms.note)}</p>
      <div class="seo-ssr-links">${siblingLinks}</div>
    </section>`;

    return {
      title,
      description,
      canonical,
      ssrHtml,
      jsonLd: {
        "@context": "https://schema.org",
        "@graph": [
          {
            "@type": "WebPage",
            "@id": canonical,
            name: title,
            description,
            url: canonical,
            isPartOf: `${SITE_ORIGIN}/#website`,
          },
          breadcrumbLd([
            { name: "Ana Sayfa", url: `${SITE_ORIGIN}/` },
            { name: ms.label, url: canonical },
          ]),
        ],
      },
    };
  }

  if (kind === "gundem") {
    const tpData = await fetchUpstreamJson("/topics_index.json");
    const topics = tpData?.topics || [];
    const tp = topics.find((t) => t.id.replace(/_/g, "-").toLowerCase() === rawSlug || slugifyTr(t.id) === rawSlug);
    if (!tp) return { notFound: `“${rawSlug}” başlıklı gündem konusu bulunamadı.` };

    const canonicalSlug = tp.id.replace(/_/g, "-");
    const canonical = `${SITE_ORIGIN}/gundem/${canonicalSlug}`;
    const title = `${tp.label} Meclis Konuşmaları (1960–2026) · Kıbrıs Meclis Arşivi`;
    const termsPreview = (tp.terms || []).slice(0, 8).join(", ");
    const description = `${tp.label} konusunda ${fmtTr(tp.total)} meclis konuşması (1960–2026). ${tp.note || ""} İlgili terimler: ${termsPreview}.`.trim();
    const siblingLinks = topics.filter((t) => t.id !== tp.id).slice(0, 12).map((t) =>
      `<a href="/gundem/${escHtml(t.id.replace(/_/g, "-"))}">${escHtml(t.label)}</a>`
    ).join("");
    const ssrHtml = `<section class="seo-ssr-card" aria-label="Gündem Konusu">
      <h2>${escHtml(tp.label)} — Meclis Gündem Başlığı</h2>
      <div class="seo-ssr-meta">${fmtTr(tp.total)} konuşma (1960–2026) · Anahtar terimler: ${escHtml(termsPreview)}</div>
      ${tp.note ? `<p class="seo-ssr-bio">${escHtml(tp.note)}</p>` : ""}
      <div class="seo-ssr-links">${siblingLinks}</div>
    </section>`;

    return {
      title,
      description,
      canonical,
      ssrHtml,
      jsonLd: {
        "@context": "https://schema.org",
        "@graph": [
          {
            "@type": "CollectionPage",
            "@id": canonical,
            name: title,
            description,
            url: canonical,
            isPartOf: `${SITE_ORIGIN}/#website`,
          },
          breadcrumbLd([
            { name: "Ana Sayfa", url: `${SITE_ORIGIN}/` },
            { name: tp.label, url: canonical },
          ]),
        ],
      },
    };
  }

  return null;
}

async function handleSitemap(isHead = false, ctx = null) {
  const cacheKey = new Request(`${SITE_ORIGIN}/sitemap.xml`, { method: "GET" });
  try {
    const cached = await caches.default.match(cacheKey);
    if (cached) {
      return isHead
        ? new Response(null, { status: cached.status, headers: cached.headers })
        : cached;
    }
  } catch {
    // Ignore cache read failures and generate fresh sitemap
  }

  const [spkData, termsData, tpData] = await Promise.all([
    fetchUpstreamJson("/speakers_index.json"),
    fetchUpstreamJson("/terms_index.json"),
    fetchUpstreamJson("/topics_index.json"),
  ]);

  const urls = [{ loc: `${SITE_ORIGIN}/`, priority: "1.0", changefreq: "weekly" }];
  for (const ms of MILESTONES) {
    urls.push({ loc: `${SITE_ORIGIN}/karsilastir/${ms.id.replace(/_/g, "-")}`, priority: "0.9", changefreq: "monthly" });
  }
  for (const t of termsData?.terms || []) {
    urls.push({ loc: `${SITE_ORIGIN}/donem/${t.id.replace(/:/g, "-")}`, priority: "0.85", changefreq: "monthly" });
  }
  for (const tp of tpData?.topics || []) {
    urls.push({ loc: `${SITE_ORIGIN}/gundem/${tp.id.replace(/_/g, "-")}`, priority: "0.8", changefreq: "weekly" });
  }

  const seenSpeakerSlugs = new Set();
  for (const s of spkData?.speakers || []) {
    if (!s.v || s.r || (s.s || 0) < 10) continue;
    const sl = slugifyTr(s.n);
    if (!sl || seenSpeakerSlugs.has(sl)) continue;
    seenSpeakerSlugs.add(sl);
    urls.push({ loc: `${SITE_ORIGIN}/konusmaci/${sl}`, priority: "0.7", changefreq: "monthly" });
  }

  const body = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls
    .map((u) => `  <url><loc>${escXml(u.loc)}</loc><changefreq>${u.changefreq}</changefreq><priority>${u.priority}</priority></url>`)
    .join("\n")}\n</urlset>\n`;
  const byteLen = new TextEncoder().encode(body).byteLength;

  const resp = new Response(body, {
    status: 200,
    headers: {
      "Content-Type": "application/xml; charset=utf-8",
      "Content-Length": String(byteLen),
      "Cache-Control": "public, max-age=3600, s-maxage=3600",
      "X-Content-Type-Options": "nosniff",
    },
  });

  try {
    ctx?.waitUntil(caches.default.put(cacheKey, resp.clone()).catch(() => {}));
  } catch {
    // Ignore cache write failures
  }

  return isHead ? new Response(null, { status: 200, headers: resp.headers }) : resp;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.protocol === "http:" || url.hostname === "www.kktcmeclisarsivi.org") {
      url.protocol = "https:";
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

    const isGetOrHead = request.method === "GET" || request.method === "HEAD";
    const isHead = request.method === "HEAD";

    if (isGetOrHead && url.pathname === "/robots.txt") {
      const robotsBody = `User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: ${SITE_ORIGIN}/sitemap.xml\n`;
      const byteLen = new TextEncoder().encode(robotsBody).byteLength;
      return new Response(isHead ? null : robotsBody, {
        status: 200,
        headers: {
          "Content-Type": "text/plain; charset=utf-8",
          "Content-Length": String(byteLen),
          "Cache-Control": "public, max-age=86400",
          "X-Content-Type-Options": "nosniff",
        },
      });
    }

    if (isGetOrHead && url.pathname === "/sitemap.xml") {
      return handleSitemap(isHead, ctx);
    }

    const seoMeta = isGetOrHead ? await resolveSeoMeta(url.pathname) : null;
    if (seoMeta?.notFound) {
      return buildNotFoundResponse(seoMeta.notFound, isHead);
    }

    if (seoMeta && isHead) {
      return new Response(null, {
        status: 200,
        headers: {
          "Content-Type": "text/html; charset=utf-8",
          "X-Content-Type-Options": "nosniff",
          "Referrer-Policy": "strict-origin-when-cross-origin",
          "Cache-Control": "public, max-age=1800, s-maxage=3600",
        },
      });
    }

    if (seoMeta) {
      const upstreamResp = await fetch(UPSTREAM + "/index.html", {
        method: "GET",
        headers: { "User-Agent": request.headers.get("User-Agent") || "Mozilla/5.0" },
        cf: { cacheTtl: 300, cacheEverything: true },
      });
      const headers = new Headers(upstreamResp.headers);
      headers.delete("x-frame-options");
      headers.delete("link");
      headers.delete("content-length");
      headers.set("Content-Type", "text/html; charset=utf-8");
      headers.set("X-Content-Type-Options", "nosniff");
      headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
      headers.set("Cache-Control", "public, max-age=1800, s-maxage=3600");

      const safeLdJson = JSON.stringify(seoMeta.jsonLd).replace(/</g, "\\u003c");
      const transformed = new HTMLRewriter()
        .on("title", { element(el) { el.setInnerContent(seoMeta.title); } })
        .on('meta[name="description"]', { element(el) { el.setAttribute("content", seoMeta.description); } })
        .on('link[rel="canonical"]', { element(el) { el.setAttribute("href", seoMeta.canonical); } })
        .on('meta[property="og:url"]', { element(el) { el.setAttribute("content", seoMeta.canonical); } })
        .on('meta[property="og:title"]', { element(el) { el.setAttribute("content", seoMeta.title); } })
        .on('meta[property="og:description"]', { element(el) { el.setAttribute("content", seoMeta.description); } })
        .on('meta[name="twitter:title"]', { element(el) { el.setAttribute("content", seoMeta.title); } })
        .on('meta[name="twitter:description"]', { element(el) { el.setAttribute("content", seoMeta.description); } })
        .on("script#ld-json", { element(el) { el.setInnerContent(safeLdJson, { html: true }); } })
        .on("div#seo-ssr-slot", { element(el) { el.setInnerContent(seoMeta.ssrHtml, { html: true }); } })
        .transform(upstreamResp);

      return new Response(transformed.body, { status: 200, headers });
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
