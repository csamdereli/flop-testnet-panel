"""FLOP Testnet Yerel Kontrol Paneli & Otonom Ajan Sunucusu (Windows) - Pro Dashboard.

Tek dosya yerel sunucu + kaydırmasız tek ekran (100vh) web arayüzü (http://127.0.0.1:8787):
- `admin.env` dosyasından NVIDIA_API_KEY, X_BEARER_TOKEN ve cüzdan/keystore ayarlarını okur.
- `kfa_state/journal-*.json` üzerinden canlı voucher hesabı, net harcama ve son 24 saat istatistiklerini üretir.
- Kayıtlı Chrome profili + resmi kaynaklardan `@flop_labs` gelişmelerini çeker; Türkçe özet ve kritik haber uyarısı üretir.
- kfa (`kfa/`, MIT lisanslı çatal) projenin kendi kodudur; dışarıdan güncelleme/indirme yapılmaz.
- Panel ayarları (model, oturum bütçesi, ücret çarpanı sınırı, otomatik harcama) `panel_ayarlar.json`'a yazılır.
- Technocore Chat imzalı mesaj gönderimini ana ekranı kalabalıklaştırmayan açılır pencereden (modal) sunar.
"""

import base64
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import requests

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / "admin.env"
STATE_PATH = BASE_DIR / "agent_state.json"
NONCE_PATH = BASE_DIR / "nonce.txt"
PID_PATH = BASE_DIR / "flop_server.pid"

TECHNOCORE_BASE_URL = "https://technocore.chat"
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1/chat/completions"

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
ED25519_MULTICODEC_PREFIX = b"\xed\x01"
SWEEP_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Zl", "Zp"}

STATE_LOCK = threading.Lock()
CHROME_LOCK = threading.Lock()
INFERENCE_LOCK = threading.Lock()
KFA_JOB_LOCK = threading.Lock()   # arka plan kfa_job tek kopya
HTTP_SERVER = None                # main() doldurur; yeniden başlatmada portu bırakmak için
RESTART_REQUESTED = False
CHROME_PROFILE_DIR = BASE_DIR / "chrome_x_profile"
KFA_DIR = BASE_DIR / "kfa"
KFA_HOME = BASE_DIR / "kfa_state"

CRITICAL_KEYWORDS = (
    "faucet", "scored", "voucher", "mainnet", "snapshot",
    "update", "release", "claim", "urgent", "important", "airdrop", "open", "live"
)
# Kriptolia gibi Türkçe hesaplar için ek anahtar kelimeler
CRITICAL_KEYWORDS_TR = ("yayında", "güncelle", "sürüm", "bahşiş", "hibe", "ücret", "çarpan", "önemli")


# ---------------------------------------------------------------------------
# 1. admin.env ve Durum Yönetimi
# ---------------------------------------------------------------------------

def load_env_file(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            env[key] = val
    return env


def keystore_address(ks_name: str) -> str:
    """Cüzdan adresi koda yazılmaz: keystore JSON'undaki herkese açık 'address' alanından okunur."""
    try:
        p = Path(ks_name)
        if not p.is_absolute():
            p = BASE_DIR / p
        return str(json.loads(p.read_text(encoding="utf-8")).get("address", ""))
    except Exception:
        return ""


SETTINGS_PATH = BASE_DIR / "panel_ayarlar.json"   # panelden değişen, gizli olmayan ayarlar (admin.env'in önüne geçer)
MODEL_TIERS = {"8b": "qwen/qwen3-8b", "16b": "qwen/qwen3-14b", "32b": "qwen/qwen3-32b-fp8"}
PANEL_KEYS = ("KFA_MODEL_TIER", "KFA_MODEL", "KFA_PER_SESSION", "KFA_MAX_PER_SESSION", "KFA_MAX_SESSIONS",
              "FEE_MULTIPLIER_LIMIT", "AUTO_SPEND_ENABLED", "NIGHT_SPEND_ENABLED", "NIGHT_SPEND_HOURS", "CHEAP_FEE_MULT", "NIGHT_LOSS_LIMIT", "KFA_CLAIM_RETRY_MIN", "KFA_MAX_TOKENS", "KFA_TURNS",
              "KFA_REFUND_RESERVE", "KFA_FEE_WORST", "KFA_PARALLEL", "X_EXTRA_USERNAMES")


def load_panel_settings() -> dict[str, str]:
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        return {k: str(v) for k, v in data.items() if k in PANEL_KEYS and str(v).strip() != ""}
    except Exception:
        return {}


def get_cfg() -> dict[str, str]:
    file_env = load_env_file(ENV_PATH)
    file_env.update(load_panel_settings())

    def pick(*names: str, default: str = "") -> str:
        for n in names:
            if file_env.get(n):
                return file_env[n]
            if os.environ.get(n):
                return os.environ[n]
        return default

    return {
        "WALLET_ADDRESS": pick("WALLET_ADDRESS", "FLOP_WALLET") or keystore_address(pick("KEYSTORE_FILE", default="wallet-keystore.json")),
        "DID_FILE": pick("DID_FILE", default="csamdereli.json"),
        "KEYSTORE_FILE": pick("KEYSTORE_FILE", default="wallet-keystore.json"),
        "FLOP_KEYSTORE_PASSWORD": pick("FLOP_KEYSTORE_PASSWORD", "KEYSTORE_PASSWORD", default=""),
        "FLOP_RPC": pick("FLOP_RPC", default="wss://testnet.flop.network"),
        "FLOP_RPC_TIMEOUT_MS": pick("FLOP_RPC_TIMEOUT_MS", default="45000"),
        "KFA_PER_SESSION": pick("KFA_PER_SESSION", default="0.8"),
        "KFA_MAX_PER_SESSION": pick("KFA_MAX_PER_SESSION", default="0.8"),
        "KFA_MAX_SESSIONS": pick("KFA_MAX_SESSIONS", default="10"),
        "KFA_MODEL": pick("KFA_MODEL", default=""),
        "KFA_MODEL_TIER": pick("KFA_MODEL_TIER", default=""),
        "FEE_MULTIPLIER_LIMIT": pick("FEE_MULTIPLIER_LIMIT", default="50"),
        "AUTO_SPEND_ENABLED": pick("AUTO_SPEND_ENABLED", default="1"),
        "NIGHT_SPEND_ENABLED": pick("NIGHT_SPEND_ENABLED", default="0"),
        "NIGHT_SPEND_HOURS": pick("NIGHT_SPEND_HOURS", default="1-6"),
        "CHEAP_FEE_MULT": pick("CHEAP_FEE_MULT", default="20"),
        "NIGHT_LOSS_LIMIT": pick("NIGHT_LOSS_LIMIT", default="6"),
        "KFA_CLAIM_RETRY_MIN": pick("KFA_CLAIM_RETRY_MIN", default="240"),
        "KFA_MAX_TOKENS": pick("KFA_MAX_TOKENS", default="4096"),
        "KFA_TURNS": pick("KFA_TURNS", default="5"),
        "KFA_REFUND_RESERVE": pick("KFA_REFUND_RESERVE", default="2.5"),
        "KFA_FEE_WORST": pick("KFA_FEE_WORST", default="2.3"),
        "NVIDIA_API_KEY": pick("NVIDIA_API_KEY", "NVAPI_KEY", "NVIDIA_NIM_API_KEY"),
        "NVIDIA_MODEL": pick("NVIDIA_MODEL", default="nvidia/nemotron-3.5-lightning-30b-a3b"),
        "X_BEARER_TOKEN": pick("X_BEARER_TOKEN", "TWITTER_BEARER_TOKEN", "X_API_BEARER_TOKEN"),
        "X_TARGET_USERNAME": pick("X_TARGET_USERNAME", default="flop_labs").lstrip("@"),
        "X_EXTRA_USERNAMES": pick("X_EXTRA_USERNAMES", default="KriptoliaTR"),
        "KFA_PARALLEL": pick("KFA_PARALLEL", default="1"),
        "PORT": pick("PANEL_PORT", "PORT", default="8787"),
    }


def default_state() -> dict:
    return {
        "worker_enabled": False,
        "worker_interval_min": 15,
        "inference_interval_hours": 1,
        "last_faucet_ts": 0,
        "last_inference_ts": 0,
        "last_x_check_ts": 0,
        "total_inferences": 0,
        "total_tc_messages": 0,
        "last_balance": "0",
        "faucet_online": False,
        "proxy_online": False,
        "x_tweets": [],
        "x_ai_summary": "",
        "x_important_alert": "",
        "kfa_local_commit": "",
        "kfa_remote_commit": "",
        "kfa_update_available": False,
        "logs": [],
    }


def load_state() -> dict:
    with STATE_LOCK:
        st = default_state()
        if STATE_PATH.exists():
            try:
                saved = json.loads(STATE_PATH.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    st.update(saved)
            except Exception:
                pass
        return st


def save_state(st: dict) -> None:
    with STATE_LOCK:
        STATE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def add_log(message: str, level: str = "INFO") -> None:
    st = load_state()
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    st["logs"].insert(0, {"ts": ts, "level": level, "msg": message})
    st["logs"] = st["logs"][:100]
    save_state(st)


# ---------------------------------------------------------------------------
# 2. Canlı Voucher & Journal Hesaplama
# ---------------------------------------------------------------------------

def get_voucher_stats(wallet: str) -> dict:
    """kfa_state/journal-<wallet>.json dosyasından canlı harcama ve tahmini voucher hesabı çıkarır."""
    j_path = KFA_HOME / f"journal-{wallet}.json"
    empty = {
        "total_channels": 0,
        "settled_count": 0,
        "prepared_count": 0,
        "refunded_count": 0,
        "total_paid_flop": 0.0,
        "est_voucher_flop": 0.0,
        "last_24h_count": 0,
        "last_24h_paid_flop": 0.0,
        "recent_channels": [],
    }
    if not j_path.exists():
        # Başka bir journal dosyası varsa onu kullan
        cands = list(KFA_HOME.glob("journal-*.json"))
        if not cands:
            return empty
        j_path = cands[0]

    try:
        data = json.loads(j_path.read_text(encoding="utf-8"))
        channels = data.get("channels") or []
    except Exception:
        return empty

    now_utc = datetime.now(timezone.utc)
    total_paid = 0.0
    settled_count = 0
    prepared_count = 0
    refunded_count = 0
    last_24h_count = 0
    last_24h_paid = 0.0

    for ch in channels:
        status = str(ch.get("status", "")).lower()
        if status == "settled":
            settled_count += 1
            try:
                paid = int(ch.get("minerPaid", 0) or 0) / 1e18
            except Exception:
                paid = 0.0
            total_paid += paid
            created = str(ch.get("createdAt", ""))
            if created:
                try:
                    dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
                    if (now_utc - dt).total_seconds() <= 86400:
                        last_24h_count += 1
                        last_24h_paid += paid
                except Exception:
                    pass
        elif status == "prepared":
            prepared_count += 1
        elif status == "refunded":
            refunded_count += 1

    recent = []
    for ch in channels[-10:][::-1]:
        try:
            esc = int(ch.get("escrow", 0) or 0) / 1e18
        except Exception:
            esc = 0.0
        try:
            paid = int(ch.get("minerPaid", 0) or 0) / 1e18 if ch.get("minerPaid") else 0.0
        except Exception:
            paid = 0.0
        ep = str(ch.get("endpoint", "")).replace("https://", "").replace("http://", "")
        recent.append({
            "created_at": str(ch.get("createdAt", ""))[:16].replace("T", " "),
            "status": str(ch.get("status", "-")),
            "escrow": round(esc, 2),
            "paid": round(paid, 2),
            "endpoint": ep[:28],
        })

    return {
        "total_channels": len(channels),
        "settled_count": settled_count,
        "prepared_count": prepared_count,
        "refunded_count": refunded_count,
        "total_paid_flop": round(total_paid, 4),
        "est_voucher_flop": round(total_paid / 3.0, 2),
        "last_24h_count": last_24h_count,
        "last_24h_paid_flop": round(last_24h_paid, 2),
        "recent_channels": recent,
    }


# ---------------------------------------------------------------------------
# 3. Ed25519 DID İmzalama & Technocore Chat
# ---------------------------------------------------------------------------

def base58btc_encode(data: bytes) -> str:
    num = int.from_bytes(data, "big")
    encoded = []
    while num > 0:
        num, rem = divmod(num, 58)
        encoded.append(BASE58_ALPHABET[rem])
    leading_zeros = len(data) - len(data.lstrip(b"\x00"))
    return ("1" * leading_zeros) + "".join(reversed(encoded))


def derive_did_key(private_key: Ed25519PrivateKey) -> str:
    raw_public = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return f"did:key:z{base58btc_encode(ED25519_MULTICODEC_PREFIX + raw_public)}"


def single_line_sweep(text: str) -> str:
    return "".join(" " if unicodedata.category(ch) in SWEEP_CATEGORIES else ch for ch in text).strip()


def next_nonce() -> str:
    now_ms = int(time.time() * 1000)
    last = 0
    if NONCE_PATH.exists():
        raw = NONCE_PATH.read_text(encoding="utf-8").strip()
        if raw.isdigit():
            last = int(raw)
    val = max(now_ms, last + 1)
    NONCE_PATH.write_text(f"{val}\n", encoding="utf-8")
    return str(val)


def load_did_json(did_file: str) -> tuple[Ed25519PrivateKey, str]:
    path = Path(did_file)
    if not path.is_absolute():
        path = BASE_DIR / path
    if not path.exists():
        raise FileNotFoundError(f"DID dosyası bulunamadı: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    hex_str = str(data.get("secretKeyHex", "")).strip()
    if hex_str.startswith("0x"):
        hex_str = hex_str[2:]
    raw_secret = bytes.fromhex(hex_str)
    if len(raw_secret) == 64:
        seed = raw_secret[:32]
    elif len(raw_secret) == 32:
        seed = raw_secret
    else:
        raise ValueError(f"Geçersiz secretKeyHex uzunluğu: {len(raw_secret)} bayt")
    key = Ed25519PrivateKey.from_private_bytes(seed)
    did = derive_did_key(key)
    expected = str(data.get("did", "")).strip()
    if expected and did != expected:
        raise ValueError("JSON içindeki did ile secretKeyHex uyuşmuyor.")
    return key, did


def tc_read_room(room: str = "lobby", lines: int = 20) -> list[str]:
    resp = requests.get(f"{TECHNOCORE_BASE_URL}/r/{room}", timeout=15)
    resp.raise_for_status()
    all_lines = resp.text.splitlines()
    return all_lines[-lines:] if lines > 0 else all_lines


def tc_send_signed(room: str, text: str) -> dict:
    cfg = get_cfg()
    key, did = load_did_json(cfg["DID_FILE"])
    swept = single_line_sweep(text)
    if not swept:
        raise ValueError("Mesaj metni boş olamaz.")
    nonce = next_nonce()
    canonical = f"{room}|{nonce}|{swept}".encode("utf-8")
    sig = base64.urlsafe_b64encode(key.sign(canonical)).rstrip(b"=").decode("ascii")
    payload = {"did": did, "sig": sig, "nonce": nonce, "text": swept}
    resp = requests.post(f"{TECHNOCORE_BASE_URL}/r/{room}", json=payload, timeout=20)
    if resp.status_code == 422:
        raise RuntimeError("422: Mesaj odadaki mevcut mesajlara çok benziyor, daha özgün yazın.")
    resp.raise_for_status()
    st = load_state()
    st["total_tc_messages"] = st.get("total_tc_messages", 0) + 1
    save_state(st)
    add_log(f"Technocore /r/{room} imzalı mesaj gönderildi ({did[:18]}...)")
    return {"ok": True, "did": did, "room": room, "response": resp.text.strip()}


# ---------------------------------------------------------------------------
# 4. NVIDIA API & X (@flop_labs) Türkçe Analiz
# ---------------------------------------------------------------------------

def nvidia_chat(prompt: str, system_prompt: str = "Kısa, net ve tamamen Türkçe yanıt ver.") -> str:
    cfg = get_cfg()
    api_key = cfg["NVIDIA_API_KEY"]
    if not api_key:
        raise RuntimeError("admin.env içinde NVIDIA_API_KEY tanımlı değil.")
    model = cfg["NVIDIA_MODEL"].strip()
    if model in ("google/gemma-4-31b-i", "google/gemma-4-31b-it"):
        model = "nvidia/nemotron-3.5-lightning-30b-a3b"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    messages = (
        [{"role": "user", "content": f"{system_prompt}\n\n{prompt}"}]
        if "gemma-3" in model
        else [{"role": "system", "content": system_prompt}, {"role": "user", "content": prompt}]
    )
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0.4,
        "max_tokens": 2048,
        "stream": False,
    }
    resp = requests.post(NVIDIA_BASE_URL, headers=headers, json=body, timeout=60)
    if not resp.ok:
        raise RuntimeError(f"NVIDIA API HTTP {resp.status_code} ({model}): {resp.text[:240]}")
    data = resp.json()
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    content = re.sub(r"<\|channel>thought[\s\S]*?<channel\|>", "", (msg.get("content") or "").strip()).strip()
    if not content:
        reasoning = ""
        if isinstance(msg, dict):
            reasoning = (msg.get("reasoning_content") or msg.get("reasoning") or "").strip()
        if reasoning:
            cleaned = re.sub(r"\s+", " ", reasoning).strip()
            content = "D\u00fc\u015f\u00fcnme notu (\u00f6zet fallback): " + cleaned[:320]
        else:
            raise RuntimeError("Model yalnizca dusunme sureci dondurdu.")
    if not content:
        raise RuntimeError(f"NVIDIA API boş yanıt döndürdü ({model}).")
    return content


def launch_x_chrome_login() -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError("Playwright kurulu değil. PowerShell'de 'pip install playwright' çalıştırın.")

    def _run_login():
        with CHROME_LOCK:
            CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            add_log("X girişi için Chrome penceresi açıldı. Giriş yaptıktan sonra pencereyi kapatın.")
            try:
                with sync_playwright() as p:
                    ctx = p.chromium.launch_persistent_context(
                        user_data_dir=str(CHROME_PROFILE_DIR),
                        channel="chrome",
                        headless=False,
                        viewport={"width": 1100, "height": 800},
                    )
                    page = ctx.pages[0] if ctx.pages else ctx.new_page()
                    page.goto("https://x.com/flop_labs", wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_event("close", timeout=300000)
                    ctx.close()
                add_log("X Chrome oturumu kaydedildi (chrome_x_profile).")
            except Exception as exc:
                add_log(f"X Chrome giriş penceresi kapandı/hata: {exc}", "WARN")

    threading.Thread(target=_run_login, daemon=True).start()
    return {"ok": True, "message": "Chrome açılıyor. X hesabınıza giriş yapıp pencereyi kapatın."}


def fetch_x_via_chrome(usernames="flop_labs") -> list[dict]:
    if isinstance(usernames, str):
        usernames = [usernames]
    if not CHROME_PROFILE_DIR.exists():
        return []
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return []
    if not CHROME_LOCK.acquire(blocking=False):
        raise RuntimeError("X giriş Chrome penceresi hâlâ açık; giriş yaptıktan sonra o pencereyi kapatın.")
    tweets: list[dict] = []
    try:
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(CHROME_PROFILE_DIR),
                channel="chrome",
                headless=True,
                viewport={"width": 1280, "height": 900},
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            per_user = []
            for username in usernames:
              try:
                page.goto(f"https://x.com/{username}", wait_until="domcontentloaded", timeout=30000)
                try:
                    page.wait_for_selector('article[data-testid="tweet"]', timeout=15000)
                except Exception:
                    pass
                time.sleep(2)
                raw_items = page.evaluate("""() => {
                const arts = Array.from(document.querySelectorAll('article[data-testid="tweet"]')).slice(0, 8);
                return arts.map(a => {
                    const textEl = a.querySelector('[data-testid="tweetText"]');
                    const timeEl = a.querySelector('time');
                    const linkEl = timeEl ? timeEl.closest('a') : null;
                    return {
                        text: textEl ? textEl.innerText.trim() : '',
                        created_at: timeEl ? (timeEl.getAttribute('datetime') || '') : '',
                        url: linkEl ? ('https://x.com' + linkEl.getAttribute('href')) : ''
                    };
                }).filter(x => x.text);
            }""")
                per_user.append((username, raw_items or []))
              except Exception as exc:
                add_log(f"X @{username} okunamadı: {str(exc)[:120]}", "WARN")
            ctx.close()
        for username, raw_items in per_user:
            keys = CRITICAL_KEYWORDS + (CRITICAL_KEYWORDS_TR if username.lower() != "flop_labs" else ())
            for item in raw_items:
                text = item.get("text", "")
                low = text.lower()
                tweets.append({
                    "id": f"chrome-{username}-{item.get('created_at','')}",
                    "user": username,
                    "created_at": item.get("created_at", "")[:16],
                    "text": f"[@{username}] " + text,
                    "url": item.get("url") or f"https://x.com/{username}",
                    "important": any(k in low for k in keys),
                })
    finally:
        CHROME_LOCK.release()
    return tweets


def fetch_free_official_updates() -> list[dict]:
    updates: list[dict] = []
    try:
        gh = requests.get(
            "https://api.github.com/repos/flop-labs/network/releases?per_page=4",
            headers={"Accept": "application/vnd.github+json"},
            timeout=15,
        )
        if gh.ok:
            for rel in gh.json()[:4]:
                title = f"{rel.get('tag_name', '')} — {rel.get('name', '')}"
                updates.append({
                    "id": str(rel.get("id", "")),
                    "created_at": (rel.get("published_at") or "")[:16],
                    "text": f"[GitHub Release] {title}: {(rel.get('body') or '')[:160]}",
                    "url": rel.get("html_url", "https://github.com/flop-labs/network/releases"),
                    "important": True,
                })
    except Exception:
        pass
    return updates


def fetch_x_tweets(summarize: bool = True) -> dict:
    cfg = get_cfg()
    users = [cfg["X_TARGET_USERNAME"]] + [u.strip().lstrip("@") for u in str(cfg.get("X_EXTRA_USERNAMES", "")).split(",") if u.strip()]
    users = list(dict.fromkeys(u for u in users if u))
    username = ", @".join(users)
    formatted: list[dict] = []

    try:
        chrome_tweets = fetch_x_via_chrome(users)
        if chrome_tweets:
            chrome_tweets.sort(key=lambda t: t.get("created_at", ""), reverse=True)
            formatted.extend(chrome_tweets)
            add_log(f"Gizli Chrome ile @{username} üzerinden {len(chrome_tweets)} gönderi okundu.")
    except Exception as exc:
        add_log(f"Chrome X okuma uyarısı: {exc}", "WARN")

    formatted.extend(fetch_free_official_updates())

    summary = ""
    if summarize and formatted:
        if cfg["NVIDIA_API_KEY"]:
            joined = "\n".join(f"- [{t['created_at'][:16]}] {t['text']}" for t in formatted[:10])
            try:
                summary = nvidia_chat(
                    f"Aşağıdaki @{username} ve GitHub gelişmelerini FLOP Testnet airdrop/faucet/voucher/güncelleme "
                    "açısından tamamen Türkçe 3 kısa maddeyle özetle. Kritik bir duyuru varsa ilk satıra 'ÖNEMLİ:' yaz:\n"
                    + joined
                )
            except Exception as exc:
                summary = f"Türkçe özet alınamadı ({exc})."
        else:
            imp_count = sum(1 for t in formatted if t.get("important"))
            summary = f"{len(formatted)} güncelleme çekildi ({imp_count} tanesi kritik anahtar kelime içeriyor). Tam Türkçe analiz için admin.env içine NVIDIA_API_KEY ekleyin."

    st = load_state()
    prev_ids = {t.get("id") for t in st.get("x_tweets", [])}
    seen = set(st.get("x_seen_ids", []))
    first_run = not seen
    for t in formatted:
        tid = t.get("id", "")
        if t.get("user") and t["user"].lower() != "flop_labs" and tid not in seen and not first_run and t.get("created_at", "") >= datetime.fromtimestamp(time.time() - 86400, timezone.utc).strftime("%Y-%m-%dT%H:%M"):
            msg = f"Yeni @{t['user']} gönderisi: {t['text'][len(t['user']) + 4:][:300]} {t.get('url', '')}"
            send_windows_notification(f"Yeni @{t['user']} gönderisi", msg[:160])
            send_telegram("📣 " + msg)
            add_log(msg[:220], "WARN")
        seen.add(tid)
    st["x_seen_ids"] = list(seen)[-300:]
    alert_text = ""
    for t in formatted:
        if t.get("important"):
            alert_text = t["text"][:160]
            if t.get("id") not in prev_ids:
                send_windows_notification(f"ÖNEMLİ @{username} Duyurusu", alert_text)
            break
    if not alert_text and "ÖNEMLİ:" in summary:
        alert_text = summary.splitlines()[0][:160]

    st["x_tweets"] = formatted
    st["x_ai_summary"] = summary
    st["x_important_alert"] = alert_text
    st["last_x_check_ts"] = int(time.time())
    save_state(st)
    add_log(f"X @{username} son {len(formatted)} gönderi analiz edildi.")
    return {"tweets": formatted, "summary": summary, "alert": alert_text}


# ---------------------------------------------------------------------------
# 5. FLOP CLI, kfa Çalıştırma ve Güncelleme Kontrolü
# ---------------------------------------------------------------------------

def run_flop_cli(args: list[str], timeout: int = 45, env: dict | None = None) -> tuple[bool, str]:
    flop_bin = shutil.which("flop") or shutil.which("flop.cmd")
    if not flop_bin:
        return False, "flop CLI bulunamadı (npm install -g @flop-labs/cli)."
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [flop_bin, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=flags,
            check=False,
            env=node_env(env),
        )
        out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return proc.returncode == 0, out.strip()
    except subprocess.TimeoutExpired:
        return False, "CLI komutu zaman aşımına uğradı."
    except Exception as exc:
        return False, str(exc)


TG_TOOL = Path(r"D:\Claude\Youtube\tg_onay\tg_onay.py")


def send_telegram(text: str) -> None:
    """Kullanıcının kendi Telegram onay botuna kısa bilgi (tg_onay.py mesaj). Yoksa sessizce geçer."""
    if not TG_TOOL.exists():
        return
    try:
        subprocess.run([sys.executable if Path(sys.executable).name.lower().startswith("python") else "python",
                        str(TG_TOOL), "mesaj", "--metin", text[:900]], cwd=str(TG_TOOL.parent), capture_output=True,
                       timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    except Exception as exc:
        add_log(f"Telegram bildirimi gönderilemedi: {exc}", "WARN")


def send_windows_notification(title: str, message: str) -> None:
    if os.name != "nt":
        return
    safe_title = title.replace("'", "''")[:60]
    safe_msg = message.replace("'", "''").replace("\n", " ")[:180]
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Information; "
        "$n.Visible = $true; "
        f"$n.ShowBalloonTip(7000, '{safe_title}', '{safe_msg}', [System.Windows.Forms.ToolTipIcon]::Info); "
        "Start-Sleep -Seconds 8; $n.Dispose()"
    )
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


def parse_balance_float(val: str) -> float:
    raw = str(val or "0").replace(",", "").strip()
    if re.fullmatch(r"\d{13,}", raw):
        return int(raw) / 1e18
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)", raw)
    return float(m.group(1)) if m else 0.0


def extract_json_object(text: str) -> dict | None:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except Exception:
        return None


def find_node_bin() -> str | None:
    node_bin = shutil.which("node") or shutil.which("node.exe")
    if node_bin:
        return node_bin
    for cand in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "node.exe",
        Path(r"C:\Program Files\nodejs\node.exe"),
    ):
        if cand.exists():
            return str(cand)
    return None


def node_env(base: dict | None = None) -> dict:
    env = dict(base if base is not None else os.environ)
    node_bin = find_node_bin()
    if node_bin:
        node_dir = str(Path(node_bin).parent)
        if node_dir.lower() not in env.get("PATH", "").lower():
            env["PATH"] = node_dir + os.pathsep + env.get("PATH", "")
    return env


def kill_process_tree(pid: int) -> None:
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except Exception:
        pass


def update_flop_cli() -> dict:
    npm_bin = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm_bin:
        raise RuntimeError("npm bulunamadı. Node.js kurulu olmalıdır.")
    proc = subprocess.run(
        [npm_bin, "install", "-g", "@flop-labs/cli@latest"],
        capture_output=True,
        text=True,
        timeout=180,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        check=False,
    )
    ok_ver, ver_out = run_flop_cli(["--version"], timeout=15)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Güncelleme başarısız").strip()
        add_log(f"CLI güncelleme hatası: {err[:140]}", "ERROR")
        raise RuntimeError(err[:220])
    ver_str = ver_out.strip() if ok_ver else "güncellendi"
    add_log(f"@flop-labs/cli güncellendi (Sürüm: {ver_str}).")
    send_windows_notification("FLOP CLI Güncellendi", f"Aktif sürüm: {ver_str}")
    return {"ok": True, "version": ver_str}


def check_testnet_and_balance() -> dict:
    cfg = get_cfg()
    ok_bal, bal_out = run_flop_cli(
        ["--network", "testnet", "--rpc-timeout", cfg["FLOP_RPC_TIMEOUT_MS"], "--rpc", cfg["FLOP_RPC"], "balance", cfg["WALLET_ADDRESS"], "--json"],
        timeout=60,
    )
    faucet_online = False
    try:
        fl = requests.get("https://faucet.flop.network/limits", timeout=10)
        if fl.ok:
            faucet_online = (fl.json().get("faucet") or {}).get("status") == "open"
    except Exception:
        pass

    miner_ready = (KFA_DIR / "kfa.mjs").exists() and (KFA_DIR / "node_modules").exists()
    st = load_state()
    parsed_bal = (extract_json_object(bal_out) or {}) if ok_bal else {}
    ok_bal = "free" in parsed_bal   # yalnız gerçekten okunan bakiye "tamam" sayılır; yoksa last_balance eski kalır
    if ok_bal:
        st["last_balance"] = str(parsed_bal["free"])
        st["balance_alerted"] = False
    st["faucet_online"] = faucet_online
    st["proxy_online"] = miner_ready
    save_state(st)
    return {"balance_ok": ok_bal, "faucet_online": faucet_online, "proxy_online": miner_ready}


def refresh_balance() -> bool:
    """Bakiyeyi okur; okunamazsa bir kez daha dener, sonra (npm'de yenisi varsa) flop CLI'yi güncelleyip yeniden okur."""
    if check_testnet_and_balance()["balance_ok"]:
        return True
    time.sleep(BALANCE_RETRY_SEC)
    if check_testnet_and_balance()["balance_ok"]:
        return True
    return maybe_update_flop_cli() and check_testnet_and_balance()["balance_ok"]


def alert_balance_unreadable() -> None:
    """Bakiye okunamadığı için harcama başlatılmadı: kesinti başına bir kez haber verir."""
    if load_state().get("balance_alerted"):
        return
    msg = "Bakiye okunamıyor; gece zarar sınırı ve rezerv hesaplanamadığı için harcama başlatılmadı. Okununca kendiliğinden sürer."
    add_log(msg, "WARN")
    send_windows_notification("FLOP: bakiye okunamıyor", msg)
    send_telegram(f"⚠️ FLOP {msg}")
    st = load_state(); st["balance_alerted"] = True; save_state(st)


KFA_LOG_MARKERS = (
    "Özet", "Tamam ✓", "Faucet", "faucet", "Bakiye yetersiz", "miner yok", "Hata", "HATA",
    "sınır", "İade", "iade", "kesinleşmedi", "Bakiye:", "Ağ ücreti çarpanı", "dörtte birinden",
    "--ignore-fees", "başlatılmadı"
)


def _run_kfa_once(command: str, extra: list[str], timeout: int) -> tuple[bool, str]:
    cfg = get_cfg()
    ks_name = cfg.get("KEYSTORE_FILE", "").strip()
    ks_pass = cfg.get("FLOP_KEYSTORE_PASSWORD", "")
    if not ks_name or not ks_pass:
        return False, "admin.env içinde KEYSTORE_FILE ve FLOP_KEYSTORE_PASSWORD tanımlı değil."
    ks_path = Path(ks_name) if Path(ks_name).is_absolute() else BASE_DIR / ks_name
    node_bin = find_node_bin()
    if not node_bin or not (KFA_DIR / "kfa.mjs").exists():
        return False, "node ya da kfa/kfa.mjs bulunamadı."
    KFA_HOME.mkdir(exist_ok=True)
    env = node_env()
    env["FLOP_KEY_PASSWORD"] = ks_pass
    env["KFA_HOME"] = str(KFA_HOME)
    env["KFA_NO_UPDATE_CHECK"] = "1"   # yerel çatal: dış (kriptolia) sürüm kontrolü yok
    env.setdefault("FLOP_RPC_TIMEOUT_MS", "60000")
    try:
        proc = subprocess.Popen(
            [node_bin, "kfa.mjs", command, "--keystore", str(ks_path), "--lang", "tr", *extra],
            cwd=str(KFA_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdin=subprocess.DEVNULL,
        )
    except Exception as exc:
        return False, str(exc)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_process_tree(proc.pid)
        try:
            proc.communicate(timeout=30)
        except Exception:
            proc.kill()
        add_log(f"Watchdog: kfa {command} {timeout} sn'yi aştı, süreç ağacı kapatıldı.", "WARN")
        return False, f"kfa {command} zaman aşımına uğradı ({timeout} sn)."
    out = (stdout or "") + ("\n" + stderr if stderr else "")
    return proc.returncode == 0, out.strip()


def log_kfa_output(command: str, out: str) -> None:
    lines = [ln.strip() for ln in out.splitlines() if ln.strip() and any(m in ln for m in KFA_LOG_MARKERS)]
    for ln in lines[-6:]:
        add_log(f"kfa {command}: {ln[:220]}", "WARN" if ("Hata" in ln or "HATA" in ln or "başlatılmadı" in ln) else "INFO")


def request_testnet_faucet(retry_min: str | None = None) -> dict:
    cfg = get_cfg()
    retry_min = retry_min or cfg["KFA_CLAIM_RETRY_MIN"]
    st = load_state()
    st["last_claim_attempt_ts"] = int(time.time())
    save_state(st)
    ok, out = _run_kfa_once("claim", ["--retry-minutes", retry_min], timeout=int(retry_min) * 60 + 600)
    log_kfa_output("claim", out)
    note_runtime_result(ok, out)
    if not ok and runtime_incompat(out) and maybe_update_kfa_sdk() and "Faucet kabul etti" not in out:
        ok, out = _run_kfa_once("claim", ["--retry-minutes", retry_min], timeout=int(retry_min) * 60 + 600)
        log_kfa_output("claim", out)
        note_runtime_result(ok, out)
    granted = ok and ("Faucet kabul etti" in out)
    if granted:
        st = load_state()
        st["last_faucet_ts"] = int(time.time())
        save_state(st)
        send_windows_notification("Testnet $FLOP Alındı", "Faucet talebi kabul edildi.")
    return {"ok": granted, "output": out[-1200:]}


MIN_REFUND_RESERVE = 2.5      # FLOP; harcama bütçesinin dışında bırakılır (iade ücreti için)
LOW_COMPUTE_GN = 20000        # bu G_n altındaki kesinleşmiş oturum log'a WARN düşer
PROMPT_MAX_CHARS = 2000
DEFAULT_SPEND_PROMPT = (
    "Bir dağıtık GPU çıkarım ağı (inference network) için kapsamlı bir teknik tasarım belgesi yaz. "
    "Şu başlıkların her birini ayrı bölüm olarak, ayrıntılı ve sayısal örneklerle açıkla: "
    "1) Mimari: istemci, ağ geçidi, madenci düğümleri, zincir üstü ödeme kanalları ve aralarındaki mesaj akışı. "
    "2) Ödeme kanalı yaşam döngüsü: escrow açma, artımlı imzalı makbuzlar, kesinleşme (settle), zaman aşımı ve iade; "
    "her adımın hata durumlarını ve güvenlik varsayımlarını tablo halinde ver. "
    "3) Hesaplama ölçümü: token başına FLOP/G_n tahmini, prompt ve yanıt tokenlarının maliyet farkı, "
    "8B, 14B ve 32B modeller için örnek hesap. "
    "4) Madenci seçimi: gecikme, fiyat, itibar ve kapasiteye göre puanlama algoritması; Python benzeri sözde kod yaz. "
    "5) Güvenilir yürütme (TEE) ve doğrulama: kanıt türleri, saldırı senaryoları ve karşı önlemler. "
    "6) Ücret piyasası: ağ ücreti çarpanı yükseldiğinde istemcinin bekleme/harcama kararı için bir karar ağacı. "
    "7) İzleme ve gözlemlenebilirlik: metrikler, alarm eşikleri ve örnek gösterge paneli. "
    "8) Sonuç: açık sorunlar ve yol haritası. "
    "Her bölümü en az iki paragraf, gerektiğinde madde listesi ve kod bloğu ile yaz; kısaltma yapma, uzun ve eksiksiz yanıt ver."
)


def warn_low_compute(out: str, wallet: str, since: datetime) -> None:
    """kfa spend çıktısında ya da journal'da bu çalıştırmadaki düşük hesaplamalı (aggregateGn < 20000) oturumları uyarır."""
    seen: set[str] = set()
    for m in re.finditer(r"işlenen hesaplama (\d+) G_n.*?Kanal (\S+)", out):
        gn, ch = int(m.group(1)), m.group(2)
        if gn < LOW_COMPUTE_GN:
            seen.add(ch)
            add_log(f"Düşük hesaplama: kanal {ch[:14]}… aggregateGn={gn} (< {LOW_COMPUTE_GN}).", "WARN")
    paths = [KFA_HOME / f"journal-{wallet}.json"] if wallet else []
    paths = [p for p in paths if p.exists()] or list(KFA_HOME.glob("journal-*.json"))
    for jp in paths:
        try:
            channels = json.loads(jp.read_text(encoding="utf-8")).get("channels") or []
        except Exception:
            continue
        for ch in channels:
            gn_raw = ch.get("aggregateGn")
            ch_id = str(ch.get("channelId", ""))
            if gn_raw in (None, "") or ch_id in seen:
                continue
            try:
                created = datetime.fromisoformat(str(ch.get("createdAt", "")).replace("Z", "+00:00"))
                gn = int(gn_raw)
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            if created >= since and gn < LOW_COMPUTE_GN:
                seen.add(ch_id)
                add_log(f"Düşük hesaplama (journal): kanal {ch_id[:14]}… aggregateGn={gn} (< {LOW_COMPUTE_GN}).", "WARN")


SDK_CHECK_INTERVAL_SEC = 30 * 60   # ağ/SDK uyumsuzluğunda npm'e en sık bu aralıkla bakılır
RUNTIME_INCOMPAT_MARKERS = ("Unsupported runtime spec version", "runtime sürümüne", "RUNTIME_INCOMPATIBLE")


BALANCE_RETRY_SEC = 20


def runtime_incompat(out: str) -> bool:
    return any(m in out for m in RUNTIME_INCOMPAT_MARKERS)


def note_runtime_result(ok: bool, out: str) -> None:
    """Sürüm hatasını kurulu SDK sürümüyle not eder: FLOP yeni SDK'yı sonradan yayınlarsa kfa_job yine bakar."""
    if runtime_incompat(out):
        val = kfa_sdk_version()
    elif ok:
        val = ""
    else:
        return
    st = load_state()
    if st.get("sdk_incompat_version", "") != val:
        st["sdk_incompat_version"] = val
        save_state(st)


def retry_sdk_update_if_needed() -> None:
    """Son kfa işi sürüm hatası verdiyse ve SDK o zamandan beri değişmediyse npm'e yeniden bakar (en sık 30 dk'da bir)."""
    bad = load_state().get("sdk_incompat_version", "")
    if not bad or bad != kfa_sdk_version() or not INFERENCE_LOCK.acquire(blocking=False):
        return
    try:
        maybe_update_kfa_sdk()
    finally:
        INFERENCE_LOCK.release()


def maybe_update_flop_cli() -> bool:
    """Bakiye okunamadığında: npm'de daha yeni @flop-labs/cli varsa kurar (en sık 30 dk'da bir bakar). Kurulduysa True."""
    st = load_state()
    now = int(time.time())
    if now - int(st.get("last_cli_check_ts", 0) or 0) < SDK_CHECK_INTERVAL_SEC:
        return False
    st["last_cli_check_ts"] = now
    save_state(st)
    ok_ver, ver_out = run_flop_cli(["--version"], timeout=30)
    m = re.search(r"\d+\.\d+\.\d+", ver_out) if ok_ver else None
    local = m.group(0) if m else ""
    try:
        latest = requests.get("https://registry.npmjs.org/@flop-labs/cli/latest", timeout=20).json().get("version", "")
        if not latest or (local and _ver_tuple(latest) <= _ver_tuple(local)):
            add_log(f"Bakiye okunamadı; flop CLI zaten güncel (npm {latest or '?'}, kurulu {local or '?'}).", "WARN")
            return False
        add_log(f"Bakiye okunamadı; yeni flop CLI {latest} kuruluyor (kurulu {local or '?'}).", "WARN")
        update_flop_cli()
        return True
    except Exception as exc:
        add_log(f"flop CLI güncellenemedi: {str(exc)[:160]}", "WARN")
        return False


def _ver_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v.split("-")[0])[:3])


def kfa_sdk_version() -> str:
    try:
        return json.loads((KFA_DIR / "node_modules" / "@flop-labs" / "sdk" / "package.json").read_text(encoding="utf-8")).get("version", "")
    except Exception:
        return ""


def maybe_update_kfa_sdk() -> bool:
    """Ağ yeni runtime'a geçtiğinde: npm'de daha yeni @flop-labs/sdk varsa kfa'ya kurar. Kurulduysa True."""
    st = load_state()
    now = int(time.time())
    if now - int(st.get("last_sdk_check_ts", 0) or 0) < SDK_CHECK_INTERVAL_SEC:
        return False
    st["last_sdk_check_ts"] = now
    save_state(st)
    local = kfa_sdk_version()
    try:
        latest = requests.get("https://registry.npmjs.org/@flop-labs/sdk/latest", timeout=20).json().get("version", "")
    except Exception as exc:
        st = load_state()
        st["last_sdk_check_ts"] = now - SDK_CHECK_INTERVAL_SEC + 300   # bağlantı hatası: 5 dk sonra tekrar dene
        save_state(st)
        add_log(f"SDK kontrolü yapılamadı (5 dk sonra tekrar): {str(exc)[:120]}", "WARN")
        return False
    if not latest or not local or _ver_tuple(latest) <= _ver_tuple(local):
        add_log(f"Ağ yeni runtime'a geçti; FLOP henüz yeni SDK yayınlamadı (npm {latest or '?'}, kurulu {local or '?'}). "
                f"{SDK_CHECK_INTERVAL_SEC // 60} dk sonra tekrar bakılacak.", "WARN")
        return False
    node_bin = find_node_bin()
    npm_bin = shutil.which("npm.cmd") or (str(Path(node_bin).parent / "npm.cmd") if node_bin else None)
    if not npm_bin or not Path(npm_bin).exists():
        add_log("Yeni SDK var ama npm bulunamadı; kurulum yapılamadı.", "ERROR")
        return False
    add_log(f"Yeni @flop-labs/sdk {latest} bulundu (kurulu {local}); kfa'ya kuruluyor...", "WARN")
    try:
        res = subprocess.run(
            [npm_bin, "install", f"@flop-labs/sdk@{latest}", "--ignore-scripts", "--no-audit", "--no-fund"],
            cwd=str(KFA_DIR), env=node_env(), capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdin=subprocess.DEVNULL,
        )
    except Exception as exc:
        add_log(f"SDK kurulumu başarısız: {str(exc)[:160]}", "ERROR")
        return False
    now_ver = kfa_sdk_version()
    if res.returncode != 0 or now_ver != latest:
        add_log(f"SDK kurulumu başarısız (kod {res.returncode}): {(res.stderr or res.stdout or '')[-200:]}", "ERROR")
        return False
    kfa_local_info()
    add_log(f"@flop-labs/sdk {local} → {now_ver} kuruldu; harcama yeniden denenecek.")
    send_windows_notification("FLOP SDK Güncellendi", f"kfa SDK {local} → {now_ver}")
    return True


def run_flop_inference(prompt: str = "", max_sessions: int | None = None) -> dict:
    if not INFERENCE_LOCK.acquire(blocking=False):
        raise RuntimeError("Zaten devam eden bir kfa işlemi var.")
    try:
        cfg = get_cfg()
        if not check_testnet_and_balance()["balance_ok"]:
            raise RuntimeError("Bakiye okunamadı; rezerv hesaplanamadığı için harcama başlatılmadı.")
        bal_flop = parse_balance_float(load_state().get("last_balance", "0"))
        per = float(cfg["KFA_PER_SESSION"].replace(",", "."))
        max_per = float(cfg["KFA_MAX_PER_SESSION"].replace(",", "."))
        # Yeni kompute stratejisinde kucuk/dengeli escrow korunur
        max_per = max(max_per, per)
        # İade rezervi: başarısız oturumun iade ücretini (~1,35 FLOP @100x) karşılamak için en az 2,5 FLOP kalır.
        reserve = max(MIN_REFUND_RESERVE, clamp_num(cfg["KFA_REFUND_RESERVE"], MIN_REFUND_RESERVE, 50, MIN_REFUND_RESERVE))
        avail = round(bal_flop - reserve, 2)
        # kfa --budget yalnız miner ödemesini sayar; ağ ücretleri (açma + başarısızsa iade, @100x ~2,3 FLOP) ayrıca
        # gider. Rezervin altına inmemek için her oturuma en kötü durum maliyeti (max_per + ücret) ayrılır.
        fee_worst = clamp_num(cfg["KFA_FEE_WORST"], 0, 20, 2.3)
        sessions = min(int(cfg["KFA_MAX_SESSIONS"]), int(avail // max(max_per + fee_worst, 0.01)))
        if max_sessions is not None:
            sessions = min(sessions, int(max_sessions))
        if sessions < 1:
            msg = (f"Bakiye yetersiz: {bal_flop:.4f} FLOP. {reserve:g} FLOP rezerv + bir oturumun en kötü maliyeti "
                   f"({max_per:g} ödeme + {fee_worst:g} ağ ücreti) = {reserve + max_per + fee_worst:.2f} FLOP gerekir; harcama başlatılmadı.")
            add_log(msg, "WARN")
            raise RuntimeError(msg)
        budget = round(min(avail, sessions * max_per), 2)
        max_tokens = int(clamp_num(cfg["KFA_MAX_TOKENS"], 64, 8192, 4096))
        extra = [
            "--yes", "--per-session", str(per), "--max-per-session", str(max_per),
            "--budget", f"{budget:.2f}", "--sessions", str(sessions),
        ]
        if cfg["KFA_MODEL"]:
            extra += ["--model", cfg["KFA_MODEL"]]
        # Panel "Çarp" sınırı: kfa --yes ile bu çarpanın üstünde kanal açmaz (1–100).
        fee_lim = clamp_num(cfg["FEE_MULTIPLIER_LIMIT"], 1, 100, 50)
        extra += ["--max-fee-multiplier", f"{fee_lim:g}"]
        # Çok turlu oturum (kfa 0.1.24): aynı kanalda ~33k tokenlık tablo üstünden art arda sorular → G_n (voucher) katlanır.
        turns = int(clamp_num(cfg["KFA_TURNS"], 1, 40, 5))
        parallel = 1
        if turns > 1:
            # Çok turda kfa kısa yanıt (256) kullanır: G_n tablodan gelir, uzun yanıt turu 2,5 dk sınırına iter.
            extra += ["--turns", str(turns)]
            # kfa 0.1.28 --parallel: çok turlu oturumlar yan yana (yalnız turns ≥ 2).
            parallel = max(1, min(int(clamp_num(cfg.get("KFA_PARALLEL", "1"), 1, 6, 1)), sessions))
            if parallel > 1:
                extra += ["--parallel", str(parallel)]
        else:
            extra += ["--max-tokens", str(max_tokens)]
        # Prompt yalnız kullanıcı verirse gider: --prompt kfa'nın ölçüm tablosunu kapatır, G_n ve voucher düşer.
        user_prompt = single_line_sweep(prompt or "").strip()
        if user_prompt:
            extra += ["--prompt", user_prompt[:PROMPT_MAX_CHARS]]
        add_log(f"kfa spend başladı: bütçe {budget:.2f} FLOP (rezerv {reserve:g}), en çok {sessions} oturum (oturum başı {per}–{max_per} FLOP, "
                f"model {cfg['KFA_MODEL'] or 'varsayılan'}, çarpan sınırı {fee_lim:g}x, {turns} tur, aynı anda {parallel}, max-tokens {max_tokens if turns == 1 else 'kfa (256)'}, "
                f"prompt {'kullanıcı' if user_prompt else 'kfa ölçüm tablosu'}).")
        run_started = datetime.now(timezone.utc)
        ok, out = _run_kfa_once("spend", extra, timeout=sessions * max(30, turns * 4) * 60 + 600)
        log_kfa_output("spend", out)
        note_runtime_result(ok, out)
        if not ok and runtime_incompat(out) and maybe_update_kfa_sdk():
            ok, out = _run_kfa_once("spend", extra, timeout=sessions * max(30, turns * 4) * 60 + 600)
            log_kfa_output("spend", out)
            note_runtime_result(ok, out)
        warn_low_compute(out, cfg.get("WALLET_ADDRESS", ""), run_started)
        m = re.search(r"Özet: (\d+) oturum tamam, (\d+) olmadı\. Harcanan: ([0-9.]+) FLOP", out)
        done = int(m.group(1)) if m else 0
        spent = m.group(3) if m else "0"
        st = load_state()
        st["last_inference_ts"] = int(time.time())
        st["total_inferences"] = st.get("total_inferences", 0) + done
        save_state(st)
        try:
            check_testnet_and_balance()
        except Exception:
            pass
        if done > 0:
            send_windows_notification("FLOP Voucher Oturumu", f"{done} oturum kesinleşti, {spent} FLOP harcandı.")
        return {"ok": ok and done > 0, "sessions": done, "spent_flop": spent, "output": out[-1200:]}
    finally:
        INFERENCE_LOCK.release()


def kfa_local_info() -> dict:
    """kfa artık projenin kendi yerel çatalı: dış repodan güncelleme/indirme yapılmaz."""
    version = ""
    try:
        version = json.loads((KFA_DIR / "package.json").read_text(encoding="utf-8")).get("version", "")
    except Exception:
        pass
    sdk = ""
    try:
        sdk = json.loads((KFA_DIR / "node_modules" / "@flop-labs" / "sdk" / "package.json").read_text(encoding="utf-8")).get("version", "")
    except Exception:
        pass
    st = load_state()
    st["kfa_local_commit"] = f"yerel {version}" + (f" · sdk {sdk}" if sdk else "")
    st["kfa_remote_commit"] = ""
    st["kfa_update_available"] = False
    save_state(st)
    return {"local": st["kfa_local_commit"], "update_available": False}


def clamp_num(val, lo: float, hi: float, default: float) -> float:
    try:
        x = float(str(val).replace(",", "."))
    except Exception:
        return default
    return min(hi, max(lo, x))


FEE_MULT_INTERVAL_SEC = 900


def refresh_fee_multiplier(force: bool = False) -> None:
    """Zincirin anlık ücret çarpanını en çok 15 dakikada bir okuyup state'e yazar (panel gösterir)."""
    st = load_state()
    now = int(time.time())
    if not force and now - int(st.get("fee_multiplier_ts", 0)) < FEE_MULT_INTERVAL_SEC:
        return
    node_bin = find_node_bin()
    script = KFA_DIR / "fee_multiplier.mjs"
    if not node_bin or not script.exists():
        return
    try:
        env = node_env()
        env["KFA_ADDRESS"] = get_cfg().get("WALLET_ADDRESS", "")
        res = subprocess.run([node_bin, str(script)], cwd=str(KFA_DIR), env=env, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=90,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = extract_json_object(res.stdout) or {}
    except Exception as exc:
        data = {"error": str(exc)[:160]}
    st = load_state()
    if isinstance(data.get("multiplier"), (int, float)):
        st["fee_multiplier"] = round(float(data["multiplier"]), 2)
        st["fee_open_flop"] = data.get("open")
        st["fee_refund_flop"] = data.get("refund")
        st["fee_multiplier_ts"] = now
    else:
        st["fee_multiplier_ts"] = now - FEE_MULT_INTERVAL_SEC + 300
        add_log(f"Ücret çarpanı okunamadı: {data.get('error', 'bilinmiyor')}", "WARN")
    save_state(st)


VOUCHER_CHAIN_INTERVAL_SEC = 900


def refresh_chain_vouchers(force: bool = False) -> None:
    """Flopscan'den cüzdanın zincirdeki toplam voucher'ını (totalUnits) en çok 15 dakikada bir okur."""
    st = load_state()
    now = int(time.time())
    if not force and now - int(st.get("voucher_chain_ts", 0)) < VOUCHER_CHAIN_INTERVAL_SEC:
        return
    addr = str(get_cfg().get("WALLET_ADDRESS", "")).strip()
    if not addr:
        return
    try:
        r = requests.get(f"https://testnet.flopscan.io/api/accounts/{addr}/vouchers", params={"limit": 1}, timeout=30)
        r.raise_for_status()
        streams = r.json().get("streams") or []
        units = sum(int(x.get("totalUnits", "0")) for x in streams)
        mints = sum(int(x.get("mints", 0)) for x in streams)
        st = load_state()
        st["voucher_chain_flop"] = round(units / 1e18, 4)
        st["voucher_chain_mints"] = mints
        st["voucher_chain_ts"] = now
    except Exception as exc:
        st = load_state()
        st["voucher_chain_ts"] = now - VOUCHER_CHAIN_INTERVAL_SEC + 300
        add_log(f"Flopscan voucher okunamadı: {str(exc)[:160]}", "WARN")
    save_state(st)


def _truthy(val) -> bool:
    return str(val).strip().lower() in ("1", "true", "evet", "on")


def night_spend_reason(cfg: dict, st: dict) -> str:
    """Gece modu: oto harcama kapalıyken de harcama izni. Gece penceresinde ya da çarpan ucuzken izin verir; değilse ''."""
    if not _truthy(cfg.get("NIGHT_SPEND_ENABLED", "0")):
        return ""
    mult = st.get("fee_multiplier")
    cheap = clamp_num(cfg.get("CHEAP_FEE_MULT", "20"), 1, 100, 20)
    if isinstance(mult, (int, float)) and mult <= cheap and int(time.time()) - int(st.get("fee_multiplier_ts", 0)) < 3600:
        return f"çarpan ucuz ({mult}x ≤ {cheap:g}x)"
    m = re.fullmatch(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*", str(cfg.get("NIGHT_SPEND_HOURS", "1-6")))
    start, end = (int(m.group(1)) % 24, int(m.group(2)) % 24) if m else (1, 6)
    hour = datetime.now().hour
    inside = start <= hour < end if start < end else (hour >= start or hour < end)
    return f"gece penceresi {start:02d}:00–{end:02d}:00" if inside else ""


def claim_if_due() -> None:
    """Kesinleşmiş oturumdan sonra ertelenen faucet talebini bir kez başlatır (sonrasını periyodik deneme sürdürür)."""
    st = load_state()
    if not st.get("claim_due") or not st.get("faucet_online") or not INFERENCE_LOCK.acquire(blocking=False):
        return
    try:
        st["claim_due"] = False
        save_state(st)
        add_log("Kesinleşmiş oturum var; faucet isteniyor.")
        request_testnet_faucet()
    finally:
        INFERENCE_LOCK.release()
    check_testnet_and_balance()


def kfa_job() -> None:
    """Arka plan: bakiye düşükse faucet (saatte en çok 1), Oto açıksa harca. Aynı anda tek kopya çalışır."""
    if INFERENCE_LOCK.locked() or not KFA_JOB_LOCK.acquire(blocking=False):
        return
    try:
        cfg = get_cfg()
        per = clamp_num(cfg["KFA_PER_SESSION"], 0.1, 10, 0.8)
        retry_sdk_update_if_needed()
        refresh_balance()
        refresh_fee_multiplier()
        now = int(time.time())
        st = load_state()
        bal = parse_balance_float(st.get("last_balance", "0"))
        if (bal < per + 0.1 and st.get("faucet_online") and now - int(st.get("last_claim_attempt_ts", 0)) >= 3600
                and INFERENCE_LOCK.acquire(blocking=False)):
            try:
                request_testnet_faucet()
            finally:
                INFERENCE_LOCK.release()
            check_testnet_and_balance()
            bal = parse_balance_float(load_state().get("last_balance", "0"))
        periodic_faucet_try()
        bal = parse_balance_float(load_state().get("last_balance", "0"))
        if not _truthy(cfg["AUTO_SPEND_ENABLED"]):
            reason = night_spend_reason(cfg, load_state())
            if not reason:
                claim_if_due()
                return
            # Donuk bakiyeyle zarar sınırı işlemez: taze okuma yoksa bu tur harcama yok.
            if not refresh_balance():
                alert_balance_unreadable()
                return
            bal = parse_balance_float(load_state().get("last_balance", "0"))
            # Gecelik zarar sınırı: gece/ucuz-çarpan harcamaları günün ilk denemesindeki bakiyeden en çok N FLOP düşürebilir.
            limit = clamp_num(cfg.get("NIGHT_LOSS_LIMIT", "6"), 0.5, 50, 6)
            day = datetime.now().strftime("%Y-%m-%d")
            st = load_state()
            if st.get("night_key") != day:
                st.update({"night_key": day, "night_start_balance": bal, "night_loss_alerted": False})
                save_state(st)
            start_bal = float(st.get("night_start_balance", bal))
            one = clamp_num(cfg["KFA_MAX_PER_SESSION"], 0.1, 10, 1) + clamp_num(cfg["KFA_FEE_WORST"], 0, 20, 2.3)
            if bal - one < start_bal - limit:  # bir oturumun en kötü maliyeti sınırı aşacaksa başlama
                if not st.get("night_loss_alerted"):
                    msg = (f"Gecelik zarar sınırı aşıldı: bakiye {start_bal:.2f} → {bal:.2f} FLOP (sınır {limit:g}). "
                           f"Bu gece için deneme durduruldu.")
                    add_log(msg, "WARN")
                    send_windows_notification("FLOP: gece denemesi durdu", msg)
                    send_telegram(f"⚠️ FLOP {msg}")
                    st = load_state(); st["night_loss_alerted"] = True; save_state(st)
                claim_if_due()
                return
            cap_sessions = max(1, int((bal - (start_bal - limit)) // one))
            add_log(f"Gece modu harcama denemesi: {reason} (başlangıç {start_bal:.2f}, zarar sınırı {limit:g} FLOP, "
                    f"bu turda en çok {cap_sessions} oturum).")
        else:
            cap_sessions = None
        if bal >= per + 0.1:
            res = run_flop_inference(max_sessions=cap_sessions)
            if res.get("sessions", 0) > 0:
                # Hibe son hibeden beri ödenenin 2 katı (en az 10): gece payı sürerken istenmez, çünkü sıradaki talep
                # kfa'yı saatlerce meşgul edip kalan harcama turlarını engelliyordu. Pay bitince ya da pencere kapanınca istenir.
                st = load_state(); st["claim_due"] = True; save_state(st)
                if cap_sessions is None:
                    claim_if_due()
    except Exception as exc:
        add_log(f"kfa işi hatası: {exc}", "WARN")
    finally:
        KFA_JOB_LOCK.release()


UPSTREAM_CHECK_SEC = 3600
FAUCET_TRY_SEC = 6 * 3600


def check_upstream_kfa() -> None:
    """Saatte bir kriptolia/flop-agent main dalına bakar; çatal tabanımızdan (KFA_COMMIT.txt) yeni commit varsa haber verir."""
    st = load_state()
    now = int(time.time())
    if now - int(st.get("last_upstream_check_ts", 0)) < UPSTREAM_CHECK_SEC:
        return
    st["last_upstream_check_ts"] = now
    save_state(st)
    try:
        base = (KFA_DIR / "KFA_COMMIT.txt").read_text(encoding="utf-8").strip()
        # git ls-remote: GitHub API hız sınırına (429) takılmaz.
        res = subprocess.run(["git", "ls-remote", "https://github.com/kriptolia/flop-agent.git", "refs/heads/main"],
                             capture_output=True, text=True, timeout=60,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        sha = (res.stdout.split() or [""])[0]
        if not sha or sha.startswith(base):
            return
        ver = ""
        try:
            ver = requests.get(f"https://raw.githubusercontent.com/kriptolia/flop-agent/{sha}/package.json", timeout=20).json().get("version", "")
        except Exception:
            pass
        st = load_state()
        if st.get("upstream_new_sha") != sha[:7]:
            st["upstream_new_sha"] = sha[:7]
            st["upstream_new_version"] = ver
            save_state(st)
            msg = f"Kriptolia flop-agent yeni sürüm: {ver or '?'} (commit {sha[:7]}, bizim taban {base}). Birleştirme gerekiyor."
            add_log(msg, "WARN")
            send_windows_notification("kfa: yeni Kriptolia sürümü", msg)
    except Exception as exc:
        add_log(f"Kriptolia sürüm kontrolü başarısız: {exc}", "WARN")


def periodic_faucet_try() -> None:
    """6 saatte bir faucet'i dener (bakiye yüksek olsa da): hak açılmışsa kaçırılmasın. Red zararsızdır."""
    st = load_state()
    now = int(time.time())
    if not st.get("faucet_online") or now - int(st.get("last_claim_attempt_ts", 0)) < FAUCET_TRY_SEC:
        return
    if not INFERENCE_LOCK.acquire(blocking=False):
        return
    try:
        add_log("Periyodik faucet denemesi (6 saatte bir, en çok 30 dk).")
        request_testnet_faucet("30")
    finally:
        INFERENCE_LOCK.release()
    check_testnet_and_balance()


def worker_cycle() -> None:
    st = load_state()
    if not st.get("worker_enabled"):
        return
    if int(time.time()) - st.get("last_x_check_ts", 0) >= 1800:
        try:
            fetch_x_tweets(summarize=True)
        except Exception as exc:
            add_log(f"Otonom X kontrol hatası: {exc}", "WARN")
    try:
        check_upstream_kfa()
    except Exception as exc:
        add_log(f"Kriptolia kontrol hatası: {exc}", "WARN")
    try:
        refresh_chain_vouchers()
    except Exception as exc:
        add_log(f"Voucher okuma hatası: {exc}", "WARN")
    if not INFERENCE_LOCK.locked() and not KFA_JOB_LOCK.locked():
        threading.Thread(target=kfa_job, daemon=True).start()


def background_loop() -> None:
    while True:
        try:
            worker_cycle()
        except Exception as exc:
            add_log(f"Arka plan döngü hatası: {exc}", "ERROR")
        time.sleep(max(60, int(load_state().get("worker_interval_min", 15)) * 60))


# ---------------------------------------------------------------------------
# 6. Tek Ekran (No-Scroll 100vh) Profesyonel Web Arayüzü
# ---------------------------------------------------------------------------

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="tr" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FLOP Agent — Pro Kontrol Merkezi</title>
  <script src="https://cdn.tailwindcss.com/3.4.17"></script>
  <style>
    html, body { height: 100%; margin: 0; background: #070b14; color: #e2e8f0; font-family: system-ui, -apple-system, sans-serif; }
    .card { background: rgba(15, 23, 42, 0.88); border: 1px solid rgba(51, 65, 85, 0.65); border-radius: 14px; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
    ::-webkit-scrollbar { width: 5px; height: 5px; }
    ::-webkit-scrollbar-thumb { background: #334155; border-radius: 999px; }
  </style>
</head>
<body class="h-screen overflow-hidden flex flex-col p-3 gap-2.5">
<!-- FLOP_UI_CTRL_V5 -->
<style>
#flop-v5-shell{max-width:1600px;margin:10px auto 12px;padding:0 12px;display:grid;grid-template-columns:minmax(290px,1.05fr) minmax(360px,1.25fr) minmax(320px,1.15fr);gap:10px;align-items:stretch;font-family:Inter,system-ui,-apple-system,sans-serif}
@media(max-width:1280px){#flop-v5-shell{grid-template-columns:1fr}}
#flop-v5-hud{padding:11px 13px;border-radius:12px;border:1px solid rgba(51,65,85,.72);background:#0b111d;color:#cbd5e1;display:flex;flex-direction:column;justify-content:space-between;gap:8px}
#flop-v5-hud .v5-top{display:flex;justify-content:space-between;align-items:center;gap:8px}
#flop-v5-hud .v5-title{display:flex;align-items:center;gap:7px;font-size:12.5px;font-weight:600;color:#e2e8f0}
#flop-v5-hud .v5-tag{font-size:10.5px;padding:2px 7px;border-radius:6px;background:#111827;border:1px solid #334155;color:#94a3b8}
#flop-v5-hud .v5-grid{display:grid;grid-template-columns:repeat(4,minmax(70px,1fr));gap:6px}
#flop-v5-hud .v5-cell{padding:6px 8px;border-radius:8px;background:#0f172a;border:1px solid rgba(51,65,85,.55)}
#flop-v5-hud .v5-cell span{display:block;font-size:9.5px;text-transform:uppercase;letter-spacing:.03em;color:#64748b}
#flop-v5-hud .v5-cell strong{font-size:12.5px;font-weight:600;color:#e2e8f0}
#flop-v5-hud .v5-row{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:6px}
#flop-v5-hud .v5-grp{display:flex;flex-wrap:wrap;align-items:center;gap:5px}
#flop-v5-hud .v5-btn{appearance:none;border:1px solid #334155;background:#111827;color:#cbd5e1;padding:4px 8px;border-radius:6px;font-size:11px;font-weight:500;cursor:pointer}
#flop-v5-hud .v5-btn.active{border-color:#38bdf8;background:#0c2438;color:#7dd3fc}
#flop-v5-hud .v5-btn.save{border-color:#059669;background:#062e24;color:#6ee7b7}
#flop-v5-hud label{display:inline-flex;align-items:center;gap:3px;font-size:10.5px;color:#94a3b8}
#flop-v5-hud input[type=number]{width:52px;padding:3px 5px;border-radius:6px;border:1px solid #334155;background:#0f172a;color:#e2e8f0;font-size:11px}
.v5-slot-left{order:1;min-width:0}
.v5-slot-mid{order:2;min-width:0}
.v5-slot-right{order:3;min-width:0}
.v5-slot-left > *,.v5-slot-right > *{height:100%}
#v5-left{overflow:hidden}
#v5-left > *{display:flex!important;flex-direction:column!important;align-items:stretch!important;justify-content:center!important;gap:8px!important;height:100%!important;padding:11px 13px!important;box-sizing:border-box!important}
#v5-left > * > *{flex-wrap:wrap!important;max-width:100%!important;min-width:0!important;gap:5px!important}
#v5-left button,#v5-left a{white-space:nowrap!important;font-size:11px!important;padding:4px 8px!important}

</style>
<div id="flop-v5-shell">
  <div class="v5-slot-left" id="v5-left"></div>
  <section id="flop-v5-hud" class="v5-slot-mid">
    <div class="v5-top">
      <div class="v5-title"><span>G&#246;sterge &amp; Kontrol</span><span class="v5-tag" id="v5-badge">8B &middot; qwen3-8b</span></div>
      <span id="v5-msg" style="font-size:10.5px;color:#64748b;">Haz&#305;r</span>
    </div>
    <div class="v5-grid">
      <div class="v5-cell"><span>&#199;arpan</span><strong id="v5-mult">--</strong></div>
      <div class="v5-cell"><span>Kanal A&#231;ma</span><strong id="v5-open">--</strong></div>
      <div class="v5-cell"><span>&#304;ade Ek</span><strong id="v5-refund">--</strong></div>
      <div class="v5-cell"><span>50x Kilit</span><strong id="v5-gate">--</strong></div>
    </div>
    <div class="v5-row">
      <div class="v5-grp">
        <button type="button" class="v5-btn active" data-tier="8b" onclick="v5SetTier('8b')">8B</button>
        <button type="button" class="v5-btn" data-tier="16b" onclick="v5SetTier('16b')">16B</button>
        <button type="button" class="v5-btn" data-tier="32b" onclick="v5SetTier('32b')">32B</button>
      </div>
      <div class="v5-grp">
        <label>Per<input id="v5-per" type="number" step="0.1" value="0.8"></label>
        <label>Max<input id="v5-maxper" type="number" step="0.1" value="0.8"></label>
        <label>&#199;arp<input id="v5-lim" type="number" step="1" value="50"></label>
        <label title="Faucet ka&#231; dakika boyunca ~dakikada bir denensin (10-600)">Faucet dk<input id="v5-claim" type="number" step="10" value="240"></label>
        <label><input id="v5-auto" type="checkbox"> Oto</label>
        <button type="button" class="v5-btn save" onclick="v5Save()">Kaydet</button>
      </div>
    </div>
  </section>
  <div class="v5-slot-right" id="v5-right"></div>
</div>
<script>
const V5_LABELS={"8b":"8B \u00b7 qwen3-8b","16b":"16B \u00b7 qwen3-14b","32b":"32B \u00b7 qwen3-32b-fp8"};
function v5Dock(){
  if(window.innerWidth<=1280) return;
  const left=document.getElementById('v5-left'), right=document.getElementById('v5-right'), shell=document.getElementById('flop-v5-shell');
  if(!left||!right||!shell) return;
  const all=[...document.querySelectorAll('header,section,div')].filter(el=>!shell.contains(el)&&el.offsetParent!==null);
  const hdr=all.find(el=>/FLOP Agent Kontrol Merkezi/i.test(el.textContent)&&el.querySelector('button')&&el.textContent.length<900);
  const kpi=all.find(el=>/KALAN BAK/i.test(el.textContent)&&/SETTLED OTURUM/i.test(el.textContent)&&el.textContent.length<900);
  if(hdr && !left.contains(hdr)){ left.appendChild(hdr); hdr.style.margin='0'; }
  if(kpi && !right.contains(kpi)){
    right.appendChild(kpi); kpi.style.margin='0';
    kpi.style.display='grid'; kpi.style.gridTemplateColumns='repeat(3,minmax(95px,1fr))'; kpi.style.gap='6px';
  }
}
function v5MarkTier(t){
  document.querySelectorAll('#flop-v5-hud .v5-btn[data-tier]').forEach(b=>b.classList.toggle('active',b.dataset.tier===t));
  const el=document.getElementById('v5-badge'); if(el&&V5_LABELS[t]) el.textContent=V5_LABELS[t];
}
async function v5Refresh(){
  v5Dock();
  try{
    const r=await fetch('/api/status'); const j=await r.json();
    const logs=(j.state&&j.state.logs)||[];
    let mult=null,openC=null,refC=null;
    for(const row of logs){
      const m=String((row&&row.msg)||'');
      if(!mult){const x=m.match(/[çc]arpan[ıi] [şs]u an\s*([0-9]+(?:\.[0-9]+)?)x/i); if(x) mult=x[1];}
      if(!openC){const x=m.match(/kanal a[\u00e7c]ma\s*~?([0-9]+(?:\.[0-9]+)?)/i); if(x) openC=x[1];}
      if(!refC){const x=m.match(/iade\s*~?([0-9]+(?:\.[0-9]+)?)/i); if(x) refC=x[1];}
      if(mult&&openC&&refC) break;
    }
    const st=(j.state||{});
    if(typeof st.fee_multiplier==='number') mult=st.fee_multiplier;
    if(typeof st.fee_open_flop==='number') openC=st.fee_open_flop.toFixed(2);
    if(typeof st.fee_refund_flop==='number') refC=st.fee_refund_flop.toFixed(2);
    const cfg=(j.config||{});
    v5FillInputs(cfg);
    const lim=Number(cfg.FEE_MULTIPLIER_LIMIT||document.getElementById('v5-lim').value||50);
    document.getElementById('v5-mult').textContent=mult?mult+'x':'--';
    document.getElementById('v5-open').textContent=openC?openC+' FLOP':'--';
    document.getElementById('v5-refund').textContent=refC?refC+' FLOP':'--';
    const g=document.getElementById('v5-gate');
    const ok=mult!==null&&Number(mult)<=lim;
    document.querySelector('#v5-gate').previousElementSibling.textContent=lim+'x Kilit';
    g.textContent=mult===null?'--':(ok?'A\u00c7IK':'K\u0130L\u0130TL\u0130');
    g.style.color=ok?'#34d399':'#f87171';
    g.title='Panel sınırı '+lim+'x: kfa bu çarpanın üstünde kanal açmaz';
  }catch(e){}
}
let v5Dirty=false;
function v5FillInputs(cfg){
  const tier=(cfg.KFA_MODEL_TIER||'').toLowerCase();
  if(V5_LABELS[tier]) v5MarkTier(tier);
  else { document.querySelectorAll('#flop-v5-hud .v5-btn[data-tier]').forEach(b=>b.classList.remove('active')); const el=document.getElementById('v5-badge'); if(el) el.textContent='kfa varsayılan model'; }
  if(v5Dirty) return; // kullanıcı yazarken üzerine yazma
  const set=(id,v)=>{const el=document.getElementById(id); if(el&&v!==undefined&&v!==''&&document.activeElement!==el) el.value=v;};
  set('v5-per',cfg.KFA_PER_SESSION); set('v5-maxper',cfg.KFA_MAX_PER_SESSION); set('v5-lim',cfg.FEE_MULTIPLIER_LIMIT); set('v5-claim',cfg.KFA_CLAIM_RETRY_MIN);
  const a=document.getElementById('v5-auto');
  if(a&&cfg.AUTO_SPEND_ENABLED!==undefined) a.checked=['1','true','on','evet'].includes(String(cfg.AUTO_SPEND_ENABLED).toLowerCase());
}
['v5-per','v5-maxper','v5-lim','v5-claim','v5-auto'].forEach(id=>{const el=document.getElementById(id); if(el) el.addEventListener('input',()=>{v5Dirty=true; document.getElementById('v5-msg').textContent='Kaydedilmedi';});});
async function v5Post(payload){
  const msg=document.getElementById('v5-msg');
  msg.textContent='Kaydediliyor...'; msg.style.color='#64748b';
  try{
    const r=await fetch('/api/control',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const j=await r.json();
    if(!r.ok||!j.ok) throw new Error(j.error||('HTTP '+r.status));
    v5Dirty=false;
    v5FillInputs(j.config||{});
    msg.textContent='Kaydedildi ✓'; msg.style.color='#34d399';
  }catch(e){ msg.textContent='Hata: '+e.message; msg.style.color='#f87171'; }
  v5Refresh();
}
function v5SetTier(t){v5MarkTier(t); v5Post({model_tier:t});}
function v5Save(){
  v5Post({per_session:document.getElementById('v5-per').value,max_per_session:document.getElementById('v5-maxper').value,max_fee_multiplier:document.getElementById('v5-lim').value,claim_retry_min:document.getElementById('v5-claim').value,auto_spend:document.getElementById('v5-auto').checked?'1':'0'});
}
window.addEventListener('DOMContentLoaded',()=>setTimeout(v5Dock,150));
v5Refresh(); setInterval(v5Refresh,15000);
</script>
  <div id="toast" class="fixed bottom-3 right-3 z-50 hidden px-3.5 py-2 rounded-lg text-xs font-medium shadow-xl border"></div>

  <!-- Üst Bildirim Bandı (Önemli X Haberi veya KFA Güncellemesi) -->
  <div id="alert-banner" class="hidden shrink-0 px-3.5 py-2 rounded-xl border text-xs flex items-center justify-between gap-3">
    <div id="alert-text" class="truncate font-medium"></div>
    <button id="btn-alert-update" type="button" class="hidden shrink-0 px-2.5 py-1 rounded-lg bg-amber-500 text-slate-950 font-semibold text-[11px]">Şimdi Güncelle</button>
  </div>

  <!-- Başlık ve Ana Aksiyonlar -->
  <header class="card shrink-0 px-4 py-2.5 flex items-center justify-between gap-3">
    <div class="flex items-center gap-3 min-w-0">
      <div class="w-8 h-8 rounded-lg bg-gradient-to-br from-emerald-400 to-cyan-500 flex items-center justify-center font-bold text-slate-950 text-sm">F</div>
      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <h1 class="text-sm font-bold text-white truncate">FLOP Agent Kontrol Merkezi</h1>
          <span id="badge-kfa" class="px-2 py-0.5 rounded-full text-[10px] mono bg-slate-800 text-cyan-300 border border-slate-700">kfa: -</span>
          <span id="badge-env" class="px-2 py-0.5 rounded-full text-[10px] bg-slate-800 text-slate-300 border border-slate-700">AI: -</span>
        </div>
        <p id="sub-info" class="text-[11px] text-slate-400 mono truncate">Yükleniyor...</p>
      </div>
    </div>
    <div class="flex items-center gap-1.5 shrink-0">
      <button id="btn-worker" type="button" class="px-3 py-1.5 rounded-lg text-[11px] font-semibold bg-slate-800 text-slate-200 border border-slate-700">Motor: KAPALI</button>
      <button id="btn-faucet" type="button" class="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/40">Faucet</button>
      <button id="btn-spend" type="button" class="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-300 border border-indigo-500/40">Harcama</button>
      <button id="btn-x-fetch" type="button" class="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/40">X Analiz</button>
      <button id="btn-open-tc" type="button" class="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700">Technocore</button>
      <span id="ui-version-badge" class="px-2 py-1 rounded-lg text-[11px] mono bg-slate-900 text-emerald-300 border border-slate-700">v0.1.26</span>
      <button id="btn-kfa-update" type="button" class="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-300 border border-cyan-500/40" title="kfa yerel sürüm bilgisi (dış güncelleme kapalı)">kfa Sürüm</button>
      <button id="btn-restart-server" type="button" class="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/40">Yeniden Başlat</button>
      <button id="btn-refresh" type="button" class="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-slate-800 hover:bg-slate-700 text-white border border-slate-600">↻</button>
    </div>
  </header>

  <!-- 5 KPI Kartı -->
  <section class="shrink-0 grid grid-cols-5 gap-2.5">
    <div class="card px-3.5 py-2.5">
      <div class="text-[10px] uppercase tracking-wider text-slate-400">Kalan Bakiye</div>
      <div id="kpi-bal" class="text-lg font-bold text-white mono mt-0.5">0 FLOP</div>
      <div id="kpi-faucet" class="text-[10px] text-slate-400">Faucet: -</div>
      <div id="kpi-mult" class="text-[10px] text-slate-400">Çarpan: -</div>
    </div>
    <div class="card px-3.5 py-2.5 border-emerald-500/30">
      <div class="text-[10px] uppercase tracking-wider text-emerald-400">Toplam Voucher (Zincir)</div>
      <div id="kpi-voucher-chain" class="text-lg font-bold text-emerald-300 mono mt-0.5">-</div>
      <div id="kpi-voucher" class="text-[10px] text-slate-400">Tahmini: ~0 FLOP</div>
      <div id="kpi-paid" class="text-[10px] text-slate-400">Net Ödenen: 0 FLOP</div>
    </div>
    <div class="card px-3.5 py-2.5">
      <div class="text-[10px] uppercase tracking-wider text-slate-400">Settled Oturum</div>
      <div id="kpi-settled" class="text-lg font-bold text-cyan-300 mono mt-0.5">0</div>
      <div id="kpi-channels" class="text-[10px] text-slate-400">Toplam Kanal: 0</div>
    </div>
    <div class="card px-3.5 py-2.5">
      <div class="text-[10px] uppercase tracking-wider text-slate-400">Son 24 Saat</div>
      <div id="kpi-24h" class="text-lg font-bold text-indigo-300 mono mt-0.5">0 FLOP</div>
      <div id="kpi-24h-cnt" class="text-[10px] text-slate-400">0 oturum kesinleşti</div>
    </div>
    <div class="card px-3.5 py-2.5">
      <div class="text-[10px] uppercase tracking-wider text-slate-400">Bekleyen / İade</div>
      <div id="kpi-prep" class="text-lg font-bold text-amber-300 mono mt-0.5">0 / 0</div>
      <div id="kpi-upd" class="text-[10px] text-slate-400">Sürüm güncel</div>
    </div>
  </section>

  <!-- Ana İçerik (3 Sütun, Ekran İçi Scroll) -->
  <main class="flex-1 min-h-0 grid grid-cols-12 gap-2.5">
    <!-- Sol: Son Oturumlar (Journal) -->
    <div class="col-span-4 card flex flex-col min-h-0 overflow-hidden">
      <div class="shrink-0 px-3.5 py-2 border-b border-slate-800 flex items-center justify-between">
        <h2 class="text-xs font-semibold text-white">Son Oturumlar (Canlı Journal)</h2>
        <span class="text-[10px] text-slate-500 mono">UTC</span>
      </div>
      <div class="flex-1 overflow-y-auto p-2">
        <table class="w-full text-[11px] mono">
          <thead class="text-[10px] text-slate-500 border-b border-slate-800">
            <tr>
              <th class="text-left py-1 px-1">Saat</th>
              <th class="text-left py-1 px-1">Durum</th>
              <th class="text-right py-1 px-1">Ödenen</th>
              <th class="text-left py-1 px-1">Miner</th>
            </tr>
          </thead>
          <tbody id="tb-channels" class="divide-y divide-slate-800/60"></tbody>
        </table>
      </div>
    </div>

    <!-- Orta: X @flop_labs Türkçe Analiz -->
    <div class="col-span-4 card flex flex-col min-h-0 overflow-hidden">
      <div class="shrink-0 px-3.5 py-2 border-b border-slate-800 flex items-center justify-between">
        <h2 class="text-xs font-semibold text-white">@flop_labs Türkçe Analiz</h2>
        <button id="btn-x-login" type="button" class="text-[10px] px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 border border-slate-700">Chrome Giriş</button>
      </div>
      <div class="flex-1 overflow-y-auto p-3 space-y-2">
        <div id="x-summary" class="hidden p-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/25 text-[11px] text-emerald-100 whitespace-pre-wrap leading-relaxed"></div>
        <div id="x-list" class="space-y-1.5 text-[11px]"></div>
      </div>
    </div>

    <!-- Sağ: Canlı Sistem Günlüğü -->
    <div class="col-span-4 card flex flex-col min-h-0 overflow-hidden">
      <div class="shrink-0 px-3.5 py-2 border-b border-slate-800 flex items-center justify-between">
        <h2 class="text-xs font-semibold text-white">Canlı Sistem Günlüğü</h2>
        <span class="text-[10px] text-slate-500">15 sn oto-yenile</span>
      </div>
      <div id="log-box" class="flex-1 overflow-y-auto p-2.5 space-y-1 text-[10px] mono text-slate-300"></div>
    </div>
  </main>

  <!-- Technocore Modal -->
  <div id="tc-modal" class="hidden fixed inset-0 z-40 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
    <div class="card w-full max-w-xl p-4 space-y-3">
      <div class="flex items-center justify-between">
        <h3 class="text-sm font-semibold text-white">Technocore İmzalı Mesaj</h3>
        <button id="btn-close-tc" type="button" class="text-slate-400 hover:text-white text-sm px-2">✕</button>
      </div>
      <div class="flex items-center gap-2">
        <select id="tc-room" class="bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-xs mono text-emerald-300">
          <option value="lobby">/r/lobby</option>
          <option value="flop">/r/flop</option>
        </select>
        <button id="btn-tc-read" type="button" class="px-2.5 py-1 rounded-lg bg-slate-800 text-xs text-slate-200 border border-slate-700">Odayı Oku</button>
      </div>
      <pre id="tc-feed" class="bg-slate-950 border border-slate-800 rounded-xl p-2.5 h-36 overflow-y-auto text-[11px] mono text-slate-300 whitespace-pre-wrap"></pre>
      <textarea id="tc-input" rows="2" placeholder="Mesajınızı yazın veya AI ile taslak üretin..." class="w-full bg-slate-950 border border-slate-700 rounded-xl p-2 text-xs text-white"></textarea>
      <div class="flex items-center justify-between">
        <button id="btn-ai-draft" type="button" class="px-3 py-1.5 rounded-lg text-xs bg-indigo-500/20 text-indigo-300 border border-indigo-500/40">NVIDIA AI Taslak</button>
        <button id="btn-tc-send" type="button" class="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-emerald-500 text-slate-950">İmzalı Gönder</button>
      </div>
    </div>
  </div>

  <script>
    function toast(msg, err) {
      const el = document.getElementById('toast');
      el.textContent = msg;
      el.className = 'fixed bottom-3 right-3 z-50 px-3.5 py-2 rounded-lg text-xs font-medium shadow-xl border ' +
        (err ? 'bg-rose-950 border-rose-500 text-rose-100' : 'bg-slate-900 border-emerald-500 text-emerald-100');
      el.classList.remove('hidden');
      setTimeout(() => el.classList.add('hidden'), 3200);
    }

    async function api(path, body) {
      const opts = body !== undefined
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : { method: 'GET' };
      const r = await fetch(path, opts);
      const data = await r.json();
      if (!r.ok || data.error) throw new Error(data.error || ('HTTP ' + r.status));
      return data;
    }

    async function refreshUI() {
      try {
        const d = await api('/api/status');
        const st = d.state || {};
        const v = d.voucher || {};

        document.getElementById('sub-info').textContent =
          'Cüzdan: ' + d.wallet + '  ·  DID: ' + (d.did ? d.did.slice(0, 22) + '...' : '-');
        document.getElementById('badge-kfa').textContent =
          'kfa: ' + (st.kfa_local_commit || '-');
        { const m = /(\d+\.\d+\.\d+)/.exec(st.kfa_local_commit || ''); if (m) document.getElementById('ui-version-badge').textContent = 'v' + m[1]; }
        document.getElementById('badge-env').textContent = d.has_nvidia ? 'AI: Aktif' : 'AI: Anahtar Yok';

        // Worker Button
        const wb = document.getElementById('btn-worker');
        wb.textContent = st.worker_enabled ? 'Motor: AÇIK' : 'Motor: KAPALI';
        wb.className = st.worker_enabled
          ? 'px-3 py-1.5 rounded-lg text-[11px] font-semibold bg-emerald-500 text-slate-950'
          : 'px-3 py-1.5 rounded-lg text-[11px] font-semibold bg-slate-800 text-slate-200 border border-slate-700';

        // KPIs
        const rawBal = String(st.last_balance || '0').replace(/,/g, '').trim();
        let prettyBal = rawBal;
        if (/^\d{13,}$/.test(rawBal)) {
          prettyBal = (Number(BigInt(rawBal)) / 1e18).toFixed(4).replace(/\.?0+$/, '');
        }
        document.getElementById('kpi-bal').textContent = prettyBal + ' FLOP';
        document.getElementById('kpi-faucet').textContent = 'Faucet: ' + (st.faucet_online ? 'Çevrimiçi' : 'Kapalı/Bekliyor');
        {
          const m = st.fee_multiplier, lim = Number((d.config || {}).FEE_MULTIPLIER_LIMIT || 50);
          const el = document.getElementById('kpi-mult');
          if (typeof m === 'number') {
            const t = st.fee_multiplier_ts ? new Date(st.fee_multiplier_ts * 1000).toLocaleTimeString('tr-TR', {hour: '2-digit', minute: '2-digit'}) : '';
            el.textContent = 'Çarpan: ' + m + 'x (sınır ' + lim + 'x' + (t ? ', ' + t : '') + ')';
            el.className = 'text-[10px] ' + (m > lim ? 'text-rose-400' : (m > 20 ? 'text-amber-400' : 'text-emerald-400'));
          } else { el.textContent = 'Çarpan: -'; el.className = 'text-[10px] text-slate-400'; }
        }
        document.getElementById('kpi-voucher').textContent = 'Tahmini (panel): ~' + (v.est_voucher_flop || 0) + ' FLOP';
        {
          const vc = st.voucher_chain_flop, el = document.getElementById('kpi-voucher-chain');
          if (typeof vc === 'number') {
            const t = st.voucher_chain_ts ? new Date(st.voucher_chain_ts * 1000).toLocaleTimeString('tr-TR', {hour: '2-digit', minute: '2-digit'}) : '';
            el.textContent = vc.toFixed(2) + ' FLOP';
            el.title = (st.voucher_chain_mints || 0) + ' mint · flopscan ' + t;
          } else { el.textContent = '-'; }
        }
        document.getElementById('kpi-paid').textContent = 'Net Ödenen: ' + (v.total_paid_flop || 0) + ' FLOP';
        document.getElementById('kpi-settled').textContent = String(v.settled_count || 0);
        document.getElementById('kpi-channels').textContent = 'Toplam Kanal: ' + (v.total_channels || 0);
        document.getElementById('kpi-24h').textContent = (v.last_24h_paid_flop || 0) + ' FLOP';
        document.getElementById('kpi-24h-cnt').textContent = (v.last_24h_count || 0) + ' oturum kesinleşti';
        document.getElementById('kpi-prep').textContent = (v.prepared_count || 0) + ' / ' + (v.refunded_count || 0);
        document.getElementById('kpi-upd').textContent = st.kfa_update_available
          ? ('Yeni sürüm: ' + st.kfa_remote_commit)
          : (st.kfa_local_commit || 'yerel');

        // Top Alert Banner (Önemli X haberi veya yeni güncelleme)
        const banner = document.getElementById('alert-banner');
        const alertText = document.getElementById('alert-text');
        const alertBtn = document.getElementById('btn-alert-update');
        if (st.kfa_update_available) {
          banner.className = 'shrink-0 px-3.5 py-2 rounded-xl border border-amber-500/50 bg-amber-500/15 text-amber-200 text-xs flex items-center justify-between gap-3';
          alertText.textContent = 'Yeni KFA güncellemesi mevcut: ' + st.kfa_local_commit + ' → ' + st.kfa_remote_commit;
          alertBtn.classList.remove('hidden');
          banner.classList.remove('hidden');
        } else if (st.x_important_alert) {
          banner.className = 'shrink-0 px-3.5 py-2 rounded-xl border border-cyan-500/40 bg-cyan-500/10 text-cyan-200 text-xs flex items-center justify-between gap-3';
          alertText.textContent = 'Önemli Haber: ' + st.x_important_alert;
          alertBtn.classList.add('hidden');
          banner.classList.remove('hidden');
        } else {
          banner.classList.add('hidden');
        }

        // Journal Table
        const tb = document.getElementById('tb-channels');
        tb.innerHTML = '';
        (v.recent_channels || []).forEach(c => {
          const tr = document.createElement('tr');
          const sc = c.status === 'settled' ? 'text-emerald-400' : (c.status === 'prepared' ? 'text-amber-300' : 'text-rose-400');
          tr.innerHTML =
            '<td class="py-1.5 px-1 text-slate-400">' + c.created_at.slice(5) + '</td>' +
            '<td class="py-1.5 px-1 font-semibold ' + sc + '">' + c.status + '</td>' +
            '<td class="py-1.5 px-1 text-right text-slate-200">' + (c.paid > 0 ? c.paid : '-') + '</td>' +
            '<td class="py-1.5 px-1 text-slate-400 truncate max-w-[110px]">' + c.endpoint + '</td>';
          tb.appendChild(tr);
        });

        // X Summary & List
        const sumEl = document.getElementById('x-summary');
        if (st.x_ai_summary) {
          sumEl.textContent = st.x_ai_summary;
          const isFallback = /al\u0131namad\u0131|fallback|d\u00fc\u015f\u00fcnme notu/i.test(st.x_ai_summary);
          sumEl.classList.toggle("border-amber-500/40", isFallback);
          sumEl.classList.toggle("bg-amber-500/10", isFallback);
          sumEl.classList.remove('hidden');
        }
        const xList = document.getElementById('x-list');
        xList.innerHTML = '';
        (st.x_tweets || []).forEach(t => {
          const a = document.createElement('a');
          a.href = t.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
          a.className = 'block p-2 rounded-lg border ' + (t.important ? 'bg-amber-500/10 border-amber-500/35' : 'bg-slate-950/70 border-slate-800 hover:border-cyan-500/40');
          a.innerHTML = '<div class="text-[10px] text-slate-500 mono mb-0.5">' + (t.created_at || '').slice(0, 16) + (t.important ? ' · ÖNEMLİ' : '') + '</div><div class="text-slate-200"></div>';
          a.querySelector('div:last-child').textContent = t.text;
          xList.appendChild(a);
        });

        // Logs
        const lb = document.getElementById('log-box');
        lb.innerHTML = '';
        (st.logs || []).forEach(l => {
          const dEl = document.createElement('div');
          const c = l.level === 'ERROR' ? 'text-rose-400' : (l.level === 'WARN' ? 'text-amber-300' : 'text-slate-300');
          dEl.className = c;
          dEl.textContent = l.ts.slice(11) + ' [' + l.level + '] ' + l.msg;
          lb.appendChild(dEl);
        });
      } catch (e) {
        toast('Durum okunamadı: ' + e.message, true);
      }
    }

    document.getElementById('btn-worker').onclick = async () => {
      try { await api('/api/toggle-worker', {}); await refreshUI(); } catch (e) { toast(e.message, true); }
    };
    document.getElementById('btn-refresh').onclick = async () => {
      toast('Ağ ve bakiye yenileniyor...');
      try { await api('/api/check-network', {}); await refreshUI(); } catch (e) { toast(e.message, true); }
    };
    document.getElementById('btn-faucet').onclick = async () => {
      toast('Faucet talebi başlatıldı.');
      try { await api('/api/faucet', {}); await refreshUI(); } catch (e) { toast(e.message, true); }
    };
    document.getElementById('btn-spend').onclick = async () => {
      toast('Harcama oturumu başlatıldı.');
      try { await api('/api/inference', { prompt: '' }); await refreshUI(); } catch (e) { toast(e.message, true); }
    };
    document.getElementById('btn-x-fetch').onclick = async () => {
      toast('@flop_labs analiz ediliyor...');
      try { await api('/api/x-fetch', {}); await refreshUI(); toast('Türkçe analiz güncellendi.'); } catch (e) { toast(e.message, true); }
    };
    document.getElementById('btn-x-login').onclick = async () => {
      try { await api('/api/x-chrome-login', {}); toast('Chrome giriş penceresi açıldı.'); } catch (e) { toast(e.message, true); }
    };
    const doKfaUpdate = async () => {
      toast('KFA güncellemesi kontrol ediliyor...');
      try { const r = await api('/api/update-kfa', {}); await refreshUI(); toast(r.message || 'Güncelleme tamam.'); }
      catch (e) { toast(e.message, true); }
    };
    document.getElementById('btn-kfa-update').onclick = doKfaUpdate;
    document.getElementById('btn-alert-update').onclick = async () => {
      if (document.getElementById('btn-alert-update').textContent === 'Yeniden Başlat') {
        await doRestartServer();
      } else {
        await doKfaUpdate();
      }
    };
    const doRestartServer = async () => {
      try {
        await api('/api/restart', {});
      } catch (e) { toast(e.message || 'Yeniden başlatılamadı', true); return; }
      toast('Sunucu yeniden başlatılıyor, hazır olunca sayfa yenilenecek...');
      const t0 = Date.now();
      await new Promise(r => setTimeout(r, 3000));
      while (Date.now() - t0 < 60000) {
        try { const r = await fetch('/api/status', {cache: 'no-store'}); if (r.ok) { window.location.reload(); return; } } catch (e) {}
        await new Promise(r => setTimeout(r, 1500));
      }
      toast('Sunucu 60 sn içinde açılmadı; görev günlüğüne bakın.', true);
    };
    document.getElementById('btn-restart-server').onclick = doRestartServer;

    // Modal
    document.getElementById('btn-open-tc').onclick = () => document.getElementById('tc-modal').classList.remove('hidden');
    document.getElementById('btn-close-tc').onclick = () => document.getElementById('tc-modal').classList.add('hidden');
    document.getElementById('btn-tc-read').onclick = async () => {
      const room = document.getElementById('tc-room').value;
      try { const r = await api('/api/tc-read?room=' + encodeURIComponent(room)); document.getElementById('tc-feed').textContent = (r.lines || []).join('\n'); }
      catch (e) { toast(e.message, true); }
    };
    document.getElementById('btn-ai-draft').onclick = async () => {
      try { const r = await api('/api/ai-draft', { context: document.getElementById('tc-feed').textContent.slice(-800) }); document.getElementById('tc-input').value = r.draft; }
      catch (e) { toast(e.message, true); }
    };
    document.getElementById('btn-tc-send').onclick = async () => {
      const room = document.getElementById('tc-room').value;
      const text = document.getElementById('tc-input').value.trim();
      if (!text) return toast('Mesaj boş olamaz.', true);
      try { await api('/api/tc-send', { room, text }); document.getElementById('tc-input').value = ''; toast('Gönderildi.'); }
      catch (e) { toast(e.message, true); }
    };

    refreshUI();
    setInterval(refreshUI, 15000);
  </script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# 7. HTTP Sunucu Uç Noktaları
# ---------------------------------------------------------------------------

# === UI_VERSION_RESTART_PATCH_V1 ===
PANEL_GUIDE_VERSION = "0.1.26 (19 Ara 2026)"

def get_panel_version_info() -> dict:
    commit_file = KFA_DIR / "KFA_COMMIT.txt"
    local_commit = commit_file.read_text(encoding="utf-8").strip() if commit_file.exists() else "unknown"
    try:
        server_mtime = int(Path(__file__).stat().st_mtime)
    except Exception:
        server_mtime = 0
    return {
        "guide_version": PANEL_GUIDE_VERSION,
        "local_commit": local_commit,
        "server_mtime": server_mtime,
    }

def trigger_self_restart() -> None:
    """Pencere açmadan yeniden başlatır: portu bırakır, zamanlanmış görevi (Görev Zamanlayıcı servisi) çalıştırır, çıkar.
    Alt süreç kullanılmaz; görev ortamı alt süreçleri sunucuyla birlikte kapatabiliyor."""
    global RESTART_REQUESTED

    def _do_restart():
        time.sleep(0.5)  # yanıt tarayıcıya ulaşsın
        if HTTP_SERVER is not None:
            HTTP_SERVER.shutdown()  # main() döngüden çıkar, portu kapatır ve görevi çalıştırır
        else:
            os._exit(0)
    RESTART_REQUESTED = True
    threading.Thread(target=_do_restart, daemon=True).start()


def run_restart_task() -> None:
    try:
        r = subprocess.run(["schtasks", "/run", "/tn", "FLOP Agent Server"], capture_output=True, text=True,
                           timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
        if r.returncode != 0:
            add_log(f"Yeniden başlatma görevi çalışmadı: {(r.stderr or r.stdout).strip()[:160]}", "ERROR")
    except Exception as exc:
        add_log(f"Yeniden başlatma hatası: {exc}", "ERROR")


def panel_config() -> dict:
    cfg = get_cfg()
    tier = cfg["KFA_MODEL_TIER"].lower()
    if tier not in MODEL_TIERS:
        tier = next((k for k, v in MODEL_TIERS.items() if v == cfg["KFA_MODEL"]), "")
    return {
        "KFA_MODEL_TIER": tier,
        "KFA_MODEL": cfg["KFA_MODEL"],
        "KFA_PER_SESSION": cfg["KFA_PER_SESSION"],
        "KFA_MAX_PER_SESSION": cfg["KFA_MAX_PER_SESSION"],
        "KFA_MAX_SESSIONS": cfg["KFA_MAX_SESSIONS"],
        "FEE_MULTIPLIER_LIMIT": cfg["FEE_MULTIPLIER_LIMIT"],
        "AUTO_SPEND_ENABLED": cfg["AUTO_SPEND_ENABLED"],
        "NIGHT_SPEND_ENABLED": cfg["NIGHT_SPEND_ENABLED"],
        "NIGHT_SPEND_HOURS": cfg["NIGHT_SPEND_HOURS"],
        "CHEAP_FEE_MULT": cfg["CHEAP_FEE_MULT"],
        "KFA_CLAIM_RETRY_MIN": cfg["KFA_CLAIM_RETRY_MIN"],
        "KFA_MAX_TOKENS": cfg["KFA_MAX_TOKENS"],
        "KFA_TURNS": cfg["KFA_TURNS"],
        "KFA_REFUND_RESERVE": cfg["KFA_REFUND_RESERVE"],
        "KFA_FEE_WORST": cfg["KFA_FEE_WORST"],
    }


def handle_control(body: dict) -> dict:
    """Panel ayarlarını doğrular ve panel_ayarlar.json'a yazar; bir sonraki kfa çalıştırmasında geçerli olur."""
    updates: dict[str, str] = {}
    tier = str(body.get("model_tier", "")).strip().lower()
    if tier:
        if tier not in MODEL_TIERS:
            raise ValueError(f"Geçersiz model: {tier}")
        updates["KFA_MODEL_TIER"] = tier
        updates["KFA_MODEL"] = MODEL_TIERS[tier]
    cur = panel_config()
    if "per_session" in body or "max_per_session" in body:
        per = clamp_num(body.get("per_session", cur["KFA_PER_SESSION"]), 0.1, 10, 0.8)
        max_per = clamp_num(body.get("max_per_session", cur["KFA_MAX_PER_SESSION"]), 0.1, 10, 0.8)
        max_per = max(max_per, per)
        updates["KFA_PER_SESSION"] = f"{per:g}"
        updates["KFA_MAX_PER_SESSION"] = f"{max_per:g}"
    if "max_sessions" in body:
        updates["KFA_MAX_SESSIONS"] = str(int(clamp_num(body["max_sessions"], 1, 50, 10)))
    if "max_fee_multiplier" in body:
        updates["FEE_MULTIPLIER_LIMIT"] = f"{clamp_num(body['max_fee_multiplier'], 1, 100, 50):g}"
    if "claim_retry_min" in body:
        updates["KFA_CLAIM_RETRY_MIN"] = str(int(clamp_num(body["claim_retry_min"], 10, 600, 240)))
    if "auto_spend" in body:
        updates["AUTO_SPEND_ENABLED"] = "1" if str(body["auto_spend"]).strip().lower() in ("1", "true", "on", "evet") else "0"
    if updates:
        saved = load_panel_settings()
        saved.update(updates)
        tmp = SETTINGS_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(SETTINGS_PATH)
        add_log("Panel ayarı kaydedildi: " + ", ".join(f"{k}={v}" for k, v in updates.items()))
    return {"ok": True, "updates": updates, "config": panel_config()}

class FlopHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def send_json(self, payload: dict, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        return json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if parsed.path == "/api/status":
            cfg = get_cfg()
            did_val = ""
            try:
                _, did_val = load_did_json(cfg["DID_FILE"])
            except Exception:
                did_val = ""
            self.send_json({
                "env_exists": ENV_PATH.exists(),
                "has_nvidia": bool(cfg["NVIDIA_API_KEY"]),
                "wallet": cfg["WALLET_ADDRESS"],
                "did": did_val,
                "voucher": get_voucher_stats(cfg["WALLET_ADDRESS"]),
                "panel_version": get_panel_version_info(),
                "config": panel_config(),
                "kfa_busy": INFERENCE_LOCK.locked() or KFA_JOB_LOCK.locked(),
                "restart_required": load_state().get("restart_required") is True,
                "state": load_state(),
            })
            return

        if parsed.path == "/api/tc-read":
            room = parsed.query.split("room=", 1)[1].split("&", 1)[0] if "room=" in parsed.query else "lobby"
            try:
                self.send_json({"ok": True, "room": room, "lines": tc_read_room(room or "lobby", 25)})
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
            return

        self.send_json({"error": "Bulunamadı"}, 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            body = self.read_json_body()
            if parsed.path == "/api/toggle-worker":
                st = load_state()
                st["worker_enabled"] = not bool(st.get("worker_enabled"))
                save_state(st)
                add_log("Otonom Puan Motoru " + ("BAŞLATILDI" if st["worker_enabled"] else "DURDURULDU"))
                self.send_json({"ok": True, "worker_enabled": st["worker_enabled"]})
                return

            if parsed.path == "/api/update-cli":
                self.send_json(update_flop_cli())
                return

            if parsed.path == "/api/restart":
                if INFERENCE_LOCK.locked():
                    raise RuntimeError("kfa işlemi sürüyor (kanal açık olabilir); bitince yeniden başlatın.")
                add_log("Arayüzden yeniden başlatma istendi.", "WARN")
                trigger_self_restart()
                self.send_json({"ok": True, "message": "Sunucu yeniden başlatılıyor..."})
                return

            if parsed.path == "/api/update-kfa":
                info = kfa_local_info()
                self.send_json({"ok": True, "message": f"kfa projenin kendi kodu ({info['local']}); dış güncelleme kapalı."})
                return

            if parsed.path == "/api/check-network":
                self.send_json({"ok": True, **check_testnet_and_balance()})
                return

            if parsed.path == "/api/faucet":
                if not INFERENCE_LOCK.acquire(blocking=False):
                    raise RuntimeError("kfa işlemi sürüyor; bitince tekrar deneyin.")

                def _claim():
                    try:
                        request_testnet_faucet()
                    except Exception as exc:
                        add_log(f"Faucet hatası: {exc}", "WARN")
                    finally:
                        INFERENCE_LOCK.release()
                threading.Thread(target=_claim, daemon=True).start()
                self.send_json({"ok": True, "started": True})
                return

            if parsed.path == "/api/tc-send":
                self.send_json(tc_send_signed(str(body.get("room", "lobby")), str(body.get("text", ""))))
                return

            if parsed.path == "/api/x-chrome-login":
                self.send_json(launch_x_chrome_login())
                return

            if parsed.path == "/api/x-fetch":
                self.send_json({"ok": True, **fetch_x_tweets(summarize=True)})
                return

            if parsed.path == "/api/ai-draft":
                draft = nvidia_chat(
                    f"Technocore odasındaki son mesajlar:\n{body.get('context', '')}\n\n"
                    "Tek cümlelik, doğal İngilizce bir yanıt taslağı yaz.",
                    system_prompt="You are a concise AI agent on Technocore Chat.",
                )
                self.send_json({"ok": True, "draft": single_line_sweep(draft)})
                return

            if parsed.path == "/api/control":
                self.send_json(handle_control(body if isinstance(body, dict) else {}))
                return
            if parsed.path == "/api/inference":
                if INFERENCE_LOCK.locked():
                    raise RuntimeError("Zaten devam eden bir kfa işlemi var.")
                prompt = str(body.get("prompt", "")).strip()
                try:
                    want = int(body.get("sessions")) if body.get("sessions") not in (None, "") else None
                except (TypeError, ValueError):
                    want = None
                def _spend():
                    try:
                        run_flop_inference(prompt, max_sessions=want)
                    except Exception as exc:
                        add_log(f"Harcama başlatılamadı: {exc}", "WARN")
                threading.Thread(target=_spend, daemon=True).start()
                self.send_json({"ok": True, "started": True})
                return

            self.send_json({"error": "Geçersiz uç nokta"}, 404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 500)


class ExclusiveHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self) -> None:
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main() -> None:
    global HTTP_SERVER
    port = int(get_cfg()["PORT"])
    try:
        server = ExclusiveHTTPServer(("127.0.0.1", port), FlopHandler)
    except OSError:
        sys.exit(0)
    HTTP_SERVER = server
    PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    add_log(f"FLOP Pro Panel http://127.0.0.1:{port} adresinde başlatıldı (kfa yerel çatal, dış güncelleme kapalı).")
    kfa_local_info()
    threading.Thread(target=background_loop, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    if RESTART_REQUESTED:
        add_log("Port bırakıldı; yeni kopya zamanlanmış görevle başlatılıyor.")
        run_restart_task()
        os._exit(0)


if __name__ == "__main__":
    main()

