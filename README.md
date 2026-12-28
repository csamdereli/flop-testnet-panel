# FLOP Agent Kontrol Paneli

FLOP testnet için yerel ajan + web paneli (`http://127.0.0.1:8787`). Windows'ta zamanlanmış görevle açılır.

## Bileşenler
- `flop_server.py` — panel, otonom motor (15 dk döngü), faucet + harcama yönetimi.
- `kfa/` — harcama/faucet motoru. MIT lisanslı kriptolia/flop-agent 0.1.22 tabanlı **projenin kendi çatalı**
  (bkz. `kfa/CATAL.md`). Dışarıdan indirme/güncelleme yapılmaz.
- `flop_tray.ps1` — saat yanı simgesi (paneli aç, başlat, yeniden başlat, durdur).
- `start_server_task.vbs`, `open_panel.vbs` — "FLOP Agent Server" / "FLOP Panel Ac" görevleri.

## Panel ayarları (Gösterge & Kontrol)
Butonlar `panel_ayarlar.json`'a yazar (gizli değil, repoda yok), `admin.env`'in önüne geçer ve bir sonraki
kfa çalıştırmasında uygulanır:
- **8B / 16B / 32B** — model (`qwen3-8b`, `qwen3-14b`, `qwen3-32b-fp8`).
- **Per / Max** — oturum başı FLOP (0.1–10; Max ≥ Per).
- **Çarp** — ücret çarpanı sınırı (1–100). kfa `--max-fee-multiplier` ile bunun üstünde kanal açmaz.
- **Oto** — otomatik harcama. Kapalıyken motor yalnız faucet ister, harcamayı elle "Harcama" başlatır.

Panelde düğmesi olmayan, `panel_ayarlar.json`'a elle yazılabilen anahtarlar:
- `KFA_MAX_TOKENS` — kfa `--max-tokens` (varsayılan 4096; 64–8192). 4096 üstü yavaş miner'da zaman aşımı riski taşır.
- `KFA_REFUND_RESERVE` — harcama bütçesinin dışında tutulan iade rezervi (FLOP, en az 2.5).

## Harcama (kfa spend)
- Bütçe = bakiye − iade rezervi (≥ 2.5 FLOP). Bütçe bir oturuma yetmezse harcama başlatılmaz, log'a ERROR düşer.
- Prompt verilmezse uzun, teknik bir varsayılan prompt (`DEFAULT_SPEND_PROMPT`) gönderilir; verilirse o kullanılır.
  Not: `--prompt` verildiğinde kfa kendi ölçüm tablosunu göndermez.
- FLOP ağı yeni runtime'a geçip kurulu SDK onu tanımazsa, panel en çok 30 dk'da bir npm'de daha yeni
  `@flop-labs/sdk` arar; bulursa `kfa`'ya kurar ve harcamayı bir kez yeniden dener.
- Kesinleşen bir oturumda `aggregateGn < 20000` görülürse (kfa çıktısı ya da `kfa_state/journal-*.json`) log'a WARN düşer.

## Kurulum
```
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
cd kfa && npm ci --ignore-scripts
```
Gizli ayarlar `admin.env` içinde (repoda yok).

## Anlık ücret çarpanı

Panelin "Kalan Bakiye" kartında zincirin anlık ücret çarpanı görünür (`kfa/fee_multiplier.mjs`, 15 dakikada bir). Çarpan "Çarp" sınırının üstündeyse kırmızı yazılır; o durumda kfa kanal açmaz.

## Zincirdeki toplam voucher

Panel cüzdanın zincirdeki voucher toplamını testnet.flopscan.io hesap API'sinden (`/api/accounts/<cüzdan>/vouchers`, `streams[].totalUnits / 1e18`) en çok 15 dakikada bir okur ve "Toplam Voucher (Zincir)" kartında gösterir; altındaki "Tahmini" satırı panelin kendi kaba hesabıdır.

## X takibi

Panel 30 dakikada bir `X_TARGET_USERNAME` (@flop_labs) ve `X_EXTRA_USERNAMES` (varsayılan KriptoliaTR, virgülle çoğaltılır) hesaplarını aynı gizli Chrome oturumunda okur. Ek hesaplarda son 24 saatin yeni gönderisi WARN log, Windows bildirimi ve Telegram mesajı olarak düşer.

## Paralel oturum (kfa 0.1.28)

`KFA_MAX_SESSIONS` turdaki oturum sayısı, `KFA_PARALLEL` aynı anda kaç tanesinin çalışacağıdır (`--parallel`, yalnız çok turda). Gece zarar sınırı, kalan paya göre turdaki oturum sayısını kısar (oturum başı en kötü `KFA_MAX_PER_SESSION + KFA_FEE_WORST`). Elle harcamada `POST /api/inference {"sessions": N}` ile üst sınır verilebilir.

## Geç onaylanan kanal

SDK kanal açılışının onayını 120 sn bekler. Çatalımız süre dolunca aynı işlemi kesinleşen bloklarda arar (en çok 8 dk) ve bulursa oturumu o kanalla sürdürür; hiçbir şey yeniden imzalanmaz ya da gönderilmez. Kesinleşmiş oturumdan sonraki faucet talebi gece harcama payı bitince ya da pencere kapanınca gönderilir.

## Gece modu

`panel_ayarlar.json`: `NIGHT_SPEND_ENABLED=1` ve `AUTO_SPEND_ENABLED=0` iken motor yalnız `NIGHT_SPEND_HOURS` (varsayılan `1-6`) saatlerinde ya da çarpan `CHEAP_FEE_MULT` (varsayılan 20x) altına inince harcar. Kesinleşmiş oturumdan sonra faucet kendiliğinden istenir. Rezerv ve ücret koruması aynen geçerlidir.

## Çok turlu oturum (kfa 0.1.24)

`KFA_TURNS` (varsayılan 5): her kanalda kfa ~33k tokenlık ölçüm tablosunu gönderip art arda soru sorar; voucher G_n'ye göre yazıldığı için FLOP başına voucher katlanır. Panel varsayılan prompt göndermez (prompt tabloyu kapatır). `KFA_TURNS=1` eski tek soru davranışıdır; `KFA_MAX_TOKENS` yalnız o durumda gider.
