# kfa — flop-agent yerel çatalı

Bu klasör, kriptolia/flop-agent v0.1.30 (commit 1218242; 29.12 üç yollu birleştirildi, taban 083dfc8, MIT lisansı, bkz. `LICENSE`) tabanlı
**projenin kendi kopyasıdır**. Dış repoya çalışma zamanında bağımlılık yoktur:

- `flop_server.py` kfa'yı dışarıdan indirmez/güncellemez (eski otomatik zip güncellemesi kaldırıldı).
- `kfa.mjs` içindeki GitHub sürüm kontrolü varsayılan kapalı (`KFA_UPDATE_CHECK=1` ile açılır).
- Çalışırken yalnız FLOP altyapısıyla konuşur: testnet RPC, testnet.flopscan.io, gateway, faucet,
  madenciler ve flop-labs/network duyuru issue'ları.

Değişiklikler burada yapılır ve proje reposunda izlenir. Bağımlılıklar: `npm ci --ignore-scripts`.

- 28.12.2026: `lateSendResult` / `patientSubmitter` / `LATE_OPEN_*` (kfa.mjs) ve test/late-open.test.mjs: 120 sn içinde onaylanmayan açılış zincirde aranır. Birleştirmede korunmalı.
- 28.12.2026 (0.1.29): upstream aynı adla kendi `patientSubmitter`'ını ekledi; bizimki `localPatientSubmitter` oldu (sessionJournal'da iç katman, `signedEraOf` ile gerçek işlem ömrünü kullanır). Birleştirmede ikisi de kalır.
