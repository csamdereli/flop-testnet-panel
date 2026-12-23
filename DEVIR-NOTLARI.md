# flop-agent — Devir Notları

Son güncelleme: 2026-12-23 03:2x

## Ne
FLOP Network testnet ajanı. Yerel panel + arka plan "Otonom Motor". Dış repoya (kriptolia) çalışma zamanı bağımlılığı YOK.
- `flop_server.py` — panel `http://127.0.0.1:8787`. Motor 15 dk'da bir: X @flop_labs okur (gizli Chrome), NVIDIA ile özetler,
  `kfa_job()`: bakiye < oturum+0.1 ise faucet (saatte en çok 1), "Oto" açıksa `kfa spend` (tek kopya, `KFA_JOB_LOCK`).
- `kfa/` — harcama/faucet motoru: kriptolia/flop-agent 0.1.22 (MIT) tabanlı KENDİ ÇATALIMIZ (`kfa/CATAL.md`).
  Otomatik zip güncellemesi kaldırıldı; `kfa.mjs` GitHub sürüm kontrolü varsayılan kapalı (`KFA_UPDATE_CHECK=1` ile açılır).
- Panel ayarları (8B/16B/32B, Per, Max, Çarp, Oto) → `panel_ayarlar.json` (gitignore), `admin.env`'in önüne geçer.
  Çarp → kfa `--max-fee-multiplier` (üstünde kanal açılmaz). Oto=0 → otomatik harcama yok.
- `create_did.py` — kimlik üretimi, tek seferlik.
- `flop_tray.ps1` — saat yanı simgesi (Başlangıç kısayolu "FLOP Agent Tray"): panel aç, başlat, yeniden başlat, durdur.

## Başlat / durdur
- Otomatik: zamanlanmış görev **"FLOP Agent Server"** (oturum açılışında, 5 kez yeniden dener) → `start_server_task.vbs`.
  Görev **"FLOP Panel Ac"** → `open_panel.vbs`: sunucu hazır olunca paneli Chrome'da açar (en çok 120 sn bekler).
  Elle: `Start-ScheduledTask 'FLOP Agent Server'` ya da tepsi simgesi / panel "Yeniden Başlat".
- Durdur: tepsi simgesi → "Sunucuyu Durdur" (kfa çalışırken onay sorar).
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
  - `flop_server.py`: `run_kfa()` node ile kfa çalıştırır (cmd.exe yok). `request_testnet_faucet()` = `kfa claim --retry-minutes KFA_CLAIM_RETRY_MIN` (panel "Faucet dk", varsayılan 240; kfa ~dakikada bir dener — faucet genelde 50-70. denemede verir). `run_flop_inference()` = `kfa spend --yes --per-session 0.9 --max-per-session 1 --budget (bakiye-0.1) --sessions ≤KFA_MAX_SESSIONS(10)`. `kfa_job()` her motor döngüsünde ayrı thread: bakiye <1 ise faucet (saatte en çok 1), ≥1 ise harca. Panel butonları arka planda başlatır. Faucet durumu artık `/limits` status=open (eski `/health` ready kuyrukta false dönüyordu).
  - admin.env ile değişir: KFA_PER_SESSION, KFA_MAX_PER_SESSION, KFA_MAX_SESSIONS, KFA_MODEL, KFA_CLAIM_RETRY_MIN.
  - Elle: `cd kfa` → `node kfa.mjs miners --max-per-session 1` (para harcamaz); status/recover için FLOP_KEY_PASSWORD gerekir (sunucu üzerinden: `python -c "import flop_server as f; print(f.run_kfa('status',[],300)[1])"`).
  - kfa güncellemesi: yeni commit zip'i indir, `kfa\` üzerine kopyala, `npm ci --ignore-scripts`, KFA_COMMIT.txt güncelle.
- ESKİ YOL (2026-12-01, kullanıcı Gemini ile kurdu, artık kullanılmıyor): proxy kaldırıldı. `run_flop_inference()` → `FLOP_PICKER_URL` (varsayılan `https://live.138-201-203-184.sslip.io/pick`, üçüncü taraf: github.com/Tayadesu/flop-testnet-miners) miner+endpoint seçer → `flop session run --via force --max-flop FLOP_SESSION_FLOP(9)`. Bakiye ≥4 FLOP ve `inference_interval_hours` (state: 4) dolunca motor çalıştırır. Bakiye <4 ise faucet dener. İlk işlem yapıldı (bakiye ~0.9 FLOP kaldı).
  - Dikkat: picker ve miner'lar aynı üçüncü tarafın; seçilen miner (5FEQ…) gateway fiyat listesinde yok → voucher sayılıyor mu doğrulanmadı. Ödeme yalnız kanal escrow'u kadar (testnet FLOP).
  - Eski proxy node süreci (30.11'den) hâlâ açık olabilir; artık gereksiz.

## Bildirim
- Önemli olaylar (bot durması, hata, kullanıcı onayı gereken iş, iş bitişi) tek satırla "Merkez – Tüm Projeler" oturumuna (`local_92bf88ca-3940-417e-89e1-c3b5c7f66bdc`) SendMessage ile bildirilir; rutin şeyler bildirilmez (2026-12-06).

## Açık işler
- 3 GÜNLÜK GÖZETİM (22.12 22:00 → 25.12 22:00): zamanlanmış görev "flop-3gun-gozetim". Bitince görevi kapat.
  - Kullanıcı (Telegram 23.12 06:08): FLOP ayar ve takip kararları Claude'da; çarpanın düşmesi bekleniyor, güncellemeler mutlaka yapılsın. Sınırlar aynı (gizli dosya, anahtar/parola yok, rezerv ≥8, Çarp ≤100). Çarpan ≤50x olunca motor gündüz de harcar (CHEAP_FEE_MULT=50). Önemli değişiklik → Telegram (`tg_onay.py mesaj --metin`).
  - Bekleyen: zaman aşımı değişikliği için `/api/restart` (kfa boşken; 05:19 faucet claim ~09:20'ye kadar sürebilir).
- 22.12 sabah: 04:56 ve 10:32 oturumları da iade edildi (ücret ~2,24 + ~1,57); bakiye 16,64. Dünden beri 6 denemede 1 kesinleşme. Model karşılaştırma (11:00): qwen3-8b en ucuz 4,00 FLOP; qwen3-32b-fp8 uygun miner yok; 14b (en ucuz ~1,01) en iyisi. Çarpan 100x.
- 22.12 gece denemesi (kullanıcı onayı, Çarp 100, 2 oturum): 4 oturumdan 1 kesinleşti, ağ ücretleri ~6,45 FLOP; bakiye 17,40 → 10,45. Rezerv şimdi 10 (eldeki korunur, yalnız faucet FLOP'u harcanır). Faucet 04:53'te 10 FLOP verdi (bakiye 20,45). Sunucu 04:55'te yeni ücret korumasıyla yeniden başlatıldı; ilk tur bütçe 2,00, 2 oturum (en kötü durumda bakiye ~13,85). Faucet otomatik yalnız bakiye < Per+0,1 iken istenir → başarılı oturumdan sonra panel "Faucet" ile elle istemek gerekir.
- (22.12: varsayılan prompt kaldırıldı, çok tur geldi) 19.12 kfa spend değişiklikleri (max-tokens 4096, varsayılan prompt, 2.5 rezerv, aggregateGn uyarısı) devrede (13:42); kesinleşmiş gerçek oturumda henüz doğrulanmadı (çarpan ~100x > 50x). Not: `--prompt` verilince kfa ölçüm tablosunu göndermez (prompt token azalır).
- kfa claim EPERM (23.12 03:06): journal .tmp → .json rename Windows'ta kilitli dosyaya çarptı (panel okuması/antivirüs olabilir); tekrar ederse kfa yazmaya yeniden deneme eklenmeli.
- kfa claim EPERM (23.12 03:06): journal .tmp → .json rename Windows'ta kilitli dosyaya çarptı (panel okuması/antivirüs olabilir); tekrar ederse kfa yazmaya yeniden deneme eklenmeli.
- kfa testlerinde 1 eski hata: "spend: pays the best miner until the budget is used" (değişiklikten önce de başarısızdı).
- Ağ ücret çarpanı ~100x (18.12): 50x sınırında kfa kanal açmıyor; bilinçli. Sınırı paneldeki "Çarp" değiştirir.
- "FLOP Panel Ac" görevi gerçek reboot ile henüz test edilmedi.
- KİLİTLENME (19.12 00:18): bakiye 17,4 FLOP. Faucet reddediyor: "son hibeden sonra bağımsız miner'lara ≥0,425 FLOP kesinleşmiş ödeme yok" (kesin red, kfa tekrar denemez). Harcama da ağ çarpanı 100x > Çarp 50x olduğu için durmuş. Çözüm: ya çarpan düşene kadar bekle (motor kendi harcar), ya kullanıcı panelde Çarp=100 yapar (oturum başı ~0,85 FLOP kanal ücreti, başarısızsa +~1,36 iade). Karar kullanıcıda.

## Yeni pencerede devam (19.12)
- Panel 0.1.26, sunucu çalışıyor, git temiz (son commit "Faucet deneme süresi panelden ayarlanır"). GitHub: csamdereli/flop-testnet-panel (main, sızıntı taraması temiz).
- Faucet kuralı (kullanıcı): tek istekte gelmez; 240 dk boyunca ~dakikada bir denenir, genelde 50-70. denemede gelir. Panel "Faucet dk"=240 (panel_ayarlar.json).
- Otomatik faucet yalnız bakiye < Per+0,1 iken ve son denemeden ≥1 saat sonra; panel "Faucet" butonu kuralsız hemen dener.
- İlk iş: loga bak (`/api/status`), çarpan ve faucet durumunu kullanıcıya söyle; yukarıdaki kilitlenme kararını sor.

## Geçmiş
- 23.12.2026 05:4x: Kullanıcı (Telegram) Kriptolia 0.1.26 tweetini istedi. 0.1.26 zaten bizde. Öneri 12 tur → `panel_ayarlar.json` KFA_TURNS=12 (yedek .bak-20261223); `run_flop_inference` zaman aşımı `sessions*max(30,turns*4)` dk'ya çıkarıldı. Sunucu YENİDEN BAŞLATILMADI (kfa_busy, faucet claim sürüyor) → sonraki gözetim kfa boşken `/api/restart` yapsın. Tweetteki `--max-per-session 2 --budget 8` uygulanmadı (kullanıcı onayı gerekir). Faucet 04:39'da 10 FLOP verdi; 05:18 2 oturum kesinleşti; bakiye 17,93, voucher 101. Kullanıcıya Telegram'la bildirildi. 05:5x: tweetteki 4 özellik (hızlı miner/dizin, 100 görev, tur yeniden gönderme, faucet makbuzu) kfa 0.1.26'da var ve panelde devrede; Telegram'la bildirildi.
- 23.12.2026 03:2x (gözetim): Bakiye 12,51, çarpan 100x, voucher 98 kesinleşmiş (~64,7 FLOP). Gece modu 01:41'de 1 oturum kesinleştirdi (0,42 FLOP, ücret ~0,94); motor faucet istedi, 84 deneme "kapasite dolu", 03:06'da kfa claim `EPERM rename kfa_state\journal-*.json.tmp` hatasıyla düştü → hibe yok. 03:16'da yeni gece spend sürüyor (kfa_busy), elle faucet istenmedi; periyodik deneme tekrar dener. Kriptolia güncel (aee70d7). FLOP duyurusu yok (X: sdk 0.18.0 zaten kurulu; issue 1884/1338 yalnız miner ilanları).
- 23.12.2026 00:3x (gözetim): Bakiye 13,87, çarpan 100x, voucher 97 kesinleşmiş (~64,6 FLOP tahmini), son 24 saatte 1. Faucet istenmedi (04:53 hibesinden sonra kesinleşmiş oturum yok, kural reddeder; 22:00 periyodik deneme "kapasite dolu"). kfa çatalı kriptolia 0.1.26 (aee70d7) ile üç yollu birleştirildi, çakışma yok, yerel değişiklikler korundu; yeni `tasks.mjs` (çok turlu görevler), uzun oturumda ek miner kaynağı hayesfloptribe.com dizini (yalnız GET, adres/endpoint; zincirde doğrulanır). Testler 173/174 (eski hata). /api/restart → panel "yerel 0.1.26". FLOP duyurusu yok (runtime 1.14.58 zaten destekli).
- 22.12.2026 21:5x: Kullanıcı 3 gün (25.12 akşamına kadar) tam kontrolü Claude'a verdi. Sunucuya: `check_upstream_kfa()` saatte bir `git ls-remote` ile kriptolia/flop-agent main'e bakar (GitHub API 429 veriyordu), KFA_COMMIT.txt'den farklıysa WARN + Windows bildirimi + state `upstream_new_sha/version`; `periodic_faucet_try()` 6 saatte bir faucet dener (retry 30 dk). "FLOP 3 gün gözetim" zamanlanmış görevi 3 saatte bir kontrol eder (birleştirme, faucet, X).
- 22.12.2026 15:00: İlk 5 turlu elle deneme (14:43): 2 oturum da olmadı (biri hizmet vermedi; diğeri 1 tur 1,39M G_n işledi ama kapanış doğrulanamadı, miner 503). Ücret ~1,89, ~1,76 FLOP kanallarda kilitli (iade ücreti 1,39 > kanal tutarı olduğundan 0.1.24 iadeyi ücret düşene kadar bekletebilir). Bakiye 12,99. Kullanıcı rezervi 8 yaptı (15:0x): gece en çok 1 oturum (12,99−8=4,99 → 1×3,3).
- 22.12.2026 14:3x: kfa çatalı kriptolia 0.1.24 (ecf0bce) ile üç yollu birleştirildi (bizim Türkçe SDK mesajı, kapalı güncelleme kontrolü, sdk ^0.18.0 korundu). Yeni: çok turlu oturum (--turns), RPC yedekleri (publicnode, rubynodes), kârsız iade bekletme, miner asgarisi öğrenme. Düzeltme: `miners --turns` NaN (p.blockSeconds yok → DEFAULT_BLOCK_SECONDS). Panel: KFA_TURNS (vars. 5); --prompt artık yalnız kullanıcı verirse (prompt kfa ölçüm tablosunu kapatıyor, G_n/voucher düşüyordu); --max-tokens yalnız tek turda (çok turda kfa 256). kfa testleri 121/122 (eski hata).
- 22.12.2026 11:5x: Gece modu: AUTO_SPEND kapalıyken NIGHT_SPEND_ENABLED=1 ise harcama yalnız NIGHT_SPEND_HOURS (vars. 1-6, yerel saat) içinde ya da çarpan ≤ CHEAP_FEE_MULT (vars. 20x, son 1 saatte okunmuş) iken yapılır. Kesinleşmiş oturumdan sonra faucet otomatik istenir. Gösterge kartındaki Çarpan / Kanal Açma / İade Ek / Kilit artık zincirden (fee_multiplier.mjs + channelFeesNow) dolar. Açık: panel_ayarlar AUTO_SPEND=0, NIGHT_SPEND=1, CHEAP_FEE_MULT=50 (kullanıcı: gündüz 50x altında başlasın).
- 22.12.2026 11:3x: Kullanıcı isteğiyle otomatik harcama kapatıldı (panel_ayarlar AUTO_SPEND_ENABLED=0). 11:15 turu yarıda kesilmedi (açık kanal/iade bozulmasın). Bakiye 16,64.
- 22.12.2026 11:1x: Panele anlık ücret çarpanı eklendi (Kalan Bakiye kartı, "Çarpan: Nx (sınır Mx, saat)"; sınır üstü kırmızı). `kfa/fee_multiplier.mjs` zincirden okur; `refresh_fee_multiplier()` kfa_job içinde en çok 15 dk'da bir (hata: 5 dk sonra tekrar). Sunucu yeniden başlatıldı.
- 22.12.2026 04:5x: Gece denemesinde rezerv (13) aşıldı: kfa --budget ağ ücretlerini saymıyor (2. tur bütçe 1,48, ücret 4,03). Düzeltme: oturum sayısı = (bakiye − rezerv) // (max_per + KFA_FEE_WORST [vars. 2,3]); kfa bütçesi = oturum × max_per. Rezerv 13 → 10.
- 22.12.2026 01:4x: Kontrol: SDK oto-güncelleme gerçekte çalıştı (21.12 23:05, 0.17.2 → 0.18.0, runtime 1014058 tanınıyor). Global flop CLI 0.12.4 → 0.13.0 (bakiye sorgusu OK). kfa testleri 92/93. Bakiye 17,40; çarpan 100x > 53x olduğu için kanal açılmıyor.
- 21.12.2026 22:2x: Harcama durdu: zincir runtime 1014058, SDK 0.17.2 en çok 1014057 tanıyor (npm'de daha yenisi yok). kfa hata metni kriptolia linki yerine ağ/SDK sürümünü gösterir (`lib.mjs`, `sdkVersion()`); `maybe_update_kfa_sdk()`: uyumsuzlukta en çok 30 dk'da bir npm'e bakar (ağ hatasında 5 dk), yeni SDK varsa `kfa`'ya kurar ve spend'i 1 kez yeniden dener. kfa testleri 92/93 (eski hata). Sunucu yeniden başlatıldı.
- 19.12.2026 13:4x: kfa spend: `--max-tokens` (KFA_MAX_TOKENS, vars. 4096), her zaman `--prompt` (kullanıcı ya da `DEFAULT_SPEND_PROMPT`, 2000 krk sınır), bütçe = bakiye − iade rezervi (KFA_REFUND_RESERVE, en az 2.5; yetmezse ERROR log), `warn_low_compute()` aggregateGn<20000 → WARN. Yedekler `*.bak-20261219-1332`. Sahte veriyle test OK; sunucu 13:42'de /api/restart ile yeniden başlatıldı, ilk spend yeni ayarlarla başladı (bütçe 14.90, rezerv 2.5).
- 19.12.2026: Faucet deneme süresi panele eklendi ("Faucet dk", 10-600, varsayılan 240; panel_ayarlar 240 = admin.env 600 ezildi). Panel 0.1.26.
- 2026-12-18: Gereksizler Geri Dönüşüm Kutusu'na: `.env` (eski bozuk panel kodunun yazdığı), `flop_engine.py` (kullanılmıyordu, import kaldırıldı), `start_hidden.vbs` (pythonw, çalışmıyordu), `stop_agent.bat` (tepsi Durdur yerine geçti), `kfa/GUIDE.md`, `kfa/REHBER.md` (kriptolia kurulum rehberleri), `__pycache__`. Durdurma artık tepsi simgesinden. Not: soğuk açılışta (önbelleksiz import + virüs taraması) sunucu 10–30 sn geç yanıt verebilir; sonra 0,01 sn.
- 2026-12-18: `flop_tray.ps1` (başka oturumun tepsi simgesi) güncellendi: "Yeniden Başlat" önce `/api/restart` (güvenli), sunucu yanıt vermezse görev; "Durdur"/zorla başlatma kfa çalışırken onay sorar. Simge süreci yeniden açıldı.
- 2026-12-18: Bağımsızlık + panel: kriptolia oto-güncellemesi kaldırıldı (kfa yerel çatal, `kfa/CATAL.md`), `/api/control` düzeltildi → `panel_ayarlar.json`; Çarp → `--max-fee-multiplier`, Oto → otomatik harcama; `KFA_JOB_LOCK` (üst üste claim önlendi, claim retry 30 dk); yeniden başlatma: port bırak + `schtasks /run` (kfa çalışırken reddeder); /api/status `config`+`kfa_busy`. Tarayıcıda 16B/Per/Çarp/Oto/Kaydet, kfa Sürüm, Yeniden Başlat, Motor test edildi; kfa 92/93 test.
- 2026-12-18 inceleme (kod değişmedi): kfa hâlâ kriptolia'ya bağlı (`check_kfa_update`/`apply_kfa_update` 6 saatte bir kriptolia main zip'ini indirip `kfa\` üzerine yazar + npm install; kfa.mjs de kriptolia package.json'a bakar). `/api/control` BOZUK: `_v5_handle_control` `if __name__` bloğundan sonra tanımlı → NameError; ayrıca `.env`'e yazar ama `get_cfg` yalnız admin.env okur. `FEE_MULTIPLIER_LIMIT`/`AUTO_SPEND_ENABLED` Python'da kullanılmıyor. `flop_engine.py` (ENGINE) hiç çağrılmıyor. 04.12 korumaları (SDK oto-onarım, kritik hata sayacı, pystray simgesi) başka oturumca kaldırılmış; watchdog/node yolu duruyor.
- 2026-12-18: GitHub temizliği: cüzdan adresi koddan kaldırıldı (keystore'dan okunur), gereksiz dosyalar `D:\Claude\_yedek\flop-agent-20261218\`'e taşındı, geçmiş tek commit'e indirilip force push edildi (eski geçmiş: oradaki `eski-gecmis.bundle`). Taze klon taraması temiz. Sunucu yeniden başlatıldı (200).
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
