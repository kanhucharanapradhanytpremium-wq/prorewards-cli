# ProRewards Auto Earner CLI — Detailed Guide (Termux)

Telegram bot ki koi zaroorat nahi — sirf ek Python script jo Android (Termux) ya kisi bhi
Linux/macOS terminal par chalti hai. API logic ProRewards mobile app/server ke saath
directly baat karta hai.

> ⚠️ **Apna JWT token kabhi public mat karo.** Token aapke ProRewards account ka full access
> hai. Is repo me koi token/credential nahi hai; config file `~/.prorewards_cli.json`
> (permissions `600`) me locally save hoti hai aur `.gitignore` me ignored hai.

## Install (Termux)

```bash
pkg update -y && pkg install python -y
pip install requests
```

Bas itna hi — `pycryptodome` ki zaroorat nahi, AES-256-CBC pure-Python me embedded hai.

## Login (ek baar)

```bash
# Apna JWT token daalo (bina "Bearer " ke)
python pro_cli.py login <YOUR_JWT_TOKEN>

# Ya login response JSON file ka path do
python pro_cli.py login login_resp.json

# Ya interactive paste (safe — command history me token save nahi hoga)
python pro_cli.py login
```

- Token me `Bearer ` mat lagao — raw JWT do (script khud strip kar deta hai).
- Script raw/Bearer aur device/minimal headers ke combinations khud try karke working
  variant dhoondhti hai aur config me save kar deti hai.
- Config save hota hai: `~/.prorewards_cli.json` (permissions `600`).

Token kahan se milega: ProRewards app ke network/login flow se, ya app ke login response
me `jwt`/`token` field hota hai — wahi value ya JSON file `login` command ko do.

## Commands

| Command | Kaam |
|---|---|
| `python pro_cli.py status` | Wallet, streak, spins, scratch, earnings summary |
| `python pro_cli.py daily` | Daily streak + spin wheel + scratch cards auto claim |
| `python pro_cli.py streak` | Sirf daily streak check-in |
| `python pro_cli.py spin` | Spin wheel auto claim (AES encrypted API) |
| `python pro_cli.py scratch` | Unused scratch cards auto claim |
| `python pro_cli.py survey` | Auto Profiler survey chain |
| `python pro_cli.py farm [--limit N] [--delay S]` | GameZop auto farm (default delay 55s) |
| `python pro_cli.py all [--limit N] [--skip-farm]` | Daily + survey + farm sab ek baar |
| `python pro_cli.py loop [--interval 1800]` | Continuous scheduler (har N seconds auto run) |
| `python pro_cli.py offers` | GameZop offers + surveys list |
| `python pro_cli.py apps [--page N] [--min COINS]` | App/offerwall tasks list (install, registration, social) |
| `python pro_cli.py appinfo <offerId>` | Offer ke exact steps, payout, verification/proof requirement |
| `python pro_cli.py start <offerId> [--open]` | Offer ka tracking link banao / browser me kholo |
| `python pro_cli.py diag` | IP, token, raw vs Bearer check |
| `python pro_cli.py proxy http://user:pass@ip:port` | Proxy set (Indian residential/mobile IP) |
| `python pro_cli.py proxy none` | Proxy hatao |
| `python pro_cli.py logout` | Saved token remove |

Global option: `--config <path>` (default `~/.prorewards_cli.json`, env `PRO_CONFIG` bhi chalta hai).

## Examples

```bash
# Daily free rewards (streak + spin + scratch)
python pro_cli.py daily

# GameZop: 5 games/day limit ke saath auto farm
python pro_cli.py farm

# Sab kuch ek baar (farm ke bina — fast daily run)
python pro_cli.py all --skip-farm

# Din bhar auto mode — har 30 min me check karega
python pro_cli.py loop --interval 1800

# App/offerwall tasks browse karo
python pro_cli.py apps --min 30 --page 0
python pro_cli.py appinfo 6b13ecb548bf0ba943139588
python pro_cli.py start 6b13ecb548bf0ba943139588 --open
```

## Background me chalane ke liye (Termux)

```bash
# loop ko background me
nohup python pro_cli.py loop --interval 1800 > pro_cli.log 2>&1 &
tail -f pro_cli.log

# ya Termux:Boot / cron se din me kai baar:
python pro_cli.py all
```

## Important notes

- **IP block**: ProRewards VPS/datacenter IP (Hetzner etc.) block karta hai — HTTP 400
  `"Meta"` aata hai. Mobile/residential Indian IP chahiye (Jio/Airtel phone hotspot ya
  Indian proxy). `diag` se check karo.
- **Auth**: raw `authorization: <jwt>` chalega, `Bearer ` fail hota hai (HTTP 500).
  Script khud sahi variant detect karke save karta hai.
- **Spin API**: `/user/spindata/` response AES-256-CBC encrypted hota hai (app JS bundle
  ka constant). Pure-Python AES script me embedded hai — sirf `requests` chahiye.
  Secret env variable `PROREWARDS_SPIN_SECRET` se override kar sakte ho.
- **GameZop**: server-side limit **max 5 games/day per account** (5 coins) aur
  **2 requests/min**. Har din reset (~00:00 UTC / 05:30 IST) ke baad pehle 5 games hi
  claim hote hain; baaki list catalog ke liye dikhte hain. Extra requests ya doosre
  offerId se limit bypass nahi hoti (400 `Daily Limit Exceeded` / 429 aata hai). Script
  limit hit hone par khud ruk jati hai.
- **Profiler survey**: `/user/nudge` me `show:true` hone par hi available hota hai;
  chain `nextProfiler.surveyId` se automatically complete hoti hai.
- **App / offerwall tasks** (Kissht, Moneyview, Instagram follow, etc.): ye third-party
  partners se aate hain aur real install/registration/screenshot proof maangte hain.
  Inka koi client-side "claim" API nahi hai — reward partner ke server-to-server
  postback par hi milta hai, isliye script inhe auto-complete nahi kar sakti.
  `apps` / `appinfo` se list/steps dekho, `start <offerId> --open` se tracking link
  phone browser me kholo aur task genuinely complete karo; coins partner postback ke
  baad wallet me automatically aa jayenge.
- **Proxy fallback**: saved proxy fail ya non-2xx dene par script direct try karti hai
  (warning ke saath). `trust_env=False` — system `HTTP_PROXY` env vars ignore hote hain.

## Security / Disclaimer

- Ye project sirf personal/educational automation ke liye hai. Apne hi account ke saath
  use karo aur ProRewards ki terms/conditions follow karo.
- Token, proxy credentials, ya config file kisi ke saath share mat karo.
- App/offerwall tasks ko fake claim karne ki koshish mat karo — account ban aur
  withdrawal freeze ho sakta hai.
- API endpoints / limits app updates ke saath badal sakte hain; kaam na kare to
  `diag` chalao aur app ke naye endpoints/headers check karo.
