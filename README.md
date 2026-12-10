# FLOP Testnet Otonom Panel & Faucet Y?neticisi

FLOP Network Testnet ?zerinde dahili `kfa` (`kriptolia/flop-agent`) altyap?s?n? kullanarak otomatik **faucet alma**, **429 IP engeli korumas?**, **otomatik paid inference (`spend`)** ve yerel web kontrol paneli (`http://127.0.0.1:8787`) sunan hafif Python sunucusu.

## ?ne ??kan ?zellikler
- **180 Dakikal?k Sab?rl? Faucet D?ng?s? (`KFA_CLAIM_RETRY_MIN=180`):** Faucet kuyru?u dolu oldu?unda dakikada 1 istekle yer a??lana kadar bekler.
- **HTTP 429 Korumas?:** Faucet taraf?ndan ge?ici h?z s?n?r? (`HTTP 429`) d?nd???nde belirtilen bekleme s?resini (`claim_cooldown_until`) kaydeder ve s?re dolmadan tekrar istek atmaz.
- **Tek S?re? & Otomatik Harcama:** Bakiye `9.5 FLOP` alt?ndaysa faucet dener, `10 FLOP` geldi?inde `kfa spend` ile otomatik inference oturumlar? ba?lat?r.
- **Yerel Kontrol Paneli:** Bakiye, toplam inference say?s?, canl? loglar ve `@flop_labs` g?ncellemelerini tek ekranda g?sterir.

## Kurulum (Windows / PowerShell)

1. **Bu repoyu klonlay?n ve Python ortam?n? kurun:**
```powershell
git clone https://github.com/csamdereli/flop-testnet-panel.git
cd flop-testnet-panel
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

2. **Dahili `kfa` ba??ml?l?klar?n? kurun (Node.js 22+ gerekli):**
```powershell
cd kfa
npm.cmd install --ignore-scripts
cd ..
```

3. **C?zdan & Yap?land?rma:**
   - Mevcut FLOP Testnet c?zdan keystore dosyan?z? `wallet-keystore.json` ad?yla ana klas?re koyun. *(Not: Faucet yeni/bo? c?zdanlara izin vermez; c?zdan?n daha ?nce miner'a ?denmi? bir i?lemi olmal?d?r.)*
   - `admin.env.example` dosyas?n? `admin.env` olarak kopyalay?p `WALLET_ADDRESS` ve `FLOP_KEYSTORE_PASSWORD` alanlar?n? doldurun.

4. **Ba?lat?n:**
```powershell
.\.venv\Scripts\python.exe flop_server.py
```
   Taray?c?dan `http://127.0.0.1:8787` adresine girerek paneli a?abilirsiniz.

## G?venlik Uyar?s?
`admin.env`, `wallet-keystore.json`, `did.json` ve `agent_state.json` dosyalar?n? **asla** payla?may?n veya GitHub'a y?klemeyin (`.gitignore` i?inde engellenmi?tir).

## Geli?tirici & Kaynaklar
- **Haz?rlayan:** [csamdereli](https://github.com/csamdereli) ? **X (Twitter):** [@csamdereli](https://x.com/csamdereli)
- **?ekirdek CLI Altyap?s?:** [kriptolia/flop-agent](https://github.com/kriptolia/flop-agent)
