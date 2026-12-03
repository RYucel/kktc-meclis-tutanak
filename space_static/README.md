---
title: KKTC Meclis Tutanak Arama
emoji: 🏛️
colorFrom: red
colorTo: gray
sdk: static
pinned: false
license: cc-by-4.0
datasets:
- stevevaius/KKTC_Meclis_Tutanak
short_description: 1960–2026 Kıbrıs meclis tutanakları arama (1.76M konuşma)
---

# Kıbrıs Meclis Tutanakları Arşivi (1960–2026+)

* **Canlı Web Uygulaması:** https://kktcmeclisarsivi.org
* **Açık Veri Seti (CC BY 4.0):** [`stevevaius/KKTC_Meclis_Tutanak`](https://huggingface.co/datasets/stevevaius/KKTC_Meclis_Tutanak)
* **Yapay Zekâ / LLM Kılavuzu:** https://kktcmeclisarsivi.org/llms.txt

[`stevevaius/KKTC_Meclis_Tutanak`](https://huggingface.co/datasets/stevevaius/KKTC_Meclis_Tutanak) veri seti üzerinde **sunucusuz (DuckDB-WASM + HTTP Range Parquet)** çalışan iki toplumlu, konuşmacı bazlı ve tam metin arama uygulaması.

* **1.761.331** konuşma bloğu (`1.283.172` Kuzey + `478.159` Güney) · **6.322** tekil birleşim (`3.719` Kuzey + `2.603` Güney) · **7.611** konuşmacı (`704` doğrulanmış kişi)
* **66+ Yıllık Kesintisiz Kapsam (1960–2026+):** Kıbrıs Türk Meclisleri (`TCM`, `KTY`, `KTFD`, Kurucu Meclisler ve KKTC Cumhuriyet Meclisi Dönem `1–10`) **ve** Kıbrıs Cumhuriyeti Temsilciler Meclisi (`1960–2026+`, `13/13` tüm yasama dönemleri — aktif `KC:13` `ΙΓ΄` dahil — Yunanca özgün metin + NLLB-200 Türkçe çeviri)
* **Özellikler:** Anlık konuşmacı otomatik tamamlama, iki meclis yan yana karşılaştırma (`14` tarihsel dönüm noktası), `20` konu kümesi analizi, yıllık konuşma yoğunluğu grafiği, tam metin / OCR toleranslı arama, tam oturum okuyucu, kaynak belge bağlantısı, CSV dışa aktarma, **W3C WebMCP (`document.modelContext`)** araçları ve temiz Edge-SSR kalıcı sayfalar (`/konusmaci/*`, `/donem/*`, `/karsilastir/*`, `/gundem/*`).
