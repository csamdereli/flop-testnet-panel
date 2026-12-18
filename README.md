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

## Kurulum
```
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
cd kfa && npm ci --ignore-scripts
```
Gizli ayarlar `admin.env` içinde (repoda yok).
