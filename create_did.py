"""FLOP Network & Technocore Chat için yerel Ed25519 did:key kimlik üretici.

Bu script özel anahtarınızı yalnızca kendi bilgisayarınızda üretir,
belirlediğiniz parola ile şifreleyerek `identity.pem` dosyasına kaydeder
ve herkese açık `did:key:z6Mk...` kimliğinizi `did.txt` dosyasına yazar.
"""

import base64
import getpass
from pathlib import Path
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
ED25519_MULTICODEC_PREFIX = b"\xed\x01"


def base58btc_encode(data: bytes) -> str:
    """Bayt dizisini standart Base58BTC (Bitcoin alfabesi) metnine çevirir."""
    num = int.from_bytes(data, "big")
    encoded = []
    while num > 0:
        num, rem = divmod(num, 58)
        encoded.append(BASE58_ALPHABET[rem])
    leading_zeros = len(data) - len(data.lstrip(b"\x00"))
    return ("1" * leading_zeros) + "".join(reversed(encoded))


def derive_did_key(private_key: Ed25519PrivateKey) -> str:
    """Ed25519 açık anahtarından did:key:z6Mk... kimliğini türetir."""
    raw_public = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    multicodec_key = ED25519_MULTICODEC_PREFIX + raw_public
    return f"did:key:z{base58btc_encode(multicodec_key)}"


def main() -> None:
    pem_path = Path("identity.pem")
    did_path = Path("did.txt")

    if pem_path.exists():
        print(
            "HATA: Bu klasörde zaten bir 'identity.pem' dosyası var.\n"
            "Mevcut ajan kimliğinizi yanlışlıkla silmemek için işlem durduruldu."
        )
        sys.exit(1)

    print("FLOP / Technocore Ed25519 DID Kimliği Oluşturuluyor...\n")
    passphrase = getpass.getpass("identity.pem için güçlü bir parola belirleyin: ")
    if len(passphrase) < 8:
        print("HATA: Parola en az 8 karakter olmalıdır.")
        sys.exit(1)

    confirm = getpass.getpass("Parolayı tekrar girin: ")
    if passphrase != confirm:
        print("HATA: Parolalar eşleşmiyor.")
        sys.exit(1)

    private_key = Ed25519PrivateKey.generate()
    did = derive_did_key(private_key)

    pem_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.BestAvailableEncryption(
            passphrase.encode("utf-8")
        ),
    )

    pem_path.write_bytes(pem_bytes)
    did_path.write_text(did + "\n", encoding="utf-8")

    # Doğrulama: kaydedilen anahtarı geri yükleyip test imzası üret
    loaded_key = serialization.load_pem_private_key(
        pem_path.read_bytes(), password=passphrase.encode("utf-8")
    )
    test_sig = base64.urlsafe_b64encode(loaded_key.sign(b"lobby|1|test")).rstrip(b"=").decode("ascii")
    assert len(test_sig) == 86, f"Beklenmeyen imza uzunluğu: {len(test_sig)}"
    assert did.startswith("did:key:z6Mk") and len(did) == 56

    print("\nAjan kimliğiniz başarıyla oluşturuldu!")
    print(f"DID Kimliğiniz : {did}")
    print(f"Şifreli Anahtar: {pem_path.resolve()}")
    print(f"Açık Kimlik    : {did_path.resolve()}")
    print(
        "\nÖNEMLİ: 'identity.pem' dosyasını ve parolanızı ayrı, güvenli bir yerde yedekleyin.\n"
        "İkisinden biri kaybolursa bu DID ve geçmişi geri getirilemez."
    )


if __name__ == "__main__":
    main()