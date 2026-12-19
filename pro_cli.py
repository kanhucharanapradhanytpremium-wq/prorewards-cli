#!/usr/bin/env python3
"""
ProRewards Auto Earner - Termux CLI
===================================
Telegram bot ki zaroorat nahi. Ek normal Python script jo phone (Termux) par chalti hai.

Kaam:
  • Daily streak check-in (streakCheck)
  • Spin wheel auto claim (AES-256 encrypted API)
  • Scratch cards auto claim (GetSingle_ScratchCard + useScratch)
  • Auto Profiler surveys (nudge -> fetch -> random answers -> submit chain)
  • GameZop Auto Farm (offers -> postback)
  • App / offerwall tasks explorer (list, details, tracking link)
  • Loop / scheduler mode (din bhar auto repeat)

Install (Termux):
  pkg install python
  pip install requests

Usage:
  python pro_cli.py login <jwt-token>        # ya: login response.json
  python pro_cli.py status
  python pro_cli.py daily                    # streak + spin + scratch
  python pro_cli.py spin
  python pro_cli.py scratch
  python pro_cli.py streak
  python pro_cli.py survey
  python pro_cli.py farm [--limit N] [--delay S]
  python pro_cli.py all [--limit N]
  python pro_cli.py loop [--interval 1800]   # continuous auto earn
  python pro_cli.py offers
  python pro_cli.py apps [--page N] [--min COINS]
  python pro_cli.py appinfo <offerId>
  python pro_cli.py start <offerId> [--open]
  python pro_cli.py diag
  python pro_cli.py proxy <url|none>
  python pro_cli.py logout
"""

import argparse
import base64
import hashlib
import json
import os
import random
import re
import secrets
import sys
import time
from datetime import datetime

try:
    import requests
except ImportError:
    print("❌ 'requests' install nahi hai. Chalao: pip install requests")
    sys.exit(1)


# ============================================================
# CONFIG
# ============================================================
BASE_URL = "https://prorewards.io/server"

DEFAULT_CONFIG = {
    "jwt": "",
    "appversion": "21.5.50",
    "fcmtoken": "",
    "appinstanceid": "",
    "proxy": "",
    "auth_prefix": "",
    "auth_device": True,
    "farm_delay": 55,
    "survey_delay": 3,
    "cooldown": 60,
}


def load_config(path):
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
        except Exception as e:
            log(f"Config parse error: {e}", "warn")
    if not cfg.get("appinstanceid"):
        # Per-install random ID; koi personal device ID hardcoded nahi hai.
        cfg["appinstanceid"] = secrets.token_hex(16)
    return cfg


def save_config(path, cfg):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        try:
            os.chmod(path, 0o600)
        except Exception:
            pass
    except Exception as e:
        log(f"Config save error: {e}", "err")


# ============================================================
# CONSOLE OUTPUT
# ============================================================
_COLORS = {"info": "36", "ok": "32", "warn": "33", "err": "31", "dim": "90", "bold": "1"}
_ICONS = {"info": "•", "ok": "✔", "warn": "!", "err": "✘", "dim": "·"}


def paint(text, kind):
    if not (sys.stdout.isatty() and os.environ.get("NO_COLOR") is None):
        return text
    return f"\x1b[{_COLORS.get(kind, '0')}m{text}\x1b[0m"


def log(msg, kind="info"):
    ts = datetime.now().strftime("%H:%M:%S")
    icon = _ICONS.get(kind, "•")
    print(f"{paint('[' + ts + ']', 'dim')} {paint(icon, kind)} {msg}", flush=True)


# ============================================================
# JWT TOKEN HELPERS
# ============================================================
_JWT_RE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*$")
_INVISIBLE_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")


def normalize_jwt(raw):
    if not raw:
        return ""
    t = _INVISIBLE_RE.sub("", str(raw)).strip()
    t = t.strip("`'\" \t\r\n")

    if t.startswith("{"):
        try:
            obj = json.loads(t)
            if isinstance(obj, dict):
                for key in ("jwt", "token", "accessToken", "access_token",
                            "authorization", "Authorization"):
                    val = obj.get(key)
                    if isinstance(val, str) and val.strip():
                        t = val.strip()
                        break
                else:
                    resp = obj.get("response")
                    if isinstance(resp, dict) and isinstance(resp.get("token"), str):
                        t = resp["token"].strip()
        except Exception:
            pass

    m = re.match(r"(?is)^\s*authorization\s*[:=]\s*(.+)$", t)
    if m:
        t = m.group(1)

    t = re.sub(r"(?i)^\s*bearer\s+", "", t)
    t = re.sub(r"\s+", "", t)
    t = t.strip("`'\"")
    return t


def jwt_looks_valid(token):
    return bool(token) and bool(_JWT_RE.match(token)) and token.count(".") == 2


def jwt_expiry(token):
    try:
        payload_b64 = token.split(".")[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)
        payload = json.loads(
            base64.urlsafe_b64decode(payload_b64.encode()).decode("utf-8", "ignore")
        )
        exp = payload.get("exp")
        if isinstance(exp, (int, float)):
            return datetime.fromtimestamp(exp)
    except Exception:
        pass
    return None


def mask_token(token):
    if not token:
        return "(empty)"
    if len(token) <= 22:
        return f"{token[:6]}...{token[-4:]}"
    return f"{token[:12]}...{token[-6:]}"


# ============================================================
# PURE-PYTHON AES-256-CBC + PKCS7 (spin API encryption)
# ============================================================
def _make_sbox():
    sbox = [0] * 256
    p = q = 1
    while True:
        p = (p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)) & 0xFF
        q ^= (q << 1) & 0xFF
        q ^= (q << 2) & 0xFF
        q ^= (q << 4) & 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q
        for sh in (1, 2, 3, 4):
            x ^= ((q << sh) | (q >> (8 - sh))) & 0xFF
        sbox[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    inv = [0] * 256
    for i, v in enumerate(sbox):
        inv[v] = i
    return sbox, inv


_SBOX, _ISBOX = _make_sbox()
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else (a << 1)


def _mul(a, b):
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r


def _expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        tmp = list(w[i - 1])
        if i % nk == 0:
            tmp = tmp[1:] + tmp[:1]
            tmp = [_SBOX[b] for b in tmp]
            tmp[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            tmp = [_SBOX[b] for b in tmp]
        w.append([w[i - nk][j] ^ tmp[j] for j in range(4)])
    rks = []
    for r in range(nr + 1):
        rk = []
        for c in range(4):
            rk.extend(w[4 * r + c])
        rks.append(rk)
    return rks, nr


def _add_rk(s, rk):
    return [s[i] ^ rk[i] for i in range(16)]


def _enc_block(block, rks, nr):
    s = _add_rk(list(block), rks[0])
    for r in range(1, nr + 1):
        s = [_SBOX[b] for b in s]
        t = s[:]
        for row in range(1, 4):
            for col in range(4):
                t[row + 4 * col] = s[row + 4 * ((col + row) % 4)]
        s = t
        if r != nr:
            t = s[:]
            for col in range(4):
                i = 4 * col
                a, b, c, d = s[i:i + 4]
                t[i] = _mul(a, 2) ^ _mul(b, 3) ^ c ^ d
                t[i + 1] = a ^ _mul(b, 2) ^ _mul(c, 3) ^ d
                t[i + 2] = a ^ b ^ _mul(c, 2) ^ _mul(d, 3)
                t[i + 3] = _mul(a, 3) ^ b ^ c ^ _mul(d, 2)
            s = t
        s = _add_rk(s, rks[r])
    return bytes(s)


def _dec_block(block, rks, nr):
    s = _add_rk(list(block), rks[nr])
    for r in range(nr - 1, -1, -1):
        t = s[:]
        for row in range(1, 4):
            for col in range(4):
                t[row + 4 * ((col + row) % 4)] = s[row + 4 * col]
        s = t
        s = [_ISBOX[b] for b in s]
        s = _add_rk(s, rks[r])
        if r != 0:
            t = s[:]
            for col in range(4):
                i = 4 * col
                a, b, c, d = s[i:i + 4]
                t[i] = _mul(a, 14) ^ _mul(b, 11) ^ _mul(c, 13) ^ _mul(d, 9)
                t[i + 1] = _mul(a, 9) ^ _mul(b, 14) ^ _mul(c, 11) ^ _mul(d, 13)
                t[i + 2] = _mul(a, 13) ^ _mul(b, 9) ^ _mul(c, 14) ^ _mul(d, 11)
                t[i + 3] = _mul(a, 11) ^ _mul(b, 13) ^ _mul(c, 9) ^ _mul(d, 14)
            s = t
    return bytes(s)


def _pkcs7_pad(data, bs=16):
    n = bs - len(data) % bs
    return data + bytes([n]) * n


def _pkcs7_unpad(data, bs=16):
    if not data or len(data) % bs:
        raise ValueError("bad padded data")
    n = data[-1]
    if n < 1 or n > bs or data[-n:] != bytes([n]) * n:
        raise ValueError("bad padding")
    return data[:-n]


def aes_cbc_encrypt(key, iv, data):
    rks, nr = _expand_key(key)
    data = _pkcs7_pad(data)
    prev = iv
    out = bytearray()
    for i in range(0, len(data), 16):
        blk = bytes(a ^ b for a, b in zip(data[i:i + 16], prev))
        prev = _enc_block(blk, rks, nr)
        out += prev
    return bytes(out)


def aes_cbc_decrypt(key, iv, data):
    rks, nr = _expand_key(key)
    if len(data) % 16:
        raise ValueError("bad ciphertext length")
    prev = iv
    out = bytearray()
    for i in range(0, len(data), 16):
        ct = data[i:i + 16]
        dec = _dec_block(ct, rks, nr)
        out += bytes(a ^ b for a, b in zip(dec, prev))
        prev = ct
    return _pkcs7_unpad(bytes(out))


# Spin API encryption (app JS bundle se nikala gaya constant; env se override kar sakte ho)
_SPIN_SECRET = os.environ.get("PROREWARDS_SPIN_SECRET") or "P#6vW7R@LzA8dG9jYhQ3NtKsBfX2mU4C5nT1wJpMqZyDxHrVgF"


def _spin_key_iv():
    h = hashlib.sha512(_SPIN_SECRET.encode()).hexdigest()
    return bytes.fromhex(h[:64]), bytes.fromhex(h[:32])


def spin_decrypt(text):
    key, iv = _spin_key_iv()
    raw = aes_cbc_decrypt(key, iv, base64.b64decode(text))
    return json.loads(raw.decode("utf-8"))


def spin_encrypt(obj):
    key, iv = _spin_key_iv()
    raw = json.dumps(obj).encode("utf-8")
    return base64.b64encode(aes_cbc_encrypt(key, iv, raw)).decode("ascii")


# ============================================================
# HTTP LAYER (proxy + env-proxy proof)
# ============================================================
def build_headers(cfg, jwt=None, prefix=None, device=None):
    if device is None:
        device = cfg.get("auth_device", True)
    if prefix is None:
        prefix = cfg.get("auth_prefix", "")
    h = {
        "accept": "application/json",
        "appversion": cfg.get("appversion", "21.5.50"),
        "Content-Type": "application/json",
        "User-Agent": "okhttp/4.10.0",
    }
    if device:
        if cfg.get("fcmtoken"):
            h["fcmtoken"] = cfg["fcmtoken"]
        h["appinstanceid"] = cfg.get("appinstanceid") or secrets.token_hex(16)
    token = cfg.get("jwt", "") if jwt is None else jwt
    if token:
        h["authorization"] = prefix + token
    return h


def _raw_request(method, url, headers=None, payload=None, proxies=None, timeout=20):
    session = requests.Session()
    session.trust_env = False  # HTTP_PROXY / HTTPS_PROXY env vars ignore
    try:
        r = session.request(
            method, url, headers=headers,
            json=payload if payload is not None else None,
            proxies=proxies, timeout=timeout,
        )
        return r, None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"
    finally:
        try:
            session.close()
        except Exception:
            pass


def describe_error(code, data=None, err=None):
    if data:
        msg = data.get("message") or data.get("error") or "unknown error"
        return f"HTTP {code} - {msg}" if code else str(msg)
    return err or "Server se koi response nahi mila"


def http_json(cfg, method, path, headers, payload=None, timeout=20):
    """Returns (http_code_or_None, data_dict_or_None, error_str_or_None).
    Saved proxy pehle try hota hai; fail/non-2xx par direct fallback."""
    url = BASE_URL + path
    p = (cfg.get("proxy") or "").strip()
    plan = []
    if p:
        plan.append({"http": p, "https": p})
    plan.append(None)

    last = (None, None, "no response")
    note = None
    for px in plan:
        r, err = _raw_request(method, url, headers, payload, px, timeout)
        if r is None:
            last = (None, None, err)
            if px is not None:
                log(f"Proxy fail ({err}) -> direct try", "warn")
                note = f"proxy fail: {err}"
                continue
            break
        try:
            data = r.json()
        except Exception:
            data = {"status": False, "message": (r.text or "").strip()[:200]}
        if not isinstance(data, dict):
            data = {"status": False, "message": str(data)[:200]}
        data["_http"] = r.status_code
        if note:
            data["_proxy_warning"] = note
        last = (r.status_code, data, None)
        if px is not None and r.status_code not in (200, 201):
            log(f"Proxy HTTP {r.status_code} ({data.get('message', '')}) -> direct try", "warn")
            note = f"proxy HTTP {r.status_code}"
            continue
        return last
    return last


def api_get(cfg, path, timeout=20):
    return http_json(cfg, "GET", path, build_headers(cfg), None, timeout)


def api_post(cfg, path, payload, timeout=25):
    return http_json(cfg, "POST", path, build_headers(cfg), payload, timeout)


def ensure_login(cfg):
    if not cfg.get("jwt"):
        log("Pehle login karo: python pro_cli.py login <jwt-token>", "err")
        return False
    return True


def print_wallet(cfg):
    code, d, err = api_get(cfg, "/checkUser")
    if not (d and d.get("status") is True):
        log(f"Wallet check fail: {describe_error(code, d, err)}", "err")
        return None
    ud = d.get("userData") or {}
    log(
        f"👤 {ud.get('name', '?')} | 🆔 {ud.get('_id', '?')} | "
        f"💰 {d.get('wallet', 0)} coins | 🔥 streak {d.get('streak', 0)} | "
        f"📅 dailyLogin {d.get('dailyLogin')}"
    )
    return d


# ============================================================
# LOGIN
# ============================================================
def probe_variants(cfg, token):
    results = []
    for prefix, device in (("", True), ("Bearer ", True), ("", False), ("Bearer ", False)):
        headers = build_headers(cfg, jwt=token, prefix=prefix, device=device)
        code, data, err = http_json(cfg, "GET", "/checkUser", headers)
        ok = bool(data and data.get("status") is True)
        results.append({
            "prefix": prefix, "device": device,
            "code": code, "data": data, "err": err, "ok": ok,
        })
        if ok:
            break
    return results


def extract_token_from_text(text):
    token = normalize_jwt(text)
    if jwt_looks_valid(token):
        return token
    # response JSON ya kahin bhi embedded token
    for m in re.finditer(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", text or ""):
        return m.group(0)
    return token


def cmd_login(cfg, cfg_path, args):
    raw = args.token
    if raw:
        path = os.path.expanduser(raw)
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    raw = f.read()
                log(f"Response file padha: {path}")
            except Exception as e:
                log(f"File read error: {e}", "err")
                return 1
    if not raw:
        if not sys.stdin.isatty():
            raw = sys.stdin.read()
        else:
            raw = input("JWT token ya login response paste karo: ").strip()

    token = extract_token_from_text(raw or "")
    if not token:
        log("Token khali hai.", "err")
        return 1
    if not jwt_looks_valid(token):
        log(f"JWT format galat hai: {mask_token(token)} ({len(token)} chars). "
            f"3 dot-separated parts hone chahiye.", "err")
        return 1

    exp = jwt_expiry(token)
    log(f"Token verify ho raha hai ({mask_token(token)}, {len(token)} chars)...")
    results = probe_variants(cfg, token)
    good = [r for r in results if r["ok"]]

    if not good:
        log("Token server ne reject kar diya:", "err")
        for r in results:
            label = ("Bearer" if r["prefix"] else "Raw") + (" + device" if r["device"] else " + minimal")
            log(f"  {label}: {describe_error(r['code'], r['data'], r['err'])}", "err")
        blocked = False
        for r in results:
            msg = str((r["data"] or {}).get("message", "")).lower()
            if r["code"] == 400 and "meta" in msg:
                blocked = True
        if blocked:
            log("Aapka hosting IP (VPS/datacenter) ProRewards block kar raha hai. "
                "Phone/mobile network ya Indian residential proxy use karo.", "warn")
        if exp and exp < datetime.now():
            log(f"Token expired hai: {exp:%Y-%m-%d %H:%M:%S}", "warn")
        return 1

    r = good[0]
    data = r["data"]
    ud = data.get("userData") or {}
    cfg.update({
        "jwt": token,
        "auth_prefix": r["prefix"],
        "auth_device": r["device"],
    })
    save_config(cfg_path, cfg)

    print()
    log("LOGIN SUCCESSFUL!", "ok")
    print(f"  👤 Name      : {ud.get('name', '?')}")
    print(f"  📱 Phone     : {ud.get('phoneNumber', 'N/A')}")
    print(f"  🆔 Pro ID    : {ud.get('_id', '?')}")
    print(f"  💰 Wallet    : {data.get('wallet', 0)} coins")
    print(f"  🔥 Streak    : {data.get('streak', 0)} days")
    print(f"  🎡 Spins     : used {data.get('spins', {}).get('used', 0) if isinstance(data.get('spins'), dict) else '?'}"
          f" | scratch cards: {data.get('scratchCardCount', 0)}")
    if exp:
        print(f"  ⏳ Expiry    : {exp:%Y-%m-%d %H:%M:%S}")
    print(f"  📁 Config    : {cfg_path}")
    return 0


# ============================================================
# STATUS
# ============================================================
def cmd_status(cfg, args):
    if not ensure_login(cfg):
        return 1
    code, d, err = api_get(cfg, "/checkUser")
    if not (d and d.get("status") is True):
        log(f"Status fail: {describe_error(code, d, err)}", "err")
        return 1
    ud = d.get("userData") or {}
    spins = d.get("spins") if isinstance(d.get("spins"), dict) else {}
    print()
    print(paint("━━━ PROREWARDS ACCOUNT ━━━", "bold"))
    print(f"👤 Name          : {ud.get('name', '?')}")
    print(f"📱 Phone         : {ud.get('phoneNumber', 'N/A')}")
    print(f"🆔 Pro ID        : {ud.get('_id', '?')}")
    print(f"💰 Wallet        : {d.get('wallet', 0)} coins")
    print(f"📅 Daily Login   : {'✅ claimed' if d.get('dailyLogin') else '⏳ pending'}")
    print(f"🔥 Streak        : {d.get('streak', 0)} days")
    print(f"🎡 Spins         : {spins.get('used', 0)}/{spins.get('received', 0)} used")
    print(f"🎟 Scratch Cards : {d.get('scratchCardCount', 0)}")
    print(f"🔁 Auth mode     : {'Bearer ' if cfg.get('auth_prefix') else 'raw'}"
          f" + {'device headers' if cfg.get('auth_device', True) else 'minimal headers'}")

    code2, st, _ = api_get(cfg, "/user/stats")
    if st and st.get("status"):
        s = st.get("response") or {}
        print(paint("━━━ EARNINGS SUMMARY ━━━", "bold"))
        print(f"📈 Today's earn  : {s.get('todaysEarnings', 0)} coins")
        print(f"🎡 Spin earnings : {s.get('spinWheelEarnings', 0)} coins")
        print(f"🎟 Scratch earn  : {s.get('totalScratchCardEarnings', 0)} coins")
        print(f"👥 Refer earnings: {s.get('totalReferEarnings', 0)} coins")
    print()
    return 0


# ============================================================
# DAILY STREAK CHECK-IN
# ============================================================
def run_streak(cfg):
    code, d, err = api_get(cfg, "/checkUser")
    if not (d and d.get("status")):
        log(f"Streak check fail: {describe_error(code, d, err)}", "err")
        return False
    if d.get("dailyLogin"):
        log("Daily streak reward already claimed aaj ke liye.")
        return True

    log("Daily streak reward pending hai -> claim kar raha hoon...")
    code, r, err = api_post(cfg, "/streakCheck", {"Streakchecked": True})
    if r and r.get("status"):
        log(f"Daily streak claimed! {r.get('message', '')}", "ok")
        print_wallet(cfg)
        return True
    log(f"Streak claim fail: {describe_error(code, r, err)}", "err")
    return False


# ============================================================
# SPIN WHEEL
# ============================================================
def describe_spin(result):
    if not isinstance(result, dict):
        return str(result)
    r_type = str(result.get("rType", ""))
    value = result.get("rValue", "?")
    partner = (result.get("partnerDetails") or {}).get("name") if isinstance(result.get("partnerDetails"), dict) else None
    if r_type == "1":
        label = f"{value} coins"
    elif r_type == "2":
        label = f"Partner reward ({value})" + (f" - {partner}" if partner else "")
    elif r_type == "3":
        label = f"Scratch card / reward ({value})"
    else:
        label = f"rType={r_type} rValue={value}"
    return label


def _fetch_spin_data(cfg):
    code, d, err = api_get(cfg, "/user/spindata/")
    if not (d and d.get("status")):
        return None, describe_error(code, d, err)
    try:
        payload = spin_decrypt(d.get("response", ""))
        return payload, None
    except Exception as e:
        return None, f"Spin data decrypt fail: {e}"


def run_spin(cfg):
    payload, err = _fetch_spin_data(cfg)
    if payload is None:
        log(f"Spin data fail: {err}", "err")
        return 0

    spin_data = payload.get("spinData") or {}
    left = int(spin_data.get("received", 0)) - int(spin_data.get("used", 0))
    if left <= 0:
        log(f"Spin available nahi hai ({spin_data.get('used', 0)}/{spin_data.get('received', 0)} used).")
        return 0

    log(f"🎡 Spins available: {left}")
    claimed = 0
    while left > 0:
        result = payload.get("spinResult")
        if not result:
            log("Server ne spinResult nahi diya.", "warn")
            break
        encrypted = spin_encrypt(result)
        code, r, err = api_post(cfg, "/user/spinUpdate", {"spinAmount": encrypted})
        if not (r and r.get("status")):
            log(f"spinUpdate fail: {describe_error(code, r, err)}", "err")
            break
        claimed += 1
        log(f"🎉 Spin #{claimed}: {describe_spin(result)}", "ok")
        time.sleep(1.2)  # chhota gap

        payload, err = _fetch_spin_data(cfg)
        if payload is None:
            log(f"Refresh fail: {err}", "err")
            break
        spin_data = payload.get("spinData") or {}
        left = int(spin_data.get("received", 0)) - int(spin_data.get("used", 0))

    log(f"Spin session complete: {claimed} spin(s) claimed.")
    return claimed


# ============================================================
# SCRATCH CARDS
# ============================================================
def run_scratch(cfg):
    code, chk, err = api_get(cfg, "/checkUser")
    if not (chk and chk.get("status")):
        log(f"Scratch check fail: {describe_error(code, chk, err)}", "err")
        return 0
    uid = (chk.get("userData") or {}).get("_id")
    if not uid:
        log("User ID nahi mila.", "err")
        return 0

    code, d, err = api_get(cfg, f"/GetScratchCards/{uid}/16")
    if not (d and d.get("status")):
        log(f"Scratch cards fetch fail: {describe_error(code, d, err)}", "err")
        return 0

    resp = d.get("response") or {}
    cards = resp.get("scratchCards") or []
    unused = [c for c in cards if isinstance(c, dict) and not c.get("is_used")]
    if not unused:
        log(f"Unused scratch card nahi hai (total {len(cards)} cards, sab used).")
        return 0

    log(f"🎟 {len(unused)} unused scratch card mile -> claim kar raha hoon...")
    claimed = 0
    for card in unused:
        sid = card.get("_id")
        if not sid:
            continue
        code, r1, err = api_post(cfg, "/GetSingle_ScratchCard", {"scratch_id": sid})
        if not (r1 and r1.get("status")):
            log(f"  Reveal fail ({sid}): {describe_error(code, r1, err)}", "err")
            continue
        amount = (r1.get("response") or {}).get("amount", "?")
        code, r2, err = api_post(cfg, "/useScratch", {"scratchId": sid, "isUsed": True})
        if r2 and r2.get("status"):
            claimed += 1
            log(f"  🎉 Scratch card claimed: +{amount} coins", "ok")
        else:
            log(f"  useScratch fail ({sid}): {describe_error(code, r2, err)}", "err")
        time.sleep(0.8)

    log(f"Scratch session complete: {claimed} card(s) claimed.")
    return claimed


# ============================================================
# AUTO PROFILER SURVEYS
# ============================================================
def run_surveys(cfg):
    code, d, err = api_get(cfg, "/user/nudge")
    if not (d and d.get("status")):
        log(f"Nudge fetch fail: {describe_error(code, d, err)}", "err")
        return 0
    nudge = d.get("nudge") or {}
    if not nudge.get("show"):
        log("Abhi koi profiler survey available nahi hai.")
        return 0

    info = nudge.get("survey") or {}
    current_id = info.get("surveyId")
    survey_type = info.get("surveyType", "other_profiler")
    survey_name = info.get("name", "Profiler Survey")
    payout = info.get("payout", 0)
    if not current_id:
        log("Nudge me surveyId nahi mila.", "warn")
        return 0

    log(f"🎯 Survey found: {survey_name} | id {current_id} | ~{payout} coins")
    done = 0
    coins = 0

    while current_id:
        code, sd, err = api_get(cfg, f"/user/universal/survey/{current_id}")
        if not (sd and sd.get("status")):
            log(f"Survey fetch fail ({current_id}): {describe_error(code, sd, err)}", "err")
            break

        survey_data = ((sd.get("response") or {}).get("surveyData") or {})
        questions = survey_data.get("questions") or []
        if not questions:
            log("Survey me questions nahi mile, skip.", "warn")
            break

        answers = []
        for q in questions:
            options = q.get("option") or []
            if not options:
                continue
            sel = random.choice(options)
            answers.append({
                "questionId": q.get("_id"),
                "optionId": sel.get("_id"),
                "answer": sel.get("value"),
                "preCode": sel.get("preCode", "1"),
            })

        code, sr, err = api_post(cfg, "/user/survey/submission", {
            "surveyId": current_id,
            "surveyType": survey_type,
            "questionData": answers,
        })
        if sr and sr.get("status"):
            resp = sr.get("response") or {}
            reward = resp.get("rewardEarned", 0)
            done += 1
            coins += reward
            log(f"✅ Survey #{done} submitted: +{reward} coins", "ok")
            next_id = ((resp.get("nextProfiler") or {}).get("surveyId")
                       if isinstance(resp.get("nextProfiler"), dict) else None)
            if next_id:
                current_id = next_id
                delay = float(cfg.get("survey_delay", 3))
                log(f"⛓ Next survey in chain: {current_id} (waiting {delay}s)")
                time.sleep(delay)
            else:
                log("🏁 Profiler chain complete.")
                break
        else:
            log(f"Survey submit fail: {describe_error(code, sr, err)}", "err")
            break

    log(f"Survey session: {done} completed, +{coins} coins")
    if done:
        print_wallet(cfg)
    return done


# ============================================================
# GAMEZOP AUTO FARM
# ============================================================
def run_farm(cfg, limit=0, delay=None):
    code, chk, err = api_get(cfg, "/checkUser")
    if not (chk and chk.get("status")):
        log(f"Farm check fail: {describe_error(code, chk, err)}", "err")
        return 0
    ud = chk.get("userData") or {}
    pro_id = ud.get("_id")
    if not pro_id:
        log("Pro user ID nahi mila.", "err")
        return 0

    wallet_before = chk.get("wallet", 0)
    code, d, err = api_get(cfg, "/user/allOffer/GameZop/0/15")
    if not (d and d.get("status")):
        log(f"Offers fetch fail: {describe_error(code, d, err)}", "err")
        return 0

    offers = []
    for item in (d.get("response") or []):
        if isinstance(item, dict) and len(str(item.get("_id", ""))) == 24:
            offers.append((item["_id"], item.get("name", "Unknown Game")))
    if limit and limit > 0:
        offers = offers[:limit]

    if not offers:
        log("Koi GameZop offer nahi mila.")
        return 0

    wait_s = float(cfg.get("farm_delay", 55) if delay is None else delay)
    cooldown = int(cfg.get("cooldown", 60))
    log(f"🎮 GameZop offers: {len(offers)} | per-offer wait: {wait_s}s")
    log(f"💰 Wallet before: {wallet_before} coins")

    claimed = 0
    hit_daily = False
    for idx, (oid, name) in enumerate(offers, 1):
        log(f"[{idx}/{len(offers)}] Postback {name} ...")
        payload = {"userId": pro_id, "offerId": oid, "minPlayed": 1, "counting": 3}
        code, r, err = api_post(cfg, "/gameZop/postBack", payload)

        if code == 200:
            claimed += 1
            log("  ✅ CLAIMED +1 coin", "ok")
        elif code == 400 and "daily limit" in str((r or {}).get("message", "")).lower():
            hit_daily = True
            log("  ⛔ Daily limit reached (GameZop max 5 games/day). Reset ~05:30 IST ke baad dobara try karo.", "warn")
            break
        elif code == 429:
            log(f"  ⚠️ Rate limit (2 req/min), {cooldown}s cooldown...", "warn")
            time.sleep(cooldown)
            code, r, err = api_post(cfg, "/gameZop/postBack", payload)
            if code == 200:
                claimed += 1
                log("  ✅ CLAIMED +1 coin (retry)", "ok")
            elif code == 400 and "daily limit" in str((r or {}).get("message", "")).lower():
                hit_daily = True
                log("  ⛔ Daily limit reached (GameZop max 5 games/day). Reset ~05:30 IST ke baad dobara try karo.", "warn")
                break
            else:
                log(f"  ❌ Retry fail: {describe_error(code, r, err)}", "err")
        else:
            log(f"  ❌ Fail [{code}]: {describe_error(code, r, err)}", "err")

        if idx < len(offers):
            log(f"  ⏳ Waiting {wait_s}s before next game...")
            time.sleep(wait_s)

    print_wallet(cfg)
    log(f"Farm session complete: {claimed} game(s) claimed."
        + (" Daily limit hit — next reset ~05:30 IST." if hit_daily else ""))
    return claimed


# ============================================================
# OFFERS INFO
# ============================================================
def cmd_offers(cfg, args):
    if not ensure_login(cfg):
        return 1
    code, d, err = api_get(cfg, "/user/allOffer/GameZop/0/15")
    if d and d.get("status"):
        print(paint("🎮 GAMEZOP OFFERS", "bold"))
        print("   (Note: GameZop max 5 games/day = 5 coins; rate limit 2 req/min; reset ~05:30 IST)")
        for i, item in enumerate(d.get("response") or [], 1):
            if isinstance(item, dict) and len(str(item.get("_id", ""))) == 24:
                print(f"  {i:2d}. {item.get('name', '?')}  (id: {item.get('_id')})")
    else:
        log(f"GameZop offers fetch fail: {describe_error(code, d, err)}", "err")

    code, s, err = api_get(cfg, "/user/mix/allSurveys/0/10")
    if s and s.get("status"):
        print(paint("📋 AVAILABLE SURVEYS", "bold"))
        for i, item in enumerate(s.get("response") or [], 1):
            if isinstance(item, dict):
                print(f"  {i:2d}. {item.get('name', '?')} | {item.get('category', '?')} | "
                      f"~{item.get('payout', 0)} coins | type={item.get('surveyType', '?')}")
    else:
        log(f"Surveys fetch fail: {describe_error(code, s, err)}", "err")
    return 0


# ============================================================
# APP / OFFERWALL TASKS (install, registration, social, review)
# ============================================================
def _strip_html(raw):
    import html as _html
    txt = re.sub(r"(?is)<(?:br|/p|/li|/h[1-6]|/div|/tr|/ul|/ol)[^>]*>", "\n", raw or "")
    txt = re.sub(r"(?s)<[^>]+>", " ", txt)
    txt = _html.unescape(txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n", txt)
    return txt.strip()


def cmd_apps(cfg, args):
    page = max(0, int(args.page))
    limit = max(1, min(50, int(args.limit)))
    code, d, err = api_get(cfg, f"/user/allOffer/All/{page}?limit={limit}")
    if not (d and d.get("status")):
        log(f"App offers fetch fail: {describe_error(code, d, err)}", "err")
        return 1

    offers = d.get("response") or []
    if not offers:
        log(f"Page {page} par koi app offer nahi mila.")
        return 0

    print(paint(f"📱 APP / OFFERWALL TASKS (page {page})", "bold"))
    print("   (Note: inhe scripts auto-complete nahi kar sakta — real install/registration/")
    print("    proof chahiye. Coins partner postback se automatically credit hote hain.)")
    shown = 0
    for i, o in enumerate(offers, 1):
        if not isinstance(o, dict):
            continue
        try:
            pay = float(o.get("totalPayOutAmt") or 0)
        except Exception:
            pay = 0.0
        if pay < float(getattr(args, "min_pay", 0) or 0):
            continue
        shown += 1
        print(f"  {i:2d}. {o.get('name', '?')} | {pay:g} coins | {o.get('category', '?')} | id={o.get('_id', '?')}")
    if not shown:
        log("Is filter/page par koi offer nahi mila.")
    elif shown >= 10:
        print(f"   Aur offers: python pro_cli.py apps --page {page + 1}")
    return 0


def cmd_appinfo(cfg, args):
    oid = (args.offer_id or "").strip()
    if not oid:
        log("Offer ID do: python pro_cli.py appinfo <offerId>", "err")
        return 1
    code, d, err = api_get(cfg, f"/user/offerDeatil/{oid}")
    if not (d and d.get("offerInfo")):
        log(f"Offer detail fail: {describe_error(code, d, err)}", "err")
        return 1

    oi = d["offerInfo"]
    print(paint(f"📱 {oi.get('name', '?')}", "bold"))
    print(f"   Payout   : {oi.get('totalPayOutAmt', '?')} coins")
    if oi.get("package_name"):
        print(f"   Package  : {oi.get('package_name')}")
    for rw in (oi.get("rewards") or []):
        if not isinstance(rw, dict):
            continue
        verify = rw.get("ai_verification_type") or "partner_postback"
        print(f"   Task     : {rw.get('level', '?')}")
        print(f"   Reward   : {rw.get('payOutAmount', '?')} coins | verify={verify}"
              + (f" | max_retry={rw.get('max_retry')}" if rw.get("max_retry") else ""))
        for pf in (rw.get("proof_points") or []):
            if isinstance(pf, dict):
                print(f"   Proof    : {pf.get('label', pf.get('field_name', '?'))}"
                      f" ({pf.get('field_type', '?')}{', required' if pf.get('is_required') else ''})")
    desc = _strip_html(oi.get("description"))
    if desc:
        print(paint("   Steps:", "bold"))
        for line in desc.splitlines()[:25]:
            line = line.strip()
            if line:
                print(f"     {line[:220]}")
    tips = _strip_html(oi.get("important_tips"))
    if tips:
        print(paint("   Tips:", "bold"))
        for line in tips.splitlines()[:8]:
            line = line.strip()
            if line:
                print(f"     {line[:220]}")
    print(f"   Start    : python pro_cli.py start {oid} --open")
    return 0


def cmd_start(cfg, args):
    oid = (args.offer_id or "").strip()
    if not oid:
        log("Offer ID do: python pro_cli.py start <offerId> [--open]", "err")
        return 1
    code, chk, err = api_get(cfg, "/checkUser")
    if not (chk and chk.get("status")):
        log(f"User check fail: {describe_error(code, chk, err)}", "err")
        return 1
    uid = (chk.get("userData") or {}).get("_id")
    if not uid:
        log("Pro user ID nahi mila.", "err")
        return 1

    code, d, err = api_post(cfg, "/start/newUserOffer", {
        "clicked": True, "userId": uid, "offerId": oid,
    })
    if not (d and d.get("status")):
        log(f"Offer start fail: {describe_error(code, d, err)}", "err")
        return 1

    resp = d.get("response") or {}
    link = resp.get("trackLink")
    click_id = (resp.get("launchData") or {}).get("clickId")
    if not link:
        log("trackLink nahi mila.", "err")
        return 1
    log(f"Offer start ho gaya | clickId: {click_id or '-'}", "ok")
    print(f"🔗 Track link : {link}")
    log("Is link ko phone browser me kholo, task pura karo. Reward partner postback se auto-credit hoga.", "info")

    if getattr(args, "open", False):
        opened = False
        try:
            import shutil
            import subprocess
            if shutil.which("termux-open-url"):
                subprocess.Popen(["termux-open-url", link],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                opened = True
        except Exception as e:
            log(f"termux-open-url fail: {e}", "warn")
        if not opened:
            try:
                import webbrowser
                opened = bool(webbrowser.open(link))
            except Exception as e:
                log(f"Browser open fail: {e}", "warn")
        if opened:
            log("Browser me khol diya.", "ok")
        else:
            log("Browser auto-open nahi hua — link copy karke browser me kholo.", "warn")
    return 0


# ============================================================
# DIAGNOSTICS
# ============================================================
def cmd_diag(cfg, args):
    token = cfg.get("jwt", "")
    print(paint("🩺 DIAGNOSTICS", "bold"))
    print(f"  🌐 Saved proxy   : {cfg.get('proxy') or 'None'}")
    print(f"  🔁 Auth mode     : {'Bearer ' if cfg.get('auth_prefix') else 'raw'}"
          f" + {'device' if cfg.get('auth_device', True) else 'minimal'} headers")
    print(f"  🔑 Token         : {mask_token(token)} ({len(token)} chars)")

    r, err = _raw_request("GET", "https://api.ipify.org", None, None, None, 10)
    print(f"  📡 Outbound IP   : {r.text.strip() if r is not None else ('error: ' + str(err))}")

    proxies_to_test = [("Direct", None)]
    if cfg.get("proxy"):
        p = cfg["proxy"]
        proxies_to_test.append(("Proxy", {"http": p, "https": p}))

    for label, px in proxies_to_test:
        for mlabel, prefix in (("Raw", ""), ("Bearer", "Bearer ")):
            headers = build_headers(cfg, jwt=token, prefix=prefix, device=True)
            r, err = _raw_request("GET", BASE_URL + "/checkUser", headers, None, px, 20)
            if r is None:
                print(f"  • {mlabel} / {label}: ❌ {err}")
                continue
            try:
                body = r.json()
                msg = body.get("message", "")
                wallet = body.get("wallet")
                extra = f"wallet={wallet}" if body.get("status") else str(msg)[:70]
            except Exception:
                extra = (r.text or "")[:70]
            mark = "✅" if r.status_code in (200, 201) and '"status":true' in r.text else "❌"
            print(f"  • {mlabel} / {label}: {mark} HTTP {r.status_code} {extra}")

    result = probe_variants(cfg, token) if token else []
    if result and not any(x["ok"] for x in result):
        log("Saved token abhi kaam nahi kar raha (expired/blocked). Naya token login karo.", "warn")
    return 0


# ============================================================
# ALL / LOOP
# ============================================================
def run_all(cfg, limit=0, delay=None, skip_farm=False):
    log("════════ AUTO RUN START ════════", "bold")
    if not ensure_login(cfg):
        return

    def safe(name, fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except KeyboardInterrupt:
            raise
        except Exception as e:
            log(f"{name} error: {e}", "err")
            return None

    safe("Streak", run_streak, cfg)
    safe("Spin", run_spin, cfg)
    safe("Scratch", run_scratch, cfg)
    safe("Survey", run_surveys, cfg)
    if not skip_farm:
        safe("Farm", run_farm, cfg, limit, delay)
    print_wallet(cfg)
    log("════════ AUTO RUN DONE ════════", "bold")


def cmd_loop(cfg, args):
    if not ensure_login(cfg):
        return 1
    interval = max(60, int(args.interval))
    log(f"🔁 Loop mode start: har {interval}s me auto earn run hoga (Ctrl+C to stop)")
    while True:
        try:
            run_all(cfg, limit=args.limit, delay=args.delay, skip_farm=args.skip_farm)
        except KeyboardInterrupt:
            raise
        except Exception as e:
            log(f"Loop iteration error: {e}", "err")
        next_at = datetime.fromtimestamp(time.time() + interval)
        log(f"😴 Sleeping {interval}s ... next run ~ {next_at:%H:%M:%S}. Ctrl+C = stop")
        time.sleep(interval)


# ============================================================
# PROXY / LOGOUT
# ============================================================
def cmd_proxy(cfg, cfg_path, args):
    url = (args.url or "").strip()
    if not url:
        print(f"Current proxy: {cfg.get('proxy') or 'None'}")
        print("Usage: python pro_cli.py proxy http://user:pass@host:port   |   proxy none")
        return 0
    if url.lower() == "none":
        cfg["proxy"] = ""
        save_config(cfg_path, cfg)
        log("Proxy hata diya.", "ok")
        return 0
    if not re.match(r"^(https?|socks5h?|socks4a?)://", url, re.I):
        log("Proxy URL scheme ke saath do: http://ip:port ya socks5://ip:port", "err")
        return 1
    cfg["proxy"] = url
    save_config(cfg_path, cfg)
    log(f"Proxy set: {url}", "ok")
    return 0


def cmd_logout(cfg, cfg_path):
    cfg["jwt"] = ""
    cfg["auth_prefix"] = ""
    cfg["auth_device"] = True
    save_config(cfg_path, cfg)
    log("Logout ho gaya (token hata diya).", "ok")
    return 0


# ============================================================
# MAIN
# ============================================================
def build_parser():
    parser = argparse.ArgumentParser(
        prog="pro_cli.py",
        description="ProRewards Auto Earner CLI (Termux, no Telegram)",
    )
    parser.add_argument(
        "--config",
        default=os.environ.get("PRO_CONFIG", os.path.expanduser("~/.prorewards_cli.json")),
        help="Config file path (default: ~/.prorewards_cli.json)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("login", help="JWT token ya login-response JSON file se login")
    p.add_argument("token", nargs="?", help="JWT token ya response JSON file ka path")
    p.set_defaults(func="login")

    sub.add_parser("status", help="Wallet, streak, spins, stats dikhao").set_defaults(func="status")
    sub.add_parser("daily", help="Daily streak + spin + scratch auto claim").set_defaults(func="daily")
    sub.add_parser("streak", help="Sirf daily streak check-in").set_defaults(func="streak")
    sub.add_parser("spin", help="Spin wheel auto claim").set_defaults(func="spin")
    sub.add_parser("scratch", help="Unused scratch cards auto claim").set_defaults(func="scratch")
    sub.add_parser("survey", help="Auto Profiler surveys").set_defaults(func="survey")

    p = sub.add_parser("farm", help="GameZop auto farm")
    p.add_argument("--limit", type=int, default=0, help="Max offers (0 = sab)")
    p.add_argument("--delay", type=float, default=None, help="Per-offer wait seconds (default 55)")
    p.set_defaults(func="farm")

    p = sub.add_parser("all", help="Daily + survey + farm sab ek baar")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--delay", type=float, default=None)
    p.add_argument("--skip-farm", action="store_true")
    p.set_defaults(func="all")

    p = sub.add_parser("loop", help="Continuous auto earn (scheduler)")
    p.add_argument("--interval", type=int, default=1800, help="Seconds between runs (default 1800)")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--delay", type=float, default=None)
    p.add_argument("--skip-farm", action="store_true")
    p.set_defaults(func="loop")

    sub.add_parser("offers", help="GameZop offers + surveys list").set_defaults(func="offers")

    p = sub.add_parser("apps", help="App/offerwall tasks list (install, registration, social)")
    p.add_argument("--page", type=int, default=0, help="Page number (default 0)")
    p.add_argument("--limit", type=int, default=10, help="Offers per page (default 10)")
    p.add_argument("--min", dest="min_pay", type=float, default=0, help="Min payout filter (coins)")
    p.set_defaults(func="apps")

    p = sub.add_parser("appinfo", help="App offer ke exact steps / proof requirement dekho")
    p.add_argument("offer_id", help="Offer ID (apps command se lo)")
    p.set_defaults(func="appinfo")

    p = sub.add_parser("start", help="App offer ka tracking link banao / browser me kholo")
    p.add_argument("offer_id", help="Offer ID")
    p.add_argument("--open", action="store_true", help="Link ko phone browser me kholo")
    p.set_defaults(func="start")

    sub.add_parser("diag", help="Connection / proxy / token diagnostics").set_defaults(func="diag")

    p = sub.add_parser("proxy", help="Proxy set/remove (e.g. Indian residential proxy)")
    p.add_argument("url", nargs="?")
    p.set_defaults(func="proxy")

    sub.add_parser("logout", help="Saved token remove karo").set_defaults(func="logout")
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    cfg_path = os.path.expanduser(args.config)
    cfg = load_config(cfg_path)

    try:
        if args.func == "login":
            return cmd_login(cfg, cfg_path, args)
        if args.func == "status":
            return cmd_status(cfg, args)
        if args.func == "diag":
            return cmd_diag(cfg, args)
        if args.func == "proxy":
            return cmd_proxy(cfg, cfg_path, args)
        if args.func == "logout":
            return cmd_logout(cfg, cfg_path)

        if not ensure_login(cfg):
            return 1

        if args.func == "daily":
            run_streak(cfg)
            run_spin(cfg)
            run_scratch(cfg)
            print_wallet(cfg)
            return 0
        if args.func == "streak":
            return 0 if run_streak(cfg) else 1
        if args.func == "spin":
            run_spin(cfg)
            return 0
        if args.func == "scratch":
            run_scratch(cfg)
            return 0
        if args.func == "survey":
            run_surveys(cfg)
            return 0
        if args.func == "farm":
            run_farm(cfg, limit=args.limit, delay=args.delay)
            return 0
        if args.func == "offers":
            return cmd_offers(cfg, args)
        if args.func == "apps":
            return cmd_apps(cfg, args)
        if args.func == "appinfo":
            return cmd_appinfo(cfg, args)
        if args.func == "start":
            return cmd_start(cfg, args)
        if args.func == "all":
            run_all(cfg, limit=args.limit, delay=args.delay, skip_farm=args.skip_farm)
            return 0
        if args.func == "loop":
            return cmd_loop(cfg, args)
    except KeyboardInterrupt:
        print()
        log("Stopped by user (Ctrl+C).", "warn")
        return 130
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
