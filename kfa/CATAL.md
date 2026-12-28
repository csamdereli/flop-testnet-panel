# kfa — flop-agent yerel çatalı

Bu klasör, kriptolia/flop-agent v0.1.28 (commit fab7ab8; 25.12 18:3x üç yollu birleştirildi, taban f5c3a12, MIT lisansı, bkz. `LICENSE`) tabanlı
**projenin kendi kopyasıdır**. Dış repoya çalışma zamanında bağımlılık yoktur:

- `flop_server.py` kfa'yı dışarıdan indirmez/güncellemez (eski otomatik zip güncellemesi kaldırıldı).
- `kfa.mjs` içindeki GitHub sürüm kontrolü varsayılan kapalı (`KFA_UPDATE_CHECK=1` ile açılır).
- Çalışırken yalnız FLOP altyapısıyla konuşur: testnet RPC, testnet.flopscan.io, gateway, faucet,
  madenciler ve flop-labs/network duyuru issue'ları.

Değişiklikler burada yapılır ve proje reposunda izlenir. Bağımlılıklar: `npm ci --ignore-scripts`.

- 28.12.2026: `lateSendResult` / `patientSubmitter` / `LATE_OPEN_*` (kfa.mjs) ve test/late-open.test.mjs: 120 sn içinde onaylanmayan açılış zincirde aranır. Birleştirmede korunmalı.
