# flop-agent — Devir Notları

Son güncelleme: 30.12.2026 21:2x. Yeni oturum yalnız bunu okuyup devam eder. Eski ayrıntı ve tüm geçmiş: `DEVIR-ARSIV.md` (gerekmedikçe açma).

## Amaç
FLOP testnet'te **bakiye erimeden olabildiğince çok voucher** toplamak (kullanıcı, 28.12).

## Şu anki durum (30.12 21:2x)
- Gece: ilk tur 04:55'te bitti (2 oturum tamam, 1 kapanış doğrulanamadı). Bakiye 46,94 → 38,51 (brüt çıkış 8,44: miner 3,54 + ücret 3,13 + kilitli 1,77). İkinci tur (05:41, 1 oturum) 06:21'de ağ bağlantısı kopunca hata verdi; bakiye 35,63, oturumun sonucu belirsiz. Zincirdeki voucher 161,63 / 125 mint. Çarpan 100x. Motorun 06:31 faucet talebi 10:31'de hibesiz bitti (241 deneme, kapasite dolu); 12:21'de elle istenen talep 13:05'te 10 FLOP verdi → bakiye 45,63. Yeni kesinleşme olana dek yeniden isteme.
- kfa çatalı 0.1.30 (Kriptolia `1218242`, 29.12 00:30), SDK 0.19.0.
- 28.12 voucher optimizasyonu (`82ba20a`) ilk gecesini geçti: 3 oturum tamam, 1 olmadı, +1,43 voucher, brüt çıkış 11,70 (miner 5,69 + ücret 4,17 + kilitli 1,83). Önceki gece 9,72 düşüşle +0,86. Ayarlar kalsın, geri dönüş gerekmedi.

## Yarım iş ve sıradaki adım
1. 29.12 gece raporu Telegram'a yazıldı. Kalan kontroller (sonraki geceler):
   - 24 turlu oturumda voucher ~0,69-0,70 çıktı (34-35 M G_n). Miner yavaşlarsa erken kapanıyor (2 tur, 0,04 voucher için 1,83 FLOP); tekrarlarsa incele.
   - "Geç onaylanan kanal bulundu ✓" logu 29.12 gecesi yok; başarısız 1 oturumun nedeni bilinmiyor, kurtarma kodu hâlâ doğrulanmadı.
   - Faucet talebi harcamadan sonra 03:21'de başladı, 07:22'de 240 denemede hibesiz bitti (kapasite dolu); motorun 07:37 talebi de 11:38'de 244 denemede aynı nedenle bitti; 12:2x'te elle istenen üçüncüsü 13:06'da EPERM ile kesildi (45. deneme); 15:21'de elle istenen dördüncüsü 18:21'de 11 FLOP verdi (beklenti ~11,4; 10'dan büyük ilk hibe). Bu madde kapandı.
   - Hibelerle birlikte bakiye 47,64'ün altına kalıcı iniyor mu. Yorumlarken brüt çıkışı ve hibeyi ayrı yaz.
2. Kötüyse geri dönüş: `panel_ayarlar.json` içinde `KFA_TURNS=12`, `KFA_MAX_PER_SESSION=1`.
3. Açık sorular: 28.12 05:51 turunu watchdog 6360 sn'de kapattı (2. oturum 11 turu bitirmişti; zaman sınırı artık daha uzun). Zincir o tur için +2 mint gösteriyor, panel 1 sayıyor: panelin "closed" saydığı oturum ödenmiş olabilir.
4. 12 eski kanalda ~12,34 FLOP kilitli (kfa logu, 29.12 21:35). 100x'te iade ücreti (~1,39) tutardan yüksek olduğu için kfa iade etmiyor; çarpan düşünce geri alınır. "Sonraki tur geri alır" deme.
5. Kriptolia 0.1.29 28.12 15:33'te kuruldu (kullanıcı onayı), **gerçek oturumla henüz denenmedi**; 29.12 gecesi ilk deneme. Yenilikler: işlem ömrü 32 blok, upstream'in kendi geç-onay takibi (bizimki `localPatientSubmitter` adıyla iç katman), dolu görünen miner'lar da aday, `--long-window` (kullanılmıyor). 29.12 00:30'da üstüne 0.1.30 kuruldu (yalnız `claim`: 502 veren ölü talep 30 dk yerine 5 dk'da bırakılır). Sorun çıkarsa: önce 0.1.30, sonra 0.1.29 commit'ini `git revert` et, kfa içinde `npm install --ignore-scripts`, `POST /api/restart`.

## Ayarlar ve sınırlar (`panel_ayarlar.json`, gitignore; değişince yeniden başlatma gerekmez)
| Anahtar | Değer | Anlamı |
|---|---|---|
| AUTO_SPEND_ENABLED | 0 | sürekli otomatik harcama kapalı |
| NIGHT_SPEND_ENABLED / HOURS | 1 / 1-6 | gece harcaması |
| CHEAP_FEE_MULT | 50 | çarpan ≤50x ise gündüz de harcar |
| NIGHT_LOSS_LIMIT | 14 | günün ilk denemesindeki bakiyeden en çok bu kadar düşer |
| KFA_REFUND_RESERVE | 8 | bakiyede hep kalan rezerv |
| FEE_MULTIPLIER_LIMIT | 100 | bunun üstünde kanal açılmaz |
| KFA_TURNS / KFA_MAX_PER_SESSION | 24 / 2 | oturum başı tur / en çok ödeme |
| KFA_MAX_SESSIONS / KFA_PARALLEL | 4 / 2 | turda oturum / aynı anda |
| KFA_FEE_WORST | 2.4 | oturum başı en kötü ağ ücreti hesabı |
| KFA_MODEL | qwen/qwen3-14b | 8b pahalı, 32b'de uygun miner yok |

- Bu değerlerle gece ilk turda en çok 3 oturum açılır, pay kalırsa 4. de açılır. Sınır bakiyeye bakar: gece hibe gelirse brüt harcama 14'ü aşabilir.
- `NIGHT_LOSS_LIMIT=14` kullanıcı onaylı (27.12). 28.12'de 8'e inme önerisi geri alındı.

## Kullanıcı kararları ve ayrıca onay isteyenler
- Verilmiş yetki: gece harcaması (yukarıdaki sınırlarla), faucet istemek, Kriptolia güncellemesini birleştirmek, sunucuyu yeniden başlatmak, yerel commit. Kullanıcı 23.12'de ayar ve takip kararlarını Claude'a bıraktı; koşullar: rezerv ≥8, Çarp ≤100.
- Kullanıcının verdiği sınırlar bunlar; aşmak için onu ayrıca sor: rezervi 8'in altına indirmek, Çarp'ı 100'ün üstüne çıkarmak, gece zarar sınırını 14'ün üstüne çıkarmak.
- `AUTO_SPEND_ENABLED`: kullanıcı 22.12'de harcamayı kapattırdı, yerine gece modunu istedi. Gündüz için sözü "50x altında başlasın"; 26.12'deki tek elle gündüz denemesi onun isteğiyleydi.
- GitHub'a push bu dönemde yapılmadı ve istenmedi (uzak depo: csamdereli/flop-testnet-panel).
- Önemli olayı ve değişikliği Telegram'a yaz; kullanıcı Merkez üzerinden "Flop rapor" isteyebilir.
- Dil Türkçe, cevap kısa. Projeyi baştan tarama.

## GİZLİ — açma, okuma, yazdırma
`admin.env`, `wallet-keystore*.json`, `identity.pem`, `csamdereli.json`, `did.txt`, `nonce.txt`, `chrome_x_profile\`. `kfa_state\` içeriğini dışarı paylaşma. Notlara anahtar, parola, DID, cüzdan adresi yazma.

## Arka planda çalışanlar (hiçbiri Claude oturumuna bağlı değil)
- **Panel + motor (harcamayı yapan budur):** `.venv\Scripts\python.exe flop_server.py`, PID 12220 (başlatıcı) ve 21224 (8787'yi dinleyen); yeniden başlatınca PID değişir. Zamanlanmış görev "FLOP Agent Server" oturum açılışında başlatır; "FLOP Panel Ac" paneli açar.
  Elle başlat: `Start-ScheduledTask 'FLOP Agent Server'`. Durdur: tepsi simgesi → "Sunucuyu Durdur". Yeniden başlat: `POST /api/restart` (kfa meşgulken reddeder).
- **"FLOP gözetim (süresiz)"** (Claude zamanlanmış görevi, id `flop-3gun-gozetim`): 3 saatte bir, xx:17 civarı kendi oturumunda çalışır. Kontrol eder, gerekirse faucet ister, Kriptolia'yı birleştirir, "Geçmiş"e satır ekleyip commit eder. Elle harcama başlatmaz. Metni: `C:\Users\csamdereli\.claude\scheduled-tasks\flop-3gun-gozetim\SKILL.md`.
- 29.12 06:33 hatırlatması çalıştı, rapor yazıldı. Claude oturumuna bağlı başka zamanlayıcı yok.
- Çakışma olmasın: elle harcama ya da faucet öncesi `/api/status` → `kfa_busy` false olmalı. kfa'yı panel dışından aynı anda çalıştırma.

## Dosyalar
- `flop_server.py`: panel, motor (`kfa_job`), `run_flop_inference`, `claim_if_due`, `periodic_faucet_try`, `refresh_chain_vouchers` (flopscan), X okuyucu (@flop_labs + @KriptoliaTR; yeni Kriptolia gönderisi Telegram'a gider), `check_upstream_kfa`.
- `kfa/`: Kriptolia çatalı. Yerel farklar `kfa/CATAL.md`, taban commit `kfa/KFA_COMMIT.txt`. Birleştirmede korunacak: `lateSendResult` / `localPatientSubmitter` (bizim) / `LATE_OPEN_*` ve `test/late-open.test.mjs`, `sdkVersion()`, `KFA_UPDATE_CHECK`, `sizeLongSession` içindeki `blockSeconds` varsayılanı.
- `kfa/fee_multiplier.mjs`: çarpan ve kanal ücreti. `README.md`: ayrıntılı açıklama.

## Komutlar
- Durum: `Invoke-RestMethod http://127.0.0.1:8787/api/status` (`state.last_balance`/1e18, `state.fee_multiplier`, `state.voucher_chain_flop`, `kfa_busy`, `state.logs`: en yeni üstte, 100 satır).
- Faucet: `POST /api/faucet`. Elle harcama: `POST /api/inference` gövde `{"sessions":N}` — gece zarar sınırına bakmaz, yalnız rezerve uyar.
- Miner listesi (para harcamaz, 2–6 dk): `cd kfa`, `KFA_HOME=...\kfa_state`, `node kfa.mjs miners --model qwen/qwen3-14b --turns 24 --max-per-session 2`.
- Test: `node --test --test-reporter=tap test/` (kfa içinde, birkaç dk; arka planda çalıştır). Derleme: `.venv\Scripts\python.exe -m py_compile flop_server.py`.
- Telegram: `cd D:\Claude\Youtube\tg_onay`, `python tg_onay.py mesaj --metin "..."`.
- Merkez: `local_92bf88ca-3940-417e-89e1-c3b5c7f66bdc`; yalnız önemli olay, tek satır.

## Kurallar (ağ)
- Voucher = işlenen G_n × 0,00000002, en çok ödenen kadar. Ağ ücreti oturum başına sabit (100x'te açılış ~0,94 + bahşiş 0,1), o yüzden uzun oturum verimli. `--prompt` verme: ölçüm tablosunu kapatır, G_n düşer.
- Hibe: son hibeden beri ödenenin 2 katı, en az 10; arada ≥0,425 FLOP kesinleşmiş ödeme gerekir; cüzdan başına günde 100 FLOP, IP başına 24 saatte 3 hibe (Kriptolia rehberi). Talep saatlerce sırada kalabilir.

## Bilinen hatalar
- `last_faucet_ts` bazı hibelerde güncellenmiyor: `request_testnet_faucet` yalnız "Faucet kabul etti" metnini arıyor, sıradan gelen hibede kfa "Hibe cüzdana geldi" yazıyor (30.12 13:05; alan 29.12 18:21'de kaldı, bildirim de gitmedi). Son hibeyi logdan ve bu nottan doğrula. Düzeltilmedi.
- Kanal onayı 120 sn'yi geçince SDK vazgeçiyordu: 25–28.12 arasındaki 8 başarısız oturumun tamamı. Kurtarma kodu eklendi, canlı oturumda doğrulanmadı.
- `kfa claim` bazen EPERM ile kesiliyor (journal .tmp → .json, dosya kilidi). Motor yeniden dener ama hemen değil: 29.12 13:06 kesintisinden sonra 15:21'e kadar denememişti, gözetim elle istedi.
- X okuma ara sıra zaman aşımına uğruyor; zararsız.
- kfa testinde bilinen iki hata: "spend: pays the best miner until the budget is used" ve "skip: the kept list is shown..." (0.1.29; Windows dosya izni, saf upstream'de de var).

## Geçmiş
- 30.12.2026 21:2x: Gözetim. Bakiye 45,63, çarpan 100x. Zincir voucher 161,63 / 125 mint, 120 settled (~72,9, 24 saatte 2); yeni oturum yok. Faucet istenmedi (13:05 hibesinden sonra kesinleşme yok); motorun 18:29 periyodik denemesi 32 denemede kapasite dolu, ödeme yok. kfa 0.1.30 = upstream; SDK kurulu 0.19.0, npm 0.19.1. Son 3 saatte WARN/ERROR yok. Yeni FLOP duyurusu yok; issue 1884/1338'de 14:00'ten beri yeni yorum yok.
- 30.12.2026 18:2x: Gözetim. Bakiye 45,63, çarpan 100x. Zincir voucher 161,63 / 125 mint, 120 settled (~72,9, 24 saatte 2); yeni oturum yok. Faucet istenmedi (13:05 hibesinden sonra kesinleşme yok). kfa 0.1.30 = upstream; SDK kurulu 0.19.0, npm 0.19.1. Son 3 saatte tek WARN: 17:39 X okuma zaman aşımı (@KriptoliaTR), 18:12'de düzeldi; 18:12 okuması 4 gönderi getirdi, panel listesinde @flop_labs gönderisi yok. Yeni FLOP duyurusu görülmedi; issue 1884/1338'de 14:30'dan beri yorum yok.
- 30.12.2026 15:2x: Gözetim. Faucet 13:05'te 10 FLOP verdi (12:21 talebi) → bakiye 45,63, çarpan 100x. Zincir voucher 161,63, 120 settled (~72,9, 24 saatte 2); yeni oturum yok. Yeni faucet istenmedi (hibeden sonra kesinleşme yok). kfa 0.1.30 = upstream; SDK kurulu 0.19.0, npm 0.19.1. Son 3 saatte WARN/ERROR yok. Yeni FLOP duyurusu yok (panelin AI özeti bozuk, düşünme metni gösteriyor); issue 1884/1338'de yalnız miner yorumları. Bulgu: `last_faucet_ts` güncellenmedi (Bilinen hatalar).
- 30.12.2026 12:2x: Gözetim. Bakiye 35,63, çarpan 100x. Zincir voucher 161,63 / 125 mint, 120 settled (~72,9, 24 saatte 2); yeni oturum yok. 06:31 faucet talebi 10:31'de hibesiz bitti (241 deneme, kapasite dolu, ödeme yok); 12:21'de elle yeniden istendi, not yazılırken sürüyordu. kfa 0.1.30 = upstream, SDK 0.19.1 son sürüm. Son 3 saatte WARN: 09:43 ve 10:19 X okuma zaman aşımı, 10:52'de düzeldi. Issue 1884'te yalnız miner yorumları, 1338'de yeni yorum yok. Yeni FLOP duyurusu yok.
- 30.12.2026 09:2x: Gözetim. Bakiye 35,63 (gece başından brüt düşüş 11,31 < sınır 14), çarpan 100x. Zincir voucher 161,63 / 125 mint, 120 settled (~72,9, 24 saatte 2); 06:2x'ten beri yeni kesinleşme yok, 05:41 turu zincirde ek mint göstermiyor. Motorun 06:31 faucet talebi sürüyor (süreç canlı, kfa_busy), yenisi istenmedi; sonuç sonraki gözetimde. kfa 0.1.30 = upstream, SDK 0.19.1 son sürüm. Son 3 saatte WARN: 06:21 FLOP ağ bağlantısı koptu (spend), 09:07 X okuma zaman aşımı. Yeni FLOP duyurusu yok; issue 1884/1338'de birer yeni miner ilanı.
- 30.12.2026 08:0x: Gece sonucu okundu. Bakiye 46,94 → 35,63 (brüt 11,31), +1,38 voucher; 2 tamam, 1 kapanış doğrulanamadı (1,77 kilitli). 05:41 turu 06:21'de FLOP ağ bağlantısı kopunca hata verdi, bakiye 2,88 düştü, sonucu belirsiz. 06:31'de motor faucet istedi, sürüyor (beklenti en az 10).
- 30.12.2026 06:2x: Gözetim. Bakiye 38,51 (gece başı 46,94; düşüş 8,44 < sınır 14; süren turun çıkışı henüz yansımamış olabilir), çarpan 100x. Gece ilk turu 04:55'te bitti: 2 tamam, 1 oturumun kapanışı doğrulanamadı (24 tur işlendi, kapanış isteği zaman aşımı; 1,77 FLOP kilitli). Zincir voucher 161,63 / 125 mint (gece başından +1,38), 120 settled (~72,9, 24 saatte 2). Motorun 05:11 periyodik faucet denemesi 29 denemede kapasite dolu, ödeme yok. 05:41'de ikinci gece turu başladı (1 oturum), kfa_busy olduğu için faucet elle istenmedi; bitince sonraki gözetim istesin. kfa 0.1.30 = upstream, SDK 0.19.1 son sürüm. Son 3 saatte WARN: 04:54-04:55 X okuma zaman aşımı (iki hesap), 05:26'da düzeldi. Yeni FLOP duyurusu yok; issue 1884/1338'de yalnız miner yorumları.
- 30.12.2026 03:2x: Gözetim. Gece harcaması 01:14'te başladı (bütçe 6, 3 oturum), 03:21'de sürüyordu (süreç canlı, durum dosyaları yazılıyor). Panel bakiyesi gece başı değeri 46,94, çarpan 100x. 1 yeni oturum kesinleşti: zincir voucher 160,94 / 124 mint (+0,69), 119 settled (~72,3, 24 saatte 1). Faucet hakkı doğmuş görünüyor ama kfa_busy olduğu için istenmedi; harcama bitince motor istemezse sonraki gözetim ister. kfa 0.1.30 = upstream. Son 3 saatte tek WARN: 02:15 X okuma zaman aşımı. Yeni FLOP duyurusu yok; issue 1884 kapalı görünüyor, 1884/1338'de okunan son yorumlar miner/istemci yazışması.
- 30.12.2026 00:2x: Gözetim. Bakiye 46,94, çarpan 100x. Zincir voucher 160,25 / 123 mint, 118 settled (~71,7, 24 saatte 3); yeni oturum yok. Faucet istenmedi (18:21 hibesinden sonra kesinleşme yok); motorun 21:31 periyodik denemesi aynı nedenle reddedildi. kfa 0.1.30 = upstream. Son 3 saatte tek WARN: 22:01 X okuma zaman aşımı. FLOP cli 0.15.0 çıktı (29.12, model kaydı komutları); SDK 0.19.1 son sürüm, kfa 0.19.0'da. Issue 1884/1338'de yalnız miner yorumları.
- 30.12.2026 00:2x: Kriptolia'nın miner rehberi (29.12 22:50) incelendi: kiralık RTX A6000 ~12,4 dolar/gün, kazanç açıklanmıyor. Kullanıcı para vermeyecek, "bizim kartla olursa yapalım" dedi. Yerel RTX 5070 Ti 16 GB: 8B (23.774 MiB) ve 4B sığmaz, yalnız Qwen3-1.7B sığar (flop-labs/network 2164, yerel test; ağda iş aldığına dair kayıt yok). Ölçüm alt sınırı 16.000 MiB, kart 16.303. Hazır kurulum NVIDIA'da 8B kurar, 1.7B elle kurulum ister. Engel: kart sürekli miner'da kalmalı, YouTube işleriyle çakışır. Kullanıcı kararı (30.12): şimdilik kurulmayacak; YouTube GPU işlerine ara verilirse yeniden bakılır. Miner kurulursa agent kendi miner'ına ödeme yapmamalı (`kfa.mjs skip --add`).
- 29.12.2026 21:2x: Gözetim. Faucet 11 FLOP verdi (15:21 talebi, 172+ deneme, 18:21 logu) → bakiye 46,94, çarpan 100x. Zincir voucher 160,25 / 123 mint, 118 settled (~71,7, 24 saatte 3); yeni oturum yok. Yeni faucet istenmedi (hibeden sonra kesinleşme yok). Son 3 saatte WARN/ERROR yok. kfa 0.1.30 = upstream. Yeni FLOP duyurusu yok; issue 1884/1338'de yalnız miner yorumları.
- 29.12.2026 18:2x: Gözetim. Bakiye 35,94, çarpan 100x. Zincir voucher 160,25 / 123 mint, 118 settled (~71,7, 24 saatte 3); yeni oturum yok. 15:21'de başlayan faucet talebi hâlâ sürüyor (süreç canlı, kfa_busy), yenisi istenmedi; sonuç sonraki gözetimde. kfa 0.1.30 = upstream. Son 3 saatte WARN: 15:42 X okuma zaman aşımı (iki hesap), 15:43'te düzeldi. Yeni FLOP duyurusu yok; SDK 0.19.1 son sürüm.
- 29.12.2026 16:1x: Kriptolia'nın 28.12 22:48 gönderisi (0.1.30 duyurusu) incelendi; sürüm zaten kurulu. `--long-window` (tek kanala 25-40 tur, 3 saate kadar; onların hesabı aynı FLOP'a %27-38 fazla voucher) bizde kapalı, kendi verimiyle denenmedi. Faucet hâlâ hibe vermedi: 11:38'de 244 deneme boş bitti, 13:06'da talep EPERM ile kesildi, 15:21'de yenisi başladı (en çok 240 dk).
- 29.12.2026 15:2x: Gözetim. Bakiye 35,94, çarpan 100x. Zincir voucher 160,25 / 123 mint, 118 settled (~71,7, 24 saatte 3); yeni oturum yok. 12:2x faucet talebi 13:06'da EPERM (journal dosya kilidi) ile kesildi, 45 deneme, hibe yok; 15:2x'te elle yeniden istendi, not yazılırken sürüyordu. kfa 0.1.30 = upstream. Son 3 saatte WARN: EPERM ve 13:05 X okuma zaman aşımı (iki hesap). FLOP duyurusu (@flop_labs, 29.12): pazartesi günlük iş rekoru, oturum kapatma isteklerinin %98'inden fazlası geçiyor (gönderinin panelde yalnız başı okunuyor). Çarpan düzeltmesi haberi yok; SDK 0.19.1 son sürüm.
- 29.12.2026 12:2x: Gözetim. Bakiye 35,94, çarpan 100x. Zincir voucher 160,25 / 123 mint, 118 settled (~71,7, 24 saatte 3); yeni oturum yok. 07:37 faucet talebi 11:38'de hibesiz bitti (244 deneme, kapasite dolu, ödeme yok); 12:2x'te elle yeniden istendi, not yazılırken sürüyordu. kfa 0.1.30 = upstream. Son 3 saatte tek WARN: 12:00 X okuma zaman aşımı. Yeni FLOP duyurusu yok; SDK 0.19.1 son sürüm.
- 29.12.2026 09:2x: Gözetim. Bakiye 35,94, çarpan 99,96x. Zincir voucher 160,25 / 123 mint, 118 settled (~71,7, 24 saatte 3); yeni oturum yok. 03:21 faucet talebi 07:22'de hibesiz bitti (240 deneme, kapasite dolu, ödeme yok); motor 07:37'de kendisi yeniden istedi, hâlâ sürüyor (kfa_busy), elle istenmedi. Son hibe 28.12 12:14. kfa 0.1.30 = upstream. Son 3 saatte WARN/ERROR yok. Yeni FLOP duyurusu yok; SDK 0.19.1 son sürüm.
- 29.12.2026 06:3x: Gece raporu okundu, Telegram'a yazıldı. Ayar değişmedi.
- 29.12.2026 06:2x: Gözetim. Bakiye 35,94, çarpan 99,96x. Zincir voucher 160,25 / 123 mint, 118 settled (~71,7, 24 saatte 3). 03:2x'ten beri yeni oturum yok. 03:21'de başlayan faucet talebi hâlâ sürüyor (en çok 240 dk, ~07:21'de biter); kfa_busy olduğu için yenisi istenmedi, sonuç sonraki gözetimde. kfa 0.1.30 = upstream. Son 3 saatte WARN/ERROR yok. FLOP duyurusu (@flop_labs, 28.12 18:59): yüksek ücret çarpanı henüz düzeltilmedi, üzerinde çalışıyorlar; aktif miner'ların son 3 günlük ağ ücreti iade edildi (yalnız miner'lar, bizi kapsamıyor). SDK 0.19.1 son sürüm.
- 29.12.2026 03:2x: Gözetim. Bakiye 35,94 (gece başı 47,64; düşüş 11,70 < sınır 14), çarpan 99,96x. Yeni ayarların (24 tur) ve 0.1.30'un ilk gecesi: 01:02 turu 2 tamam + 1 olmadı (1,83 FLOP kilitli), 02:09 turu 1 tamam. 3 oturumda miner'a 5,69, ağ ücreti ~4,17, voucher ≈1,43 (24 turlu iki oturum 0,70 / 0,69; miner yavaşladığı için 2 turda kapanan 0,04). Panelin son 100 log satırında "Geç onaylanan kanal" yok; başarısızlığın nedeni bakılmadı. Zincir voucher 159,56 / 122 mint, 118 settled (~71,7, 24 saatte 4). Faucet 03:22'de elle istendi, not yazılırken sürüyordu (sonuç sonraki gözetimde). kfa 0.1.30 = upstream. SDK 0.19.1 hâlâ son sürüm, yeni FLOP duyurusu yok. WARN: 02:04 X zaman aşımı, 00:30 yeniden başlatma.
- 29.12.2026 00:3x: Gözetim. Bakiye 47,64, çarpan 100x. Zincir voucher 158,82 / 120 mint, 115 settled (~69,8, 24 saatte 2). Kriptolia 0.1.30 (1218242) birleştirildi; test (scratchpad kopyasında) 292/294, kalan 2 hata bilinenler; sunucu 00:30'da yeniden başladı, sürüm doğrulandı. Faucet istenmedi (12:14 hibesinden sonra kesinleşme yok). FLOP SDK 0.19.1 çıktı (28.12; uyumluluk zorunluluğu yazmıyor), Kriptolia 0.19.0'a sabit olduğu için geçilmedi. Son 3 saatte WARN: 21:37 X okuma zaman aşımı.
- 28.12.2026 21:2x: Gözetim. Bakiye 47,64, çarpan 100x. Zincir voucher 158,82 / 120 mint, 115 settled (~69,8, 24 saatte 2). Bilgisayar 19:59'da yeniden başladı, panel 20:00'de kendiliğinden açıldı. Faucet istenmedi (12:14 hibesinden sonra kesinleşme yok). kfa 0.1.29 (083dfc8) = upstream, SDK 0.19.0 = npm. Son 3 saatte tek WARN: 21:04 X okuma zaman aşımı. Yeni FLOP duyurusu yok (son sürüm 25.12 cli 0.14.0). Bu makinede `gh` yok; issue'lar GitHub API'den okundu.
- 28.12.2026 18:2x: Gözetim. Bakiye 47,64, çarpan 100x. Zincir voucher 158,82 / 120 mint, 115 settled (~69,8, 24 saatte 2). Faucet istenmedi (12:14 hibesinden sonra kesinleşme yok). kfa 0.1.29 (083dfc8) = upstream, SDK 0.19.0 = npm. Son 3 saatte tek WARN: 17:45 X okuma zaman aşımı. Yeni FLOP duyurusu yok. state.upstream_new_sha hâlâ 083dfc8 gösteriyor ama kurulu sürüm bu; yeniden birleştirme gerekmez.
- 28.12.2026 15:3x: Kullanıcı "Kur" dedi: Kriptolia 0.1.29 (`083dfc8`) + SDK 0.19.0 kuruldu, sunucu 15:33'te yeni sürümle başladı. Tam test aynı kodla 292/294, kurulumdan sonra küçük test dosyaları tekrar geçti.
- 28.12.2026 15:3x: Gözetim. Bakiye 47,64, çarpan 100x. Zincir voucher 158,82 / 120 mint, 115 settled (~69,8, 24 saatte 2). Kriptolia 0.1.29 birleştirildi, testte yeni hata çıktı (skip, Windows dosya izni), kural gereği geri alındı; yama `bekleyen/` içinde (Açık iş 5). kfa 0.1.28 / SDK 0.18.0 yerinde. Elle faucet istenmedi (12:14 hibesinden sonra kesinleşme yok). Motorun 15:29 periyodik faucet denemesi geri alma sırasında çalıştı ve sonuç loglamadan bitti (kfa dosyaları o an değişiyordu, kesilmiş olabilir; hak yoktu). WARN: X okuma zaman aşımları, 15:27'de düzeldi. FLOP duyurusu yeni yok (son: 25.12 cli 0.14.0). Panelin X özeti Türkçe özet yerine modelin düşünme metnini gösteriyor.
- 28.12.2026: VOUCHER OPTİMİZASYONU (kullanıcı: amaç bakiye erimeden en çok voucher). (1) 25-28.12 arası başarısız 8 oturumun hepsi SDK'nın 120 sn onay beklemesinden; kfa.mjs'e `lateSendResult` + `patientSubmitter` eklendi: geç onaylanan açılış zincirde aranır, oturum aynı kanalla sürer (yeniden imza/ödeme yo
- 28.12.2026 12:4x: DÜZELTME: 27.12 15:5x notundaki "faucet hariç net ~-7,1" yanlış. Doğrusu: gece brüt çıkış ~19,0 FLOP, gece içi 10 hibe ile bakiye -9,0 (8 ölçütü tutmadı). Kilitli kanallar 100x çarpanda iade EDİLMİYOR (kfa: iade ücreti ~1,39 > kilitli ~0,95; çarpan düşene kadar bekler). 26.12 öğleden 
- 28.12.2026 12:2x: Gözetim. Faucet 10 FLOP verdi (09:2x talebi, 165+ deneme, 12:14 logu) → bakiye 47,64, çarpan 100x. Zincir voucher 158,82 / 120 mint, 115 settled (~69,8, 24 saatte 2). Yeni faucet istenmedi (hibeden sonra kesinleşme yok). Son 3 saatte WARN/ERROR ve oturum yok. kfa güncel (fab7ab8), SDK 0.18.0 (npm 0.19.0
- 28.12.2026 09:2x: Gözetim. Bakiye 37,64 (gece başı 47,36; kayıp 9,72 < sınır 14), çarpan 100x. Zincir voucher 158,82 / 120 mint, 115 settled (~69,8, 24 saatte 2). 05:51 gece spend: 1 oturum kesinleşti (06:00), 1 kanal ödemesiz kapandı; süreç takıldı, 07:37de watchdog kapattı (6360 sn, WARN; tekrar ederse incele)
- 28.12.2026 06:2x: Gözetim. Bakiye 41,39 (gece başı 47,36; kayıp 5,97 < sınır 14), çarpan 100x. Zincir voucher 158,25 / 118 mint, 114 settled (~69,5, 24 saatte 1). 01:42 faucet talebi 05:44te sırada bitti (234 deneme, hibe yok; son 11 dk HTTP 502). 05:51de gece spend başladı (2 oturum), 06:21de sürüyordu (kfa_busy) 
- 28.12.2026 03:2x: Gözetim. Bakiye 41,39 (gece başı 47,36; kayıp 5,97 < sınır 14), çarpan 100x. Gece harcaması 01:13-01:42: 1 tamam (10 tur, voucher ≈0,288), 2 olmadı (onay geç geldi, 1,89 FLOP kanalda kilitli, iade bekler), ücret ~3,13. Zincir voucher 158,25 / 118 mint, 114 settled (~69,5, 24 saatte 2). Motor 01:4
- 28.12.2026 00:2x: Gözetim. Bakiye 47,36, çarpan 100x. Zincir voucher 157,96, 113 settled (~69,2, 24 saatte 5). Faucet istenmedi (10:12 hibesinden sonra kesinleşme yok); motorun 21:37 periyodik denemesi 30 denemede kapasite dolu, ödeme yok. Son 3 saatte WARN/ERROR yok. kfa güncel (fab7ab8), SDK 0.18.0 (npm 0.19.0, uyumsuzl
