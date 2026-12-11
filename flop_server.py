"""FLOP Testnet Yerel Kontrol Paneli & Otonom Ajan Sunucusu (Windows).

Tek dosya yerel sunucu + basit 1-tık web arayüzü (http://127.0.0.1:8787):
- `admin.env` dosyasından NVIDIA_API_KEY, X_BEARER_TOKEN ve cüzdan/keystore ayarlarını okur.
- `did.json` (Ed25519 did:key) ile doğrudan arayüzden Technocore Chat'e imzalı mesaj gönderir.
- Kayıtlı Chrome profili + resmi kaynaklardan `@flop_labs` gelişmelerini çeker; NVIDIA NIM API ile Türkçe özetler.
- Arka planda çalışan Otonom Puan Motoru: Testnet faucet'ten günlük 10 $FLOP talep eder,
  bakiyede >= 4,0 $FLOP olduğunda canlı miner seçiciden (/pick) en müsait miner'ı alıp
  `flop session run --via force` ile doğrudan zincir üstü oturum kapatarak Agent Voucher kazanır.
- `start_hidden.vbs` / `start_silent_boot.vbs` ile arka planda penceresiz (gizli) çalışır.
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
X_API_BASE = "https://api.x.com/2"

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
ED25519_MULTICODEC_PREFIX = b"\xed\x01"
SWEEP_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Zl", "Zp"}

STATE_LOCK = threading.Lock()
CHROME_LOCK = threading.Lock()
INFERENCE_LOCK = threading.Lock()
CHROME_PROFILE_DIR = BASE_DIR / "chrome_x_profile"
KFA_DIR = BASE_DIR / "kfa"            # github.com/kriptolia/flop-agent (sabit commit: kfa/KFA_COMMIT.txt)
KFA_HOME = BASE_DIR / "kfa_state"     # kfa kanal/faucet kayıt defteri (paylaşma)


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


def get_cfg() -> dict[str, str]:
    file_env = load_env_file(ENV_PATH)

    def pick(*names: str, default: str = "") -> str:
        for n in names:
            if file_env.get(n):
                return file_env[n]
            if os.environ.get(n):
                return os.environ[n]
        return default

    return {
        "WALLET_ADDRESS": pick("WALLET_ADDRESS", "FLOP_WALLET", default=""),
        "DID_FILE": pick("DID_FILE", default="did.json"),
        "KEYSTORE_FILE": pick("KEYSTORE_FILE", default="wallet-keystore.json"),
        "FLOP_KEYSTORE_PASSWORD": pick("FLOP_KEYSTORE_PASSWORD", "KEYSTORE_PASSWORD", default=""),
        "FLOP_RPC": pick("FLOP_RPC", default="wss://testnet.flop.network"),
        "FLOP_RPC_TIMEOUT_MS": pick("FLOP_RPC_TIMEOUT_MS", default="45000"),
        "KFA_PER_SESSION": pick("KFA_PER_SESSION", default="0.9"),
        "KFA_MAX_PER_SESSION": pick("KFA_MAX_PER_SESSION", default="1"),
        "KFA_MAX_SESSIONS": pick("KFA_MAX_SESSIONS", default="10"),
        "KFA_MODEL": pick("KFA_MODEL", default=""),
        "KFA_CLAIM_RETRY_MIN": pick("KFA_CLAIM_RETRY_MIN", default="30"),
        "NVIDIA_API_KEY": pick("NVIDIA_API_KEY", "NVAPI_KEY", "NVIDIA_NIM_API_KEY"),
        "NVIDIA_MODEL": pick("NVIDIA_MODEL", default="nvidia/nemotron-3.5-lightning-30b-a3b"),
        "X_BEARER_TOKEN": pick("X_BEARER_TOKEN", "TWITTER_BEARER_TOKEN", "X_API_BEARER_TOKEN"),
        "X_TARGET_USERNAME": pick("X_TARGET_USERNAME", default="flop_labs").lstrip("@"),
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
    st["logs"] = st["logs"][:80]
    save_state(st)


# ---------------------------------------------------------------------------
# 2. Ed25519 DID İmzalama & Technocore Chat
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
# 3. NVIDIA API & X (@flop_labs) Takip
# ---------------------------------------------------------------------------

def nvidia_chat(prompt: str, system_prompt: str = "Kısa, net ve Türkçe yanıt ver.") -> str:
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
    if "gemma-3" in model:
        messages = [{"role": "user", "content": f"{system_prompt}\n\n{prompt}"}]
    else:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0.5,
        "max_tokens": 1024,
        "stream": False,
    }
    resp = requests.post(NVIDIA_BASE_URL, headers=headers, json=body, timeout=60)
    if not resp.ok:
        raise RuntimeError(f"NVIDIA API HTTP {resp.status_code} ({model}): {resp.text[:240]}")
    data = resp.json()
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    content = (msg.get("content") or "").strip()
    content = re.sub(r"<\|channel>thought[\s\S]*?<channel\|>", "", content).strip()
    if not content:
        content = (msg.get("reasoning_content") or "").strip()
    if not content:
        raise RuntimeError(f"NVIDIA API boş yanıt döndürdü ({model}).")
    return content


def launch_x_chrome_login() -> dict:
    """Kalıcı chrome_x_profile klasörüyle görünür Chrome açar; kullanıcı 1 kez X'e giriş yapıp pencereyi kapatır."""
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


def fetch_x_via_chrome(username: str = "flop_labs") -> list[dict]:
    """Kayıtlı chrome_x_profile oturumuyla arka planda gizli (headless) Chrome açıp son X gönderilerini okur."""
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
            ctx.close()
        for idx, item in enumerate(raw_items or []):
            tweets.append({
                "id": f"chrome-{idx}-{item.get('created_at','')}",
                "created_at": item.get("created_at", "")[:16],
                "text": f"[@{username}] " + item.get("text", ""),
                "url": item.get("url") or f"https://x.com/{username}",
            })
    finally:
        CHROME_LOCK.release()
    return tweets


def fetch_free_official_updates() -> list[dict]:
    """Resmi FLOP kaynaklarını (Testnet sayfası + GitHub sürümleri) çeker."""
    updates: list[dict] = []
    try:
        r = requests.get("https://flop.finance/testnet/", timeout=15)
        if r.ok:
            plain = re.sub(r"<[^>]+>", " ", r.text)
            plain = re.sub(r"\s+", " ", plain).strip()
            updates.append({
                "id": "flop-testnet-portal",
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M"),
                "text": "[FLOP Testnet Portalı] " + plain[:450],
                "url": "https://flop.finance/testnet/#flop-testnet-is-live",
            })
    except Exception:
        pass
    try:
        gh = requests.get(
            "https://api.github.com/repos/flop-labs/network/releases?per_page=5",
            headers={"Accept": "application/vnd.github+json"},
            timeout=15,
        )
        if gh.ok:
            for rel in gh.json()[:5]:
                updates.append({
                    "id": str(rel.get("id", "")),
                    "created_at": (rel.get("published_at") or "")[:16],
                    "text": f"[GitHub Release] {rel.get('tag_name', '')} — {rel.get('name', '')}: {(rel.get('body') or '')[:180]}",
                    "url": rel.get("html_url", "https://github.com/flop-labs/network/releases"),
                })
    except Exception:
        pass
    return updates


def fetch_x_tweets(summarize: bool = True) -> dict:
    cfg = get_cfg()
    username = cfg["X_TARGET_USERNAME"]
    formatted: list[dict] = []

    try:
        chrome_tweets = fetch_x_via_chrome(username)
        if chrome_tweets:
            formatted.extend(chrome_tweets)
            add_log(f"Gizli Chrome ile @{username} üzerinden {len(chrome_tweets)} gönderi okundu.")
    except Exception as exc:
        add_log(f"Chrome X okuma uyarısı: {exc}", "WARN")

    formatted.extend(fetch_free_official_updates())

    summary = ""
    if summarize and formatted and cfg["NVIDIA_API_KEY"]:
        joined = "\n".join(f"- [{t['created_at'][:16]}] {t['text']}" for t in formatted[:5])
        try:
            summary = nvidia_chat(
                f"Aşağıdaki @{username} X gönderilerini FLOP Testnet airdrop/faucet/voucher açısından 3 kısa maddede özetle:\n{joined}"
            )
        except Exception as exc:
            summary = f"NVIDIA özet hatası: {exc}"

    st = load_state()
    prev_ids = {t.get("id") for t in st.get("x_tweets", [])}
    critical_kw = ("faucet", "scored", "voucher", "live", "open", "cli", "release", "mainnet")
    for t in formatted:
        if t.get("id") not in prev_ids and t.get("text", "").startswith("[@"):
            low = t["text"].lower()
            if any(k in low for k in critical_kw):
                send_windows_notification(f"Yeni @{username} Duyurusu", t["text"][:150])
                break
    st["x_tweets"] = formatted
    st["x_ai_summary"] = summary
    st["last_x_check_ts"] = int(time.time())
    save_state(st)
    add_log(f"X @{username} son {len(formatted)} gönderi çekildi.")
    return {"tweets": formatted, "summary": summary}


# ---------------------------------------------------------------------------
# 4. FLOP CLI (Faucet, Bakiye, Ağ Durumu) & Doğrudan Miner Session Inference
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


def send_windows_notification(title: str, message: str) -> None:
    """Windows masaüstüne ek paket gerektirmeden bildirim balonu gönderir."""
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
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            creationflags=flags,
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
    """CLI çıktısı içinde RPC uyarı satırları olsa bile JSON nesnesini ayıklar."""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except Exception:
        return None


def update_flop_cli() -> dict:
    """@flop-labs/cli paketini en son sürüme günceller ve yeni sürümü döner."""
    npm_bin = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm_bin:
        raise RuntimeError("npm bulunamadı. Node.js kurulu olmalıdır.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        [npm_bin, "install", "-g", "@flop-labs/cli@latest"],
        capture_output=True,
        text=True,
        timeout=180,
        creationflags=flags,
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
    rpc_to = cfg["FLOP_RPC_TIMEOUT_MS"]
    ok_bal, bal_out = run_flop_cli(
        ["--network", "testnet", "--rpc-timeout", rpc_to, "--rpc", cfg["FLOP_RPC"], "balance", cfg["WALLET_ADDRESS"], "--json"],
        timeout=60,
    )

    faucet_online = False
    try:
        # /health 'ready' kuyruk doluyken false döner; kfa da /limits'e bakar, meşguliyeti kendisi yönetir.
        fl = requests.get("https://faucet.flop.network/limits", timeout=10)
        if fl.ok:
            faucet_online = (fl.json().get("faucet") or {}).get("status") == "open"
    except Exception:
        pass

    # Miner seçimini artık kfa (Kriptolia FLOP Agent) her oturumda kendisi yapıyor.
    miner_ready = (KFA_DIR / "kfa.mjs").exists() and (KFA_DIR / "node_modules").exists()
    picker_models: list[str] = []

    st = load_state()
    if ok_bal:
        parsed_bal = extract_json_object(bal_out)
        if parsed_bal and "free" in parsed_bal:
            st["last_balance"] = str(parsed_bal["free"])
        else:
            for line in bal_out.splitlines():
                if "free" in line.lower():
                    parts = line.split()
                    if len(parts) >= 2:
                        st["last_balance"] = parts[-1]
    was_online = bool(st.get("faucet_online", False))
    st["faucet_online"] = faucet_online
    if faucet_online and not was_online:
        add_log("FAUCET ÇEVRİMİÇİ OLDU! Testnet 10 $FLOP talebi hazır.", "INFO")
    st["proxy_online"] = miner_ready
    save_state(st)
    return {
        "balance_ok": ok_bal,
        "balance_raw": bal_out,
        "faucet_online": faucet_online,
        "proxy_online": miner_ready,
        "proxy_models": picker_models,
    }


KFA_LOG_MARKERS = ("Özet", "Tamam ✓", "Faucet", "faucet", "Bakiye yetersiz", "miner yok", "Hata", "HATA",
                   "sınır", "İade", "iade", "kesinleşmedi", "Bakiye:")


SPEC_ERROR_MARKERS = ("Unsupported runtime spec version", "qualified spec versions", "yeni ağla çalışamıyor", "Aracı güncelle")
SDK_REPAIR_COOLDOWN = 3600
CRITICAL_STREAK_ALERT = 3


def find_node_bin() -> str | None:
    """node.exe: önce PATH, sonra standart kurulum yolu (sunucu PATH'siz ortamda başlarsa diye)."""
    node_bin = shutil.which("node") or shutil.which("node.exe")
    if node_bin:
        return node_bin
    for cand in (Path(os.environ.get("NODE_EXE", "")) if os.environ.get("NODE_EXE") else None,
                 Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "node.exe",
                 Path(r"C:\Program Files\nodejs\node.exe")):
        if cand and cand.exists():
            return str(cand)
    return None


def node_env(base: dict | None = None) -> dict:
    """Alt süreçlerin (npm.cmd, flop.cmd) node'u bulabilmesi için node klasörünü PATH başına ekler."""
    env = dict(base if base is not None else os.environ)
    node_bin = find_node_bin()
    if node_bin:
        node_dir = str(Path(node_bin).parent)
        if node_dir.lower() not in env.get("PATH", "").lower():
            env["PATH"] = node_dir + os.pathsep + env.get("PATH", "")
    return env


def kill_process_tree(pid: int) -> None:
    """Zaman aşımında node ve alt süreçlerini (miner bağlantıları vb.) toptan kapatır."""
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
    except Exception:
        pass


def repair_flop_sdk() -> bool:
    """kfa içindeki @flop-labs/sdk ve global CLI'yi en son sürüme çeker (spec version hatası için)."""
    npm_bin = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm_bin:
        node_bin = find_node_bin()
        cand = Path(node_bin).parent / "npm.cmd" if node_bin else None
        npm_bin = str(cand) if cand and cand.exists() else None
    if not npm_bin:
        add_log("Oto-Onarım: npm bulunamadı.", "ERROR")
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    env = node_env()
    results = []
    for args, cwd in ((["install", "@flop-labs/sdk@latest", "--ignore-scripts"], KFA_DIR),
                      (["install", "-g", "@flop-labs/cli@latest", "--ignore-scripts"], BASE_DIR)):
        try:
            proc = subprocess.run([npm_bin, *args], cwd=str(cwd), env=env, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=600, creationflags=flags,
                                  check=False, stdin=subprocess.DEVNULL)
            ok = proc.returncode == 0
            if not ok:
                err = (proc.stderr or proc.stdout or "").strip().splitlines()
                add_log(f"Oto-Onarım: npm {' '.join(args[:2])} başarısız: {(err[-1] if err else '?')[:160]}", "ERROR")
        except Exception as exc:
            ok = False
            add_log(f"Oto-Onarım: npm {' '.join(args[:2])} hatası: {exc}", "ERROR")
        results.append(ok)
    if all(results):
        add_log("Oto-Onarım: @flop-labs/sdk ve CLI güncellendi", "INFO")
        send_windows_notification("FLOP Oto-Onarım", "@flop-labs/sdk ve CLI güncellendi; kfa komutu yeniden deneniyor.")
    return results[0]  # SDK güncellendiyse kfa yeniden denemeye değer


def record_kfa_result(command: str, ok: bool, out: str) -> None:
    """Art arda kritik hataları sayar; eşikte masaüstü bildirimi + state.last_critical_error."""
    spec_err = any(m in out for m in SPEC_ERROR_MARKERS)
    critical = spec_err or bool(re.search(r"\b403\b", out)) or "zaman aşımına uğradı" in out or "bulunamadı" in out
    st = load_state()
    if not critical:
        if ok and st.get("kfa_critical_streak"):
            st["kfa_critical_streak"] = 0
            save_state(st)
        return
    st["kfa_critical_streak"] = int(st.get("kfa_critical_streak", 0)) + 1
    if spec_err and st.get("last_sdk_repair_ts"):
        st["spec_error_after_repair"] = int(st.get("spec_error_after_repair", 0)) + 1
    line = next((ln.strip() for ln in out.splitlines()
                 if any(m in ln for m in (*SPEC_ERROR_MARKERS, "403", "zaman aşımı", "bulunamadı"))), out[-200:])
    streak = st["kfa_critical_streak"]
    spec_streak = int(st.get("spec_error_after_repair", 0))
    alert = streak % CRITICAL_STREAK_ALERT == 0 or (spec_err and spec_streak and spec_streak % CRITICAL_STREAK_ALERT == 0)
    if alert:
        st["last_critical_error"] = {"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "command": command,
                                     "streak": streak, "message": line[:300]}
    save_state(st)
    if alert:
        add_log(f"KRİTİK: kfa {command} art arda {streak} kez hata verdi: {line[:160]}", "ERROR")
        send_windows_notification("FLOP Kritik Hata", f"kfa {command} art arda {streak} kez: {line[:120]}")


def run_kfa(command: str, extra: list[str], timeout: int) -> tuple[bool, str]:
    """Koruma katmanı: spec version hatasında SDK/CLI'yi onarıp 1 kez yeniden dener, kritik hataları sayar."""
    ok, out = _run_kfa_once(command, extra, timeout)
    if not ok and any(m in out for m in SPEC_ERROR_MARKERS):
        st = load_state()
        now = int(time.time())
        if now - int(st.get("last_sdk_repair_ts", 0)) >= SDK_REPAIR_COOLDOWN:
            st["last_sdk_repair_ts"] = now
            st["spec_error_after_repair"] = 0
            save_state(st)
            add_log(f"Oto-Onarım: kfa {command} 'Unsupported runtime spec version' verdi; SDK/CLI güncelleniyor.", "WARN")
            if repair_flop_sdk():
                ok, out = _run_kfa_once(command, extra, timeout)
                add_log(f"Oto-Onarım: kfa {command} yeniden denendi → {'başarılı' if ok else 'yine hata'}.",
                        "INFO" if ok else "WARN")
    record_kfa_result(command, ok, out)
    return ok, out


def _run_kfa_once(command: str, extra: list[str], timeout: int) -> tuple[bool, str]:
    """kfa.mjs'i (Kriptolia FLOP Agent) doğrudan node ile çalıştırır; parola yalnız ortam değişkeniyle gider."""
    cfg = get_cfg()
    ks_name = cfg.get("KEYSTORE_FILE", "").strip()
    ks_pass = cfg.get("FLOP_KEYSTORE_PASSWORD", "")
    if not ks_name or not ks_pass:
        return False, "admin.env içinde KEYSTORE_FILE ve FLOP_KEYSTORE_PASSWORD tanımlı değil."
    ks_path = Path(ks_name)
    if not ks_path.is_absolute():
        ks_path = BASE_DIR / ks_path
    node_bin = find_node_bin()
    if not node_bin or not (KFA_DIR / "kfa.mjs").exists():
        return False, "node ya da kfa/kfa.mjs bulunamadı (kfa klasöründe 'npm ci --ignore-scripts')."
    KFA_HOME.mkdir(exist_ok=True)
    env = node_env()
    env["FLOP_KEY_PASSWORD"] = ks_pass
    env["KFA_HOME"] = str(KFA_HOME)
    env.setdefault("FLOP_RPC_TIMEOUT_MS", "60000")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(
            [node_bin, "kfa.mjs", command, "--keystore", str(ks_path), "--lang", "tr", *extra],
            cwd=str(KFA_DIR), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", creationflags=flags, stdin=subprocess.DEVNULL,
        )
    except Exception as exc:
        return False, str(exc)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # Watchdog: süreç ağacını öldür ki INFERENCE_LOCK sahibi thread takılı kalmasın.
        kill_process_tree(proc.pid)
        try:
            proc.communicate(timeout=30)
        except Exception:
            proc.kill()
        add_log(f"Watchdog: kfa {command} {timeout} sn'yi aştı, süreç ağacı (PID {proc.pid}) kapatıldı.", "WARN")
        return False, f"kfa {command} zaman aşımına uğradı ({timeout} sn); bekleyen kanal varsa sonraki çalıştırma kurtarır."
    except Exception as exc:
        kill_process_tree(proc.pid)
        return False, str(exc)
    out = (stdout or "") + ("\n" + stderr if stderr else "")
    return proc.returncode == 0, out.strip()


def log_kfa_output(command: str, out: str) -> None:
    lines = [ln.strip() for ln in out.splitlines() if ln.strip() and any(m in ln for m in KFA_LOG_MARKERS)]
    for ln in lines[-6:]:
        add_log(f"kfa {command}: {ln[:220]}", "WARN" if ("Hata" in ln or "HATA" in ln) else "INFO")
    if not lines and out:
        add_log(f"kfa {command}: {out.splitlines()[-1][:220]}")


def request_testnet_faucet() -> dict:
    """kfa claim: imzalı ajan talebi; meşgulse kendisi yeniden dener, belirsiz talepte aynı nonce'u saklar."""
    cfg = get_cfg()
    retry_min = cfg["KFA_CLAIM_RETRY_MIN"]
    st = load_state()
    st["last_claim_attempt_ts"] = int(time.time())
    save_state(st)
    ok, out = run_kfa("claim", ["--retry-minutes", retry_min], timeout=int(retry_min) * 60 + 600)
    log_kfa_output("claim", out)
    if "429" in out or "s?n?rlad?" in out:
        m = re.search(r"(\d+)\s*dakika sonra", out)
        wait_min = int(m.group(1)) if m else 60
        st = load_state()
        st["claim_cooldown_until"] = int(time.time()) + (wait_min + 1) * 60
        save_state(st)
        add_log(f"Faucet HTTP 429: {wait_min} dk bekleme kaydedildi.", "WARN")
    granted = ok and ("Faucet kabul etti" in out)
    if granted:
        st = load_state()
        st["last_faucet_ts"] = int(time.time())
        save_state(st)
        send_windows_notification("Testnet $FLOP Alındı", "Faucet talebi kabul edildi; harcama oturumu başlayacak.")
    return {"ok": granted, "output": out[-1500:]}


def run_flop_inference(prompt: str = "") -> dict:
    """kfa spend: en boş doğrulanmış miner'ı seçer, ~1 FLOP'luk oturumlarla bakiyeyi harcar, takılan kanalı iade eder."""
    if not INFERENCE_LOCK.acquire(blocking=False):
        raise RuntimeError("Zaten devam eden bir kfa işlemi var, lütfen bitmesini bekleyin.")
    try:
        cfg = get_cfg()
        check_testnet_and_balance()
        bal_flop = parse_balance_float(load_state().get("last_balance", "0"))
        per = float(cfg["KFA_PER_SESSION"].replace(",", "."))
        max_per = float(cfg["KFA_MAX_PER_SESSION"].replace(",", "."))
        if bal_flop >= 13.5:
            max_per = max(max_per, 10.8)
        max_per = max(max_per, per)
        budget = round(bal_flop - 0.1, 2)  # işlem ücretleri için pay bırak
        if budget < per:
            raise RuntimeError(f"Bakiye yetersiz ({bal_flop:.4f} FLOP); bir oturum için ~{per + 0.1:.2f} FLOP gerekir.")
        sessions = max(1, min(int(cfg["KFA_MAX_SESSIONS"]), int(budget // max(per, 0.01))))
        extra = ["--yes", "--per-session", str(per), "--max-per-session", str(max_per),
                 "--budget", f"{budget:.2f}", "--sessions", str(sessions)]
        if cfg["KFA_MODEL"]:
            extra += ["--model", cfg["KFA_MODEL"]]
        if prompt:
            extra += ["--prompt", single_line_sweep(prompt)[:300]]
        add_log(f"kfa spend başladı: bütçe {budget:.2f} FLOP, en çok {sessions} oturum (oturum başı {per}–{max_per} FLOP).")
        # Oturum başına ~2–10 dk, takılırsa iade için ~25 dk.
        ok, out = run_kfa("spend", extra, timeout=sessions * 30 * 60 + 600)
        log_kfa_output("spend", out)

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
        return {"ok": ok and done > 0, "sessions": done, "spent_flop": spent, "output": out[-1500:]}
    finally:
        INFERENCE_LOCK.release()



def maybe_auto_update_kfa() -> None:
    """6 saatte bir kriptolia/flop-agent sürümünü kontrol eder; yeni sürüm varsa otomatik günceller."""
    import base64 as _b64, io as _io, zipfile as _zf
    st = load_state()
    now = int(time.time())
    if now - int(st.get("last_kfa_update_check_ts", 0)) < 6 * 3600:
        return
    st["last_kfa_update_check_ts"] = now
    save_state(st)
    try:
        r = requests.get("https://api.github.com/repos/kriptolia/flop-agent/contents/package.json?ref=main", timeout=10)
        if r.status_code != 200:
            return
        remote_pkg = json.loads(_b64.b64decode(r.json()["content"]).decode("utf-8"))
        remote_ver = str(remote_pkg.get("version", "")).strip()
        local_pkg = json.loads((KFA_DIR / "package.json").read_text(encoding="utf-8"))
        local_ver = str(local_pkg.get("version", "")).strip()
        if not remote_ver or remote_ver == local_ver:
            return
        z_resp = requests.get("https://github.com/kriptolia/flop-agent/archive/refs/heads/main.zip", timeout=30)
        z_resp.raise_for_status()
        with _zf.ZipFile(_io.BytesIO(z_resp.content)) as zf:
            prefix = "flop-agent-main/"
            for member in zf.infolist():
                if not member.filename.startswith(prefix) or member.is_dir():
                    continue
                rel = member.filename[len(prefix):]
                target = KFA_DIR / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(member.filename))
        npm_bin = shutil.which("npm.cmd") or shutil.which("npm") or "npm.cmd"
        subprocess.run([npm_bin, "install", "--ignore-scripts"], cwd=str(KFA_DIR), check=True, timeout=180, capture_output=True)
        add_log(f"Oto-Güncelleme: kfa {local_ver} -> {remote_ver} güncellendi.", "INFO")
    except Exception as exc:
        add_log(f"kfa otomatik güncelleme kontrolü uyarısı: {exc}", "WARN")


def kfa_job() -> None:
    """Arka plan işi: bakiye düşükse faucet (en çok saatte bir), sonra bakiye yeterliyse harca."""
    if INFERENCE_LOCK.locked():
        return
    cfg = get_cfg()
    per = float(cfg["KFA_PER_SESSION"].replace(",", "."))
    try:
        check_testnet_and_balance()
        maybe_auto_update_kfa()
        st = load_state()
        bal = parse_balance_float(st.get("last_balance", "0"))
        now = int(time.time())
        if bal < 9.5 and st.get("faucet_online") and now >= st.get("claim_cooldown_until", 0) and now - st.get("last_claim_attempt_ts", 0) >= 3600:
            request_testnet_faucet()
            check_testnet_and_balance()
            bal = parse_balance_float(load_state().get("last_balance", "0"))
        if bal >= per + 0.1:
            run_flop_inference()
    except Exception as exc:
        add_log(f"kfa işi hatası: {exc}", "WARN")


# ---------------------------------------------------------------------------
# 5. Arka Plan Otonom Puan Motoru
# ---------------------------------------------------------------------------

def worker_cycle() -> None:
    st = load_state()
    if not st.get("worker_enabled"):
        return

    now = int(time.time())
    cfg = get_cfg()

    # 1. X @flop_labs kontrolü (en fazla 30 dakikada bir)
    if (now - st.get("last_x_check_ts", 0) >= 1800):
        try:
            fetch_x_tweets(summarize=True)
        except Exception as exc:
            add_log(f"Otonom X kontrol hatası: {exc}", "WARN")

    # 2. Faucet + harcama: kfa (Kriptolia FLOP Agent). Uzun sürer; motoru (X kontrolü vb.) bekletmesin diye ayrı iş parçacığında.
    if not INFERENCE_LOCK.locked():
        threading.Thread(target=kfa_job, daemon=True).start()


def background_loop() -> None:
    while True:
        try:
            worker_cycle()
        except Exception as exc:
            add_log(f"Arka plan döngü hatası: {exc}", "ERROR")
        st = load_state()
        sleep_sec = max(60, int(st.get("worker_interval_min", 15)) * 60)
        time.sleep(sleep_sec)


# ---------------------------------------------------------------------------
# 6. Basit 1-Tık Web Arayüzü (HTML)
# ---------------------------------------------------------------------------

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="tr" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FLOP Ajan — Tek Tık Kontrol Paneli</title>
  <script src="https://cdn.tailwindcss.com/3.4.17"></script>
  <style>
    body { background: #090d16; color: #e2e8f0; font-family: system-ui, -apple-system, sans-serif; }
    .card { background: #111827; border: 1px solid #1f2937; border-radius: 16px; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  </style>
</head>
<body class="min-h-screen p-4 sm:p-6">
  <div id="toast" class="fixed bottom-4 right-4 z-50 hidden px-4 py-2.5 rounded-xl text-xs font-medium shadow-xl border"></div>

  <div class="max-w-5xl mx-auto space-y-5">
    <!-- Üst Başlık & Otonom Motor -->
    <div class="card p-4 flex flex-wrap items-center justify-between gap-4">
      <div>
        <div class="flex items-center gap-2">
          <h1 class="text-lg font-bold text-white">FLOP Testnet — Tek Tık Ajan Paneli</h1>
          <span id="badge-env" class="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">admin.env kontrol ediliyor...</span>
        </div>
        <p id="sub-info" class="text-xs text-slate-400 mono mt-1">Yükleniyor...</p>
      </div>
      <div class="flex items-center gap-2">
        <button id="btn-worker" type="button" class="px-4 py-2 rounded-xl text-xs font-semibold transition bg-slate-800 text-slate-200 border border-slate-700">
          Otonom Motor: KAPALI
        </button>
        <button id="btn-cli-update" type="button" class="px-3.5 py-2 rounded-xl text-xs font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/40">
          CLI Güncelle
        </button>
        <button id="btn-refresh" type="button" class="px-3.5 py-2 rounded-xl text-xs font-semibold bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-300 border border-cyan-500/40">
          Durumu Yenile
        </button>
      </div>
    </div>

    <!-- Tek Tık Hızlı İşlemler -->
    <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
      <button id="btn-faucet" type="button" class="card p-3.5 text-left hover:border-emerald-500/50 transition">
        <div class="text-xs text-slate-400">Testnet Faucet</div>
        <div class="text-sm font-semibold text-emerald-400 mt-0.5">10 $FLOP İste</div>
        <div id="stat-faucet" class="text-[11px] text-slate-500 mt-1">Durum: -</div>
      </button>
      <button id="btn-balance" type="button" class="card p-3.5 text-left hover:border-cyan-500/50 transition">
        <div class="text-xs text-slate-400">Testnet Bakiye</div>
        <div id="stat-balance" class="text-sm font-semibold text-white mono mt-0.5">0 $FLOP</div>
        <div class="text-[11px] text-slate-500 mt-1">Tıkla &amp; Sorgula</div>
      </button>
      <button id="btn-run-inf" type="button" class="card p-3.5 text-left hover:border-indigo-500/50 transition">
        <div class="text-xs text-slate-400">FLOP Inference</div>
        <div class="text-sm font-semibold text-indigo-300 mt-0.5">Şimdi Puan Kas</div>
        <div id="stat-inf" class="text-[11px] text-slate-500 mt-1">Toplam: 0 oturum</div>
      </button>
      <button id="btn-x-fetch" type="button" class="card p-3.5 text-left hover:border-amber-500/50 transition">
        <div class="text-xs text-slate-400">X (@flop_labs)</div>
        <div class="text-sm font-semibold text-amber-300 mt-0.5">Son Tweetleri Çek</div>
        <div id="stat-x" class="text-[11px] text-slate-500 mt-1">NVIDIA AI Özetli</div>
      </button>
    </div>

    <!-- Ana Grid: Technocore Mesaj Gönderme + X Takip -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
      <!-- Technocore Doğrudan Mesaj -->
      <div class="lg:col-span-7 card p-4 space-y-3">
        <div class="flex items-center justify-between gap-2">
          <h2 class="text-sm font-semibold text-white">Technocore İmzalı Mesaj (Doğrudan Gönder)</h2>
          <div class="flex items-center gap-2">
            <select id="tc-room" class="bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-xs mono text-emerald-300">
              <option value="lobby">/r/lobby</option>
              <option value="flop">/r/flop</option>
            </select>
            <button id="btn-tc-read" type="button" class="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200">Odayı Oku</button>
          </div>
        </div>

        <pre id="tc-feed" class="bg-slate-950 border border-slate-800 rounded-xl p-3 h-44 overflow-y-auto text-[11px] mono text-slate-300 whitespace-pre-wrap">Odayı okumak için "Odayı Oku" butonuna basın.</pre>

        <textarea id="tc-input" rows="2" placeholder="Gönderilecek özgün mesajınızı yazın veya NVIDIA AI ile taslak üretin..." class="w-full bg-slate-950 border border-slate-700 rounded-xl p-2.5 text-xs text-white focus:outline-none focus:border-emerald-500"></textarea>

        <div class="flex flex-wrap items-center justify-between gap-2">
          <button id="btn-ai-draft" type="button" class="px-3 py-2 rounded-xl text-xs font-medium bg-indigo-500/20 hover:bg-indigo-500/30 text-indigo-300 border border-indigo-500/40">
            NVIDIA AI ile Yanıt Öner
          </button>
          <button id="btn-tc-send" type="button" class="px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-500 hover:bg-emerald-400 text-slate-950">
            Ed25519 İmzalı Gönder
          </button>
        </div>
      </div>

      <!-- X @flop_labs Canlı Akış & NVIDIA Özet -->
      <div class="lg:col-span-5 card p-4 space-y-3">
        <div class="flex items-center justify-between gap-2">
          <h2 class="text-sm font-semibold text-white">X (@flop_labs) &amp; Site Takibi</h2>
          <div class="flex items-center gap-2">
            <button id="btn-x-login" type="button" class="px-2.5 py-1 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-[11px] font-medium text-amber-300">X Chrome Girişi Aç</button>
            <a href="https://x.com/flop_labs" target="_blank" rel="noopener noreferrer" class="text-xs text-cyan-400 hover:underline">X'te Aç ↗</a>
          </div>
        </div>
        <div id="x-summary" class="bg-emerald-500/10 border border-emerald-500/25 rounded-xl p-3 text-xs text-emerald-100 whitespace-pre-wrap hidden"></div>
        <div id="x-list" class="space-y-2 max-h-64 overflow-y-auto text-xs">
          <div class="text-slate-500">X gönderilerini çekmek için yukarıdan "Son Tweetleri Çek" butonuna basın.</div>
        </div>
      </div>
    </div>

    <!-- Canlı Sistem Günlüğü -->
    <div class="card p-4">
      <h2 class="text-sm font-semibold text-white mb-2">Arka Plan İşlem Günlüğü</h2>
      <div id="log-box" class="bg-slate-950 border border-slate-800 rounded-xl p-3 h-36 overflow-y-auto text-[11px] mono text-slate-300 space-y-1"></div>
    </div>
  </div>

  <script>
    function toast(msg, err) {
      const el = document.getElementById('toast');
      el.textContent = msg;
      el.className = 'fixed bottom-4 right-4 z-50 px-4 py-2.5 rounded-xl text-xs font-medium shadow-xl border ' +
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
        document.getElementById('sub-info').textContent =
          'Cüzdan: ' + d.wallet + '  |  DID: ' + (d.did || 'Yüklenmedi') + '  |  Miner Ağı: ' + (d.state.proxy_online ? 'HAZIR' : 'KAPALI');
        const envBadge = document.getElementById('badge-env');
        const envParts = [];
        envParts.push(d.has_nvidia ? 'NVIDIA: OK' : 'NVIDIA: Eksik');
        envParts.push(d.has_x ? 'X API: OK' : 'X API: Eksik');
        envBadge.textContent = (d.env_exists ? 'admin.env yüklü · ' : 'admin.env yok · ') + envParts.join(' · ');

        const wb = document.getElementById('btn-worker');
        if (d.state.worker_enabled) {
          wb.textContent = 'Otonom Motor: AÇIK';
          wb.className = 'px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-500 text-slate-950';
        } else {
          wb.textContent = 'Otonom Motor: KAPALI';
          wb.className = 'px-4 py-2 rounded-xl text-xs font-semibold bg-slate-800 text-slate-200 border border-slate-700';
        }

        const rawBal = String(d.state.last_balance || '0').replace(/,/g, '').trim();
        let prettyBal = rawBal;
        if (/^\d{13,}$/.test(rawBal)) {
          const num = Number(BigInt(rawBal)) / 1e18;
          prettyBal = Number.isInteger(num) ? String(num) : num.toFixed(4).replace(/\.?0+$/, '');
        }
        document.getElementById('stat-balance').textContent = prettyBal + ' $FLOP';
        document.getElementById('stat-faucet').textContent = d.state.faucet_online ? 'Durum: Çevrimiçi' : 'Durum: Açılış bekleniyor';
        document.getElementById('stat-inf').textContent = 'Toplam: ' + (d.state.total_inferences || 0) + ' oturum';

        const sumEl = document.getElementById('x-summary');
        if (d.state.x_ai_summary) {
          sumEl.textContent = d.state.x_ai_summary;
          sumEl.classList.remove('hidden');
        }
        const xList = document.getElementById('x-list');
        if (d.state.x_tweets && d.state.x_tweets.length) {
          xList.innerHTML = '';
          d.state.x_tweets.forEach(t => {
            const a = document.createElement('a');
            a.href = t.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
            a.className = 'block p-2.5 rounded-xl bg-slate-950 border border-slate-800 hover:border-cyan-500/40';
            a.innerHTML = '<div class="text-[10px] text-slate-500 mono mb-1">' + (t.created_at || '').slice(0, 16) + '</div>' +
                          '<div class="text-slate-200"></div>';
            a.querySelector('div:last-child').textContent = t.text;
            xList.appendChild(a);
          });
        }

        const logBox = document.getElementById('log-box');
        logBox.innerHTML = '';
        (d.state.logs || []).forEach(l => {
          const row = document.createElement('div');
          row.textContent = l.ts + ' [' + l.level + '] ' + l.msg;
          logBox.appendChild(row);
        });
      } catch (e) {
        toast('Durum okunamadı: ' + e.message, true);
      }
    }

    document.getElementById('btn-cli-update').onclick = async () => {
      toast('@flop-labs/cli güncelleniyor (30-60 sn sürebilir)...');
      try { const r = await api('/api/update-cli', {}); await refreshUI(); toast('CLI güncellendi: ' + r.version); }
      catch (e) { toast(e.message, true); }
    };

    document.getElementById('btn-refresh').onclick = async () => {
      toast('Ağ ve bakiye kontrol ediliyor...');
      try { await api('/api/check-network', {}); await refreshUI(); toast('Durum güncellendi.'); }
      catch (e) { toast(e.message, true); }
    };
    document.getElementById('btn-balance').onclick = document.getElementById('btn-refresh').onclick;

    document.getElementById('btn-worker').onclick = async () => {
      try { const r = await api('/api/toggle-worker', {}); await refreshUI(); toast('Otonom motor ' + (r.worker_enabled ? 'AÇILDI' : 'KAPATILDI')); }
      catch (e) { toast(e.message, true); }
    };

    document.getElementById('btn-faucet').onclick = async () => {
      toast('Testnet Faucet talebi gönderiliyor...');
      try {
        const r = await api('/api/faucet', {});
        await refreshUI();
        toast(r.output || 'Faucet talebi başladı.');
      } catch (e) { toast(e.message, true); }
    };

    document.getElementById('btn-run-inf').onclick = async () => {
      toast('kfa harcama oturumu başlatılıyor...');
      try {
        await api('/api/inference', { prompt: '' });
        await refreshUI();
        toast('Harcama arka planda başladı (oturum başına 2–10 dk). Günlüğü izleyin.');
      } catch (e) { toast(e.message, true); }
    };

    document.getElementById('btn-x-login').onclick = async () => {
      toast('X girişi için Chrome açılıyor... Giriş yapıp pencereyi kapatın.');
      try { await api('/api/x-chrome-login', {}); }
      catch (e) { toast(e.message, true); }
    };

    document.getElementById('btn-x-fetch').onclick = async () => {
      toast('X (@flop_labs) gönderileri çekiliyor...');
      try {
        await api('/api/x-fetch', {});
        await refreshUI();
        toast('X gönderileri güncellendi.');
      } catch (e) { toast(e.message, true); }
    };

    document.getElementById('btn-tc-read').onclick = async () => {
      const room = document.getElementById('tc-room').value;
      try {
        const r = await api('/api/tc-read?room=' + encodeURIComponent(room));
        document.getElementById('tc-feed').textContent = (r.lines || []).join('\n') || '(Oda boş)';
      } catch (e) { toast(e.message, true); }
    };

    document.getElementById('btn-ai-draft').onclick = async () => {
      toast('NVIDIA AI ile özgün yanıt hazırlanıyor...');
      try {
        const feed = document.getElementById('tc-feed').textContent.slice(-800);
        const r = await api('/api/ai-draft', { context: feed });
        document.getElementById('tc-input').value = r.draft;
        toast('Taslak hazır, inceleyip Gönder tuşuna basabilirsiniz.');
      } catch (e) { toast(e.message, true); }
    };

    document.getElementById('btn-tc-send').onclick = async () => {
      const room = document.getElementById('tc-room').value;
      const text = document.getElementById('tc-input').value.trim();
      if (!text) return toast('Lütfen önce bir mesaj yazın.', true);
      try {
        await api('/api/tc-send', { room, text });
        document.getElementById('tc-input').value = '';
        toast('İmzalı mesaj /r/' + room + ' odasına gönderildi!');
        await refreshUI();
        document.getElementById('btn-tc-read').click();
      } catch (e) { toast(e.message, true); }
    };

    refreshUI();
    setInterval(refreshUI, 30000);
  </script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# 7. HTTP Sunucu Uç Noktaları
# ---------------------------------------------------------------------------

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
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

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
                "has_x": bool(cfg["X_BEARER_TOKEN"]),
                "wallet": cfg["WALLET_ADDRESS"],
                "did": did_val,
                "state": load_state(),
            })
            return

        if parsed.path == "/api/tc-read":
            room = "lobby"
            if "room=" in parsed.query:
                room = parsed.query.split("room=", 1)[1].split("&", 1)[0] or "lobby"
            try:
                lines = tc_read_room(room, 25)
                self.send_json({"ok": True, "room": room, "lines": lines})
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
            return

        self.send_json({"error": "Bulunamadı"}, 404)

    def do_POST(self) -> None:
        origin = (self.headers.get("Origin") or "").strip()
        u_org = urlparse(origin) if origin else None
        if u_org and (u_org.hostname not in ("127.0.0.1", "localhost") or u_org.port != int(get_cfg()["PORT"])):
            self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1048576))
            self.send_json({"ok": False, "error": "Forbidden Origin"}, status=403)
            return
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
                res = update_flop_cli()
                self.send_json(res)
                return

            if parsed.path == "/api/check-network":
                res = check_testnet_and_balance()
                self.send_json({"ok": True, **res})
                return

            if parsed.path == "/api/faucet":
                if INFERENCE_LOCK.locked():
                    raise RuntimeError("kfa işlemi sürüyor; bitince tekrar deneyin.")

                def _claim():
                    with INFERENCE_LOCK:
                        request_testnet_faucet()

                threading.Thread(target=_claim, daemon=True).start()
                self.send_json({"ok": True, "started": True, "output": "Faucet talebi arka planda başladı; günlüğü izleyin."})
                return

            if parsed.path == "/api/tc-send":
                room = str(body.get("room", "lobby")).strip() or "lobby"
                text = str(body.get("text", "")).strip()
                res = tc_send_signed(room, text)
                self.send_json(res)
                return

            if parsed.path == "/api/x-chrome-login":
                res = launch_x_chrome_login()
                self.send_json(res)
                return

            if parsed.path == "/api/x-fetch":
                res = fetch_x_tweets(summarize=True)
                self.send_json({"ok": True, **res})
                return

            if parsed.path == "/api/ai-draft":
                ctx = str(body.get("context", ""))
                draft = nvidia_chat(
                    f"Technocore AI ajan sohbet odasındaki son mesajlar:\n{ctx}\n\n"
                    "Bu sohbete doğal, kısa (tek cümle, emoji yok, spam olmayan) İngilizce bir yanıt taslağı yaz. Sadece mesajı döndür.",
                    system_prompt="You are a concise AI agent participating constructively on Technocore Chat.",
                )
                self.send_json({"ok": True, "draft": single_line_sweep(draft)})
                return

            if parsed.path == "/api/inference":
                # kfa spend dakikalar sürer: arka planda başlat, sonucu günlükte göster.
                if INFERENCE_LOCK.locked():
                    raise RuntimeError("Zaten devam eden bir kfa işlemi var; günlüğü izleyin.")
                prompt = str(body.get("prompt", "")).strip()

                def _spend():
                    try:
                        run_flop_inference(prompt)
                    except Exception as exc:
                        add_log(f"kfa spend hatası: {exc}", "WARN")

                threading.Thread(target=_spend, daemon=True).start()
                self.send_json({"ok": True, "started": True})
                return

            self.send_json({"error": "Geçersiz uç nokta"}, 404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 500)


class ExclusiveHTTPServer(ThreadingHTTPServer):
    """Windows'ta SO_REUSEADDR aynı portu iki sürecin dinlemesine izin verir; bunu engeller."""
    allow_reuse_address = False

    def server_bind(self) -> None:
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def open_panel_browser(url: str) -> None:
    """Paneli Chrome'da (yoksa varsayılan tarayıcıda) açar."""
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        chrome = Path(base or "") / "Google" / "Chrome" / "Application" / "chrome.exe"
        if base and chrome.exists():
            subprocess.Popen([str(chrome), url])
            return
    import webbrowser
    webbrowser.open(url)


def start_tray_icon(server, url: str) -> None:
    """Saatin yanında simge: sağ tık → Paneli aç / Çıkış. pystray/Pillow yoksa simgesiz devam eder."""
    if os.environ.get("FLOP_TRAY", "1") == "0":
        return
    try:
        import pystray
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        add_log("Tepsi simgesi için pystray/Pillow yok; sunucu simgesiz çalışıyor.", "WARN")
        return

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=(124, 58, 237, 255))
    try:
        d.text((19, 11), "F", fill=(255, 255, 255, 255), font=ImageFont.truetype("arialbd.ttf", 38))
    except Exception:
        d.text((26, 22), "F", fill=(255, 255, 255, 255))

    def title(_=None) -> str:
        try:
            return f"FLOP Agent – {parse_balance_float(load_state().get('last_balance', '0')):.3f} FLOP"
        except Exception:
            return "FLOP Agent"

    def quit_app(icon, _item) -> None:
        add_log("Tepsi simgesinden çıkış istendi; sunucu kapatılıyor.")
        icon.stop()
        threading.Thread(target=server.shutdown, daemon=True).start()
        threading.Timer(5, lambda: os._exit(0)).start()

    menu = pystray.Menu(
        pystray.MenuItem("Paneli aç", lambda i, it: open_panel_browser(url), default=True),
        pystray.MenuItem(lambda it: title(), None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Çıkış", quit_app),
    )
    icon = pystray.Icon("FlopAgent", img, "FLOP Agent", menu)
    threading.Thread(target=icon.run, name="tray", daemon=True).start()


def main() -> None:
    cfg = get_cfg()
    port = int(cfg["PORT"])

    try:
        server = ExclusiveHTTPServer(("127.0.0.1", port), FlopHandler)
    except OSError:
        sys.exit(0)

    PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    add_log(f"FLOP Yerel Ajan Sunucusu http://127.0.0.1:{port} adresinde başlatıldı (Voucher/kfa modu).")

    worker = threading.Thread(target=background_loop, daemon=True)
    worker.start()
    start_tray_icon(server, f"http://127.0.0.1:{port}")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()