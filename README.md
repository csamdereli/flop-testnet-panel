# FLOP Testnet Otonom Panel & Faucet Yöneticisi

FLOP Network Testnet üzerinde dahili `kfa` (`kriptolia/flop-agent`) altyapısını kullanarak otomatik **faucet alma**, **429 IP engeli koruması**, **otomatik paid inference (`spend`)** ve yerel web kontrol paneli (`http://127.0.0.1:8787`) sunan hafif Python sunucusu.

## Öne Çıkan Özellikler
- **180 Dakikalık Sabırlı Faucet Döngüsü (`KFA_CLAIM_RETRY_MIN=180`):** Faucet kuyruğu dolu olduğunda dakikada 1 istekle yer açılana kadar bekler.
- **HTTP 429 Koruması:** Faucet tarafından geçici hız sınırı (`HTTP 429`) döndüğünde belirtilen bekleme süresini (`claim_cooldown_until`) kaydeder ve süre dolmadan tekrar istek atmaz.
- **Tek Süreç & Otomatik Harcama:** Bakiye `9.5 FLOP` altındaysa faucet dener, `10 FLOP` geldiğinde `kfa spend` ile otomatik inference oturumları başlatır.
- **Yerel Kontrol Paneli:** Bakiye, toplam inference sayısı, canlı loglar ve `@flop_labs` güncellemelerini tek ekranda gösterir.

## Kurulum (Windows / PowerShell)

1. **Bu repoyu klonlayın ve Python ortamını kurun:**
```powershell
git clone https://github.com/csamdereli/flop-testnet-panel.git
cd flop-testnet-panel
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

2. **Dahili `kfa` bağımlılıklarını kurun (Node.js 22+ gerekli):**
```powershell
cd kfa
npm.cmd install --ignore-scripts
cd ..
```

3. **Cüzdan & Yapılandırma:**
   - Mevcut FLOP Testnet cüzdan keystore dosyanızı `wallet-keystore.json` adıyla ana klasöre koyun. *(Not: Faucet yeni/boş cüzdanlara izin vermez; cüzdanın daha önce miner'a ödenmiş bir işlemi olmalıdır.)*
   - `admin.env.example` dosyasını `admin.env` olarak kopyalayıp `WALLET_ADDRESS` ve `FLOP_KEYSTORE_PASSWORD` alanlarını doldurun.

4. **Başlatın:**
```powershell
.\.venv\Scripts\python.exe flop_server.py
```
   Tarayıcıdan `http://127.0.0.1:8787` adresine girerek paneli açabilirsiniz.

## Güvenlik Uyarısı
`admin.env`, `wallet-keystore.json`, `did.json` ve `agent_state.json` dosyalarını **asla** paylaşmayın veya GitHub'a yüklemeyin (`.gitignore` içinde engellenmiştir).

## Geliştirici & Kaynaklar
- **Hazırlayan:** [csamdereli](https://github.com/csamdereli) · **X (Twitter):** [@csamdereli](https://x.com/csamdereli)
- **Çekirdek CLI Altyapısı:** [kriptolia/flop-agent](https://github.com/kriptolia/flop-agent)
