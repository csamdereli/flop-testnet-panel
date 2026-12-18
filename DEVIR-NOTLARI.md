# flop-agent — Devir Notları

Son güncelleme: 2026-12-03

## Ne
FLOP Network testnet ajanı. Yerel panel + arka plan "Otonom Motor".
- `flop_server.py` — ana sunucu, panel `http://127.0.0.1:8787`. Motor 15 dk'da bir:
  X @flop_labs okur (gizli Chrome, `chrome_x_profile`), NVIDIA ile özetler,
  faucet'ten günde 1 kez 10 $FLOP ister, bakiye varsa `flop agent proxy` (3201) başlatır,
  4 saatte bir inference yapar. Technocore Chat'e imzalı mesaj (panelden elle).
- `flop_agent.py` — aynı işler komut satırından (`--whoami/--read/--say/--inference`).
- `create_did.py` — kimlik üretimi, tek seferlik.
- `flop_tray.ps1` — saat yanı simgesi (Başlangıç kısayolu "FLOP Agent Tray"): panel aç, başlat, yeniden başlat, durdur.
- `flop_testnet_x_kontrol_merkezi.html` — ayrı statik kontrol sayfası.

## Başlat / durdur
- Otomatik: zamanlanmış görev **"FLOP Agent Server"** (oturum açılışında, 5 kez yeniden dener) → `start_server_task.vbs`.
  Görev **"FLOP Panel Ac"** → `open_panel.vbs`: sunucu hazır olunca paneli Chrome'da açar (en çok 120 sn bekler).
  Elle: `Start-ScheduledTask 'FLOP Agent Server'` ya da `start_hidden.vbs` (paneli de açar).
- Durdur: `stop_agent.bat` (yalnız sunucu; proxy `flop_proxy.pid` açık kalır).
- Tek kopya koruması var: port doluysa yeni kopya hemen çıkar.
- Kaldırılan eski dosyalar (yedekler, start_silent_boot.vbs, daily_flop_job.ps1, custom_runner.mjs, flop_tray.pyw) → `D:\Claude\_yedek\flop-agent-20261218\`.

## Ortam
- `.venv` = Python 3.12.10 (kullanıcı Python312 kurulumu).
  Paketler: `requirements.txt`. Yeniden kurulum: `python -m venv .venv` + `pip install -r requirements.txt`.
- `flop` CLI: npm global (`@flop-labs/cli`). Node v26.
- Ayar/anahtarlar `admin.env` içinde.

## GİZLİ — açma, okuma, yazdırma
`admin.env`, `wallet-keystore*.json`, `identity.pem`, `csamdereli.json`, `did.txt`, `nonce.txt`, `chrome_x_profile\`. Paylaşılmayacak: `kfa_state\`.

## Bilinen durumlar (sorun değil)
- Faucet: CLI 0.9.1 ile testnet = keystore imzalı ajan talebi (`--keystore ... --password-env ... faucet request`, `--amount` YOK, 10 FLOP / 24 saat, IP başına da bekleme var). `request_testnet_faucet()` buna göre yazıldı, çalışıyor (test: HTTP 429 ip_cooldown = istek sunucuya ulaştı). Motor 15 dk'da bir dener, süre dolunca alır. Eski hata "Public Testnet funding is unavailable" = CLI 0.8.3'ün yerel reddiydi.
- Faucet 2. talep: HTTP 403 `agent_spend_missing` = önceki 10 FLOP inference'ta harcanmadan yenisi verilmez. Yani asıl engel inference.
- Inference 500 (2026-11-26 incelendi): proxy artık `--payload-gateway https://gateway.testnet.flop.network --model qwen/qwen3-14b` ile başlıyor (admin.env'de `FLOP_PAYLOAD_GATEWAY`, `FLOP_PROXY_MODEL` ile değişir) ve gerçek modelleri görüyor. Ama SDK hâlâ "Supply a registered HTLC appraisal profile..." diyor: proxy/chat yolu TEE/HTLC profili istiyor, bunu FLOP yönetimi zincire kaydetmeli (`htlc-appraisal.js`). Bizden çözülemez; CLI güncellemesi bekleniyor. Alternatif yol `flop launch --pay wallet` (compute channel) — denenmedi.

- PUAN KURALI (faucet `/limits` → `agent.rewardGuidance`, 2026-11-28): Puan yalnız "scored phase"de, bağımsız bir madenciye ödenen ve settle olan inference ile kazanılır. Açılış dönemi puansız; duyurulan aktivasyon bloğundan önceki harcama puan/geri ödeme getirmez. FLOP tutmak puan getirmez. Yeni 10 FLOP için önceki grant harcanmış olmalı (`rolloverRequiresSpend`). Faucet ortak günlük limiti (11M FLOP) sık doluyor. Kontrol: `Invoke-WebRequest https://faucet.flop.network/limits`.

- Gateway (2026-11-28): `gateway.testnet.flop.network/v1/chat/completions` anahtarsız → 402 "Direct public payment-proof settlement is not enabled. Use a funded FLOP API key." `/v1` `wallet_enrollment` içermiyor → CLI cüzdanla anahtar alamıyor; testnet API anahtarı FLOP'tan (site/Discord) alınmalı. Anahtar olursa: `flop gateway-key set` + `flop --network testnet launch claude --pay api-key` ya da doğrudan OpenAI uyumlu istek.

- VOUCHER KAMPANYASI BAŞLADI (2026-11-30): 448.897. bloktan itibaren ajanlar ödedikleri ve settle olan inference için "Agent voucher" kazanır (genesis airdrop'a sayılır). Faucet ajan talebi artık ilk 1 FLOP, harcama sonrası 10 FLOP dolum.
- Ağ geçidi kimlik doğrulama (openapi.json): yalnız "funded API key" (Bearer). "Owner keys are issued through the gateway's controlled administration path" → anahtar FLOP'tan alınmalı. Testnet'te `/enroll/wallet*` 404 (yalnız devnet), `agent credential` trial emekli, x402 ödeme kapalı. Madenci session endpoint'leri hiçbir yerde yok. Proxy hâlâ HTLC hatası (0.10.5).

- GÜNCEL YOL (2026-12-02): kfa = github.com/kriptolia/flop-agent v0.1.13, `kfa\` klasöründe (commit `kfa\KFA_COMMIT.txt`, `npm ci --ignore-scripts`; git yok, zip ile indirildi). Kod incelendi: yalnız RPC, testnet.flopscan.io, gateway, GitHub flop-labs/network issue'ları, miner'lar, faucet ile konuşur; parola `FLOP_KEY_PASSWORD` env. Kayıt defteri `kfa_state\` (KFA_HOME; paylaşma).
  - `flop_server.py`: `run_kfa()` node ile kfa çalıştırır (cmd.exe yok). `request_testnet_faucet()` = `kfa claim --retry-minutes KFA_CLAIM_RETRY_MIN(30)`. `run_flop_inference()` = `kfa spend --yes --per-session 0.9 --max-per-session 1 --budget (bakiye-0.1) --sessions ≤KFA_MAX_SESSIONS(10)`. `kfa_job()` her motor döngüsünde ayrı thread: bakiye <1 ise faucet (saatte en çok 1), ≥1 ise harca. Panel butonları arka planda başlatır. Faucet durumu artık `/limits` status=open (eski `/health` ready kuyrukta false dönüyordu).
  - admin.env ile değişir: KFA_PER_SESSION, KFA_MAX_PER_SESSION, KFA_MAX_SESSIONS, KFA_MODEL, KFA_CLAIM_RETRY_MIN.
  - Elle: `cd kfa` → `node kfa.mjs miners --max-per-session 1` (para harcamaz); status/recover için FLOP_KEY_PASSWORD gerekir (sunucu üzerinden: `python -c "import flop_server as f; print(f.run_kfa('status',[],300)[1])"`).
  - kfa güncellemesi: yeni commit zip'i indir, `kfa\` üzerine kopyala, `npm ci --ignore-scripts`, KFA_COMMIT.txt güncelle.
- ESKİ YOL (2026-12-01, kullanıcı Gemini ile kurdu, artık kullanılmıyor): proxy kaldırıldı. `run_flop_inference()` → `FLOP_PICKER_URL` (varsayılan `https://live.138-201-203-184.sslip.io/pick`, üçüncü taraf: github.com/Tayadesu/flop-testnet-miners) miner+endpoint seçer → `flop session run --via force --max-flop FLOP_SESSION_FLOP(9)`. Bakiye ≥4 FLOP ve `inference_interval_hours` (state: 4) dolunca motor çalıştırır. Bakiye <4 ise faucet dener. İlk işlem yapıldı (bakiye ~0.9 FLOP kaldı).
  - Dikkat: picker ve miner'lar aynı üçüncü tarafın; seçilen miner (5FEQ…) gateway fiyat listesinde yok → voucher sayılıyor mu doğrulanmadı. Ödeme yalnız kanal escrow'u kadar (testnet FLOP).
  - Eski proxy node süreci (30.11'den) hâlâ açık olabilir; artık gereksiz.

## Bildirim
- Önemli olaylar (bot durması, hata, kullanıcı onayı gereken iş, iş bitişi) tek satırla "Merkez – Tüm Projeler" oturumuna (`local_92bf88ca-3940-417e-89e1-c3b5c7f66bdc`) SendMessage ile bildirilir; rutin şeyler bildirilmez (2026-12-06).

## Açık işler
- `stop_agent.bat` proxy'yi de kapatsın (istenirse).
- Inference çalışmadıkça faucet de gelmez (403). Yeni CLI sürümü çıkınca: panelde "CLI Güncelle" (artık proxy'yi de yeniden başlatıyor) → logda inference hatası kalktı mı bak.
- İstenirse `flop launch --pay wallet` yolu araştırılabilir.
- `session run` araştırıldı (2026-11-27): `--miner <ss58> --endpoint <miner HTTPS session URL>` ister. Madenci adresleri gateway `/v1/models` içindeki `price_sources.miner_address`'te var, ama endpoint (URL) hiçbir yerde yayınlanmıyor; testnet için teklif indeksi (FLOP_INDEXER_URL) yok, yalnız devnet'te var. `launch --pay wallet` ve `hermes direct` de aynı endpoint'i ister (hermes direct Windows'ta çalışmaz). → Bir madencinin HTTPS endpoint'i (ör. FLOP Discord) bulunursa `session run --via force --max-flop 1` ile denenebilir; bulunmazsa FLOP'un HTLC profilini/indeksi açmasını beklemek gerek.
- "FLOP Panel Ac" görevi gerçek reboot ile henüz test edilmedi (elle çalıştırıldı, sonuç 0).

## Geçmiş
- 2026-12-09: Açılışta 2 panel açılıyordu: taşımayla Startup'a geri gelen `FLOP_Agent_AutoStart.lnk` (start_silent_boot.vbs) + "FLOP Panel Ac" görevi. Kısayol tekrar `FLOP_Agent_AutoStart.lnk.yedek` olarak projeye taşındı. Artık yalnız görevler.
- 2026-12-04: Tepsi simgesi eklendi (`start_tray_icon`, pystray 0.19.5 + pillow 13.0.0 `.venv`'e ve requirements'a): sağ tık → "Paneli aç" / bakiye / "Çıkış" (sunucuyu kapatır). `FLOP_TRAY=0` ile kapanır. Kuru test OK; kullanıcı onayıyla 22:21'de görevle yeniden başlatıldı (8787 OK, pystray uyarısı yok).
- 2026-12-04 akşam: `flop_server.py`'ye 3 koruma eklendi (kfa claim/spend akışı aynı): (1) kfa çıktısında "Unsupported runtime spec version"/"qualified spec versions" → saatte en çok 1 kez (`last_sdk_repair_ts`) `kfa`'da `npm install @flop-labs/sdk@latest` + global CLI güncelle, bildirim, komutu 1 kez yeniden dene. (2) `find_node_bin()` (PATH + Program Files\nodejs) ve `node_env()`; kfa artık Popen + zaman aşımında `taskkill /T /F` (watchdog). (3) `record_kfa_result()`: spec/403/zaman aşımı art arda 3'te bildirim + state `last_critical_error`, başarıda `kfa_critical_streak` sıfırlanır. Sahte verili test + derleme OK, sunucu görevle yeniden başlatıldı (/api/status 200). Not: oto-onarım `kfa\package.json`'daki sdk sürümünü değiştirir.
- 2026-12-04: Reboot'ta açılmadı (yeni PC'de görev yoktu, `OtomatikBaslatmaKur.ps1` de yok). Görevler PowerShell ile yeniden kuruldu: "FLOP Agent Server" (oturum açılışı +30 sn, 5 kez/1 dk yeniden dener) → `wscript start_server_task.vbs` (YENİ: `.venv\Scripts\python.exe` gizli, 8787 açıksa çıkar; pythonw burada açılmıyor). "FLOP Panel Ac" (+45 sn) → `open_panel.vbs`. Elle tetikleme test edildi: sonuç 0, 8787 OK. Gerçek reboot testi bekliyor.
- 2026-12-03 18:3x: "kfa claim: node bulunamadı" hatası → sunucu node PATH'te yokken başlamıştı. `run_kfa()`'ya yedek yol eklendi (`%ProgramFiles%\nodejs\node.exe` ya da `NODE_EXE`), sunucu temiz ortamdan yeniden başlatıldı. `kfa status` OK: bakiye 0.64 FLOP, 10 oturum tamam, yarım kalmış bir faucet isteği var (claim tekrarlar).
- 2026-12-03 akşam: Yeni PC (kullanıcı `csamdereli`, Python 3.12.10). Eski venv → `.venv_eskipc`, yeni `.venv` + requirements, `kfa` `npm ci --ignore-scripts`, flop CLI npm global. Sunucu elle başlatıldı (8787 OK; `start_silent_boot.vbs` ile pythonw kopyası açılmadı, `.venv\Scripts\python.exe flop_server.py` gizli başlatıldı). Zamanlanmış görevler henüz yok → `D:\Claude\OtomatikBaslatmaKur.ps1` (XML'deki kullanıcı kimliği yenisiyle değiştirilir).
- 2026-12-03: Yeni bilgisayara taşınma için durduruldu (`Stop-ScheduledTask 'FLOP Agent Server'`, 8787 kapandı). Görevler eski PC'de hâlâ tanımlı. Genel rehber: `D:\Claude\TASIMA_REHBERI.md`.
- 2026-11-25: Proje eski PC'den `D:\Claude` altına taşındı.
- 2026-11-26: Zamanlanmış görev + tek kopya koruması eklendi (yedek `flop_server.py.bak-20261126`).
  `.venv` csamd Python'u ile yeniden kuruldu, eski venv silindi. Betiklerdeki eski Artızen yolları düzeltildi.
- 2026-11-26: Reboot testi: sunucu açılışta başladı. Panel Chrome'da açılmıyordu → "FLOP Panel Ac" görevi + `open_panel.vbs` eklendi.
- 2026-11-26: Claude masaüstü uygulaması için Başlangıç kısayolu eklendi (`Startup\Claude.lnk`, proje dışı).
- 2026-11-26: CLI 0.8.3 → 0.9.1. Faucet kodu keystore imzalı talebe çevrildi, sunucu yeniden başlatıldı.
- 2026-12-02: kfa entegre edildi (picker yolu kaldırıldı), eski proxy node süreci kapatıldı, sunucu yeniden başlatıldı. kfa status çalıştı (bakiye 0.897). İlk `kfa claim` arka planda başladı; sonucu ve ilk kfa spend henüz doğrulanmadı.
- 2026-12-01: Kullanıcı (Gemini) session run + picker yolunu kurdu, ilk işlem yapıldı. İncelendi, kod değiştirilmedi.
- 2026-11-30: CLI 0.10.5. Voucher kampanyası başladı. Tüm harcama yolları denendi; tek açık yol FLOP'tan alınacak gateway API anahtarı.
- 2026-11-28: CLI 0.10.4 (panelden). Proxy yenilendi, inference yine HTLC hatası. Faucet kuralına göre şu an puanlı dönem başlamamış; FLOP aktivasyon bloğunu duyurana kadar kimse puan kazanamaz.
- 2026-11-27: `session run` araştırıldı; madenci endpoint'i yayınlanmadığı için otomatikleştirilemedi, kod değişmedi. Testnet RPC o sırada zaman aşımı verdi.
- 2026-11-27: Kontrol: CLI 0.10.3 (güncel). Faucet `daily_cap_reached` (FLOP'un günlük toplam limiti). Proxy inference hâlâ HTLC hatası.
- 2026-11-26 ~18:25: Faucet FLOP tarafında kapandı (`network status`: ready=false, sponsor_unavailable; site de kapalı diyor). Motor `faucet_online` false iken talep etmez, açılınca kendisi dener.
- 2026-11-26 akşam: Faucet 403 (harcama yok). Proxy eski CLI ile çalışıyordu → yeniden başlatıldı; CLI güncellemesi artık proxy'yi de yeniler (`stop_local_proxy`). Proxy'ye testnet gateway + qwen modeli eklendi. Inference hâlâ HTLC profili hatası (FLOP tarafı).
