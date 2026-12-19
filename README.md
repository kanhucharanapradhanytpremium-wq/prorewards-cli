# ProRewards Auto Earner CLI

**Termux-friendly Python CLI** for automating ProRewards daily rewards — no Telegram bot, no
`pycryptodome`, no heavy dependencies. Sirf `requests` chahiye.

> ⚠️ **Unofficial project.** Ye ProRewards ka official client nahi hai. Apne hi account par
> personal/educational use ke liye banao. Apna JWT token kabhi public mat karo.

## ✨ Features

- 🔥 **Daily streak** auto check-in
- 🎡 **Spin wheel** auto claim — AES-256-CBC encrypted API (pure-Python AES embedded)
- 🎟 **Scratch cards** auto reveal + claim
- 📋 **Profiler surveys** auto chain (nudge → questions → submit → next)
- 🎮 **GameZop farm** — real `/gameZop/postBack` calls, built-in rate-limit handling
- 📱 **Offerwall explorer** — `apps`, `appinfo`, `start` (tracking link + `--open`)
- 🔁 **Loop/scheduler** — background me din bhar auto run
- 🛡 **Diagnostics** — IP, raw vs Bearer auth, proxy fallback check
- 🎨 Colored terminal output, JSON config (`chmod 600`), proxy support

## 📦 Install (Termux)

```bash
pkg update -y && pkg install python -y
pip install requests
git clone https://github.com/kanhucharanapradhanytpremium-wq/prorewards-cli.git
cd prorewards-cli
```

## 🚀 Quick Start

```bash
# 1) Login (apna raw JWT token do — "Bearer " ke bina)
python pro_cli.py login <YOUR_JWT_TOKEN>

# 2) Account status dekho
python pro_cli.py status

# 3) Daily free rewards claim karo (streak + spin + scratch)
python pro_cli.py daily

# 4) GameZop farm (max 5 games/day, 2 req/min)
python pro_cli.py farm

# 5) Sab kuch + continuous mode
python pro_cli.py loop --interval 1800
```

Config default: `~/.prorewards_cli.json` (permissions `600`). Custom path: `--config <path>`
ya env `PRO_CONFIG`.

## 🧾 Commands

| Command | Description |
|---|---|
| `login <jwt\|file>` | Token verify karke save karo (raw/Bearer + headers auto-detect) |
| `status` | Wallet, streak, spins, scratch cards, earnings summary |
| `daily` | Streak + spin + scratch auto claim |
| `streak` | Sirf daily streak check-in |
| `spin` | Spin wheel auto claim |
| `scratch` | Unused scratch cards auto claim |
| `survey` | Profiler survey chain auto complete |
| `farm [--limit N] [--delay S]` | GameZop auto farm (default delay 55s) |
| `all [--limit N] [--delay S] [--skip-farm]` | Sab kuch ek baar |
| `loop [--interval 1800] [--skip-farm]` | Continuous auto scheduler |
| `offers` | GameZop offers + surveys list |
| `apps [--page N] [--limit N] [--min COINS]` | App / offerwall tasks list |
| `appinfo <offerId>` | Offer steps, payout, verification/proof requirements |
| `start <offerId> [--open]` | Tracking link generate karo, `--open` se browser me kholo |
| `diag` | Outbound IP, proxy, raw vs Bearer check |
| `proxy <url\|none>` | Proxy set/remove (Indian mobile/residential IP) |
| `logout` | Saved token hatao |

## ⚙️ How it works (short)

- **Auth**: raw `authorization: <jwt>` header (Bearer variant server par HTTP 500 deta hai).
  Script dono variants + device/minimal headers try karke working combo save karti hai.
- **IP**: ProRewards datacenter/VPS IPs block karta hai (HTTP 400 `"Meta"`). Mobile/residential
  Indian IP chahiye (Jio/Airtel hotspot ya Indian proxy).
- **Spin encryption**: `/user/spindata/` encrypted response app bundle ke constant se
  AES-256-CBC decrypt hota hai; `spinUpdate` payload wahi key se encrypt hota hai.
  Pure-Python AES implementation script me hai.
- **GameZop limits**: server-side **5 games/day** aur **2 requests/min** (rate-limit headers).
  Pehle 5 games hi daily claim hote hain, baaki offers catalog hain. Limit bypass nahi hoti.
- **Offerwall tasks**: install/registration/social offers third-party partner verification
  par depend karte hain — inke liye `apps` → `appinfo` → `start --open` workflow hai; coins
  partner postback ke baad automatically credit hote hain.
- **Devices IDs**: koi hardcoded personal device/FCM ID nahi hai. `appinstanceid` har install
  par random generate hota hai; `fcmtoken` optional hai (config me chaho to daal sakte ho).

## 🖥 Background run (Termux)

```bash
nohup python pro_cli.py loop --interval 1800 > pro_cli.log 2>&1 &
tail -f pro_cli.log
```

`Ctrl+C` se foreground loop band hota hai. Boot par auto-start ke liye `Termux:Boot` ya cron use karo.

## 📁 Project structure

```
pro_cli.py          # Main CLI (single file, ~1350 lines)
PRO_CLI_GUIDE.md    # Detailed Hinglish guide (install, commands, notes, limits)
requirements.txt    # requests
LICENSE             # MIT
```

## ⚠️ Notes & Disclaimer

- **Token/credentials**: `~/.prorewards_cli.json` me aapka JWT hota hai — kabhi commit/share
  mat karo. `.gitignore` already config/logs ignore karta hai.
- **Terms**: Ye unofficial automation hai; ProRewards app ki terms ke against ho sakta hai.
  Account ban/restriction ka risk aapka hai — apne hi account par zimmedari se use karo.
- **No fake claims**: Offerwall tasks ko fake claim/verify bypass karne ki koshish mat karo.
- **API changes**: App update se endpoints/limits badal sakte hain. Kaam na kare to `diag`
  chalao.

## 📄 License

MIT — see [LICENSE](LICENSE).
