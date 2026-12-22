# kfa — flop-agent yerel çatalı

Bu klasör, kriptolia/flop-agent v0.1.26 (commit aee70d7; 23.12 üç yollu birleştirildi, taban ecf0bce, MIT lisansı, bkz. `LICENSE`) tabanlı
**projenin kendi kopyasıdır**. Dış repoya çalışma zamanında bağımlılık yoktur:

- `flop_server.py` kfa'yı dışarıdan indirmez/güncellemez (eski otomatik zip güncellemesi kaldırıldı).
- `kfa.mjs` içindeki GitHub sürüm kontrolü varsayılan kapalı (`KFA_UPDATE_CHECK=1` ile açılır).
- Çalışırken yalnız FLOP altyapısıyla konuşur: testnet RPC, testnet.flopscan.io, gateway, faucet,
  madenciler ve flop-labs/network duyuru issue'ları.

Değişiklikler burada yapılır ve proje reposunda izlenir. Bağımlılıklar: `npm ci --ignore-scripts`.
