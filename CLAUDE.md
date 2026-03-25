# ScanRef — Project Context

## What this project is

An influencer offline traffic tracking platform. Influencers create referral links for physical businesses (cafes, shops, restaurants). When customers click those links or scan in-store QR codes, visits are tracked and attributed to the influencer. Businesses can see which creators are driving them real foot traffic.

## Tech stack

| Layer | Technology |
|---|---|
| Language | Python 3 |
| Web framework | Flask |
| Database | SQLite (file: `scanref.db`) |
| Frontend | Plain HTML, CSS, JavaScript |
| QR generation | qrcode[pil] |

## How to run

```bash
# Install dependencies (first time only)
python3 -m pip install -r requirements.txt

# Start the app
python3 app.py
```

Then open http://localhost:5000 in your browser.

The `scanref.db` database file is created automatically on first run.

## Project structure

```
scanref/
├── app.py          — all Flask routes
├── database.py     — all SQLite helpers
├── requirements.txt
├── .env            — SECRET_KEY and BASE_URL (do not commit)
├── scanref.db      — SQLite database (auto-created, do not commit)
├── static/
│   ├── style.css   — all styling
│   ├── script.js   — role tab switching, copy helpers
│   └── qrcodes/    — generated QR PNG files
└── templates/
    ├── base.html               — shared layout (authenticated pages)
    ├── home.html               — public marketing landing page (standalone)
    ├── register.html           — sign up (standalone)
    ├── login.html              — sign in (standalone)
    ├── referral.html           — customer QR/link landing page (standalone, mobile-first)
    ├── checkin.html            — in-store venue QR check-in (standalone, mobile-first)
    ├── self_checkin.html       — manual visit log page (extends base)
    ├── influencer_dashboard.html
    ├── mention_new.html
    ├── mention_detail.html
    ├── business_dashboard.html
    ├── business_claim.html
    ├── customer_dashboard.html
    └── error.html
```

## Key concepts

- **Mention** = one influencer + one business linked together. Has a unique referral token (`/r/<token>`).
- **Campaign** = a formalised commission agreement on top of a mention. Optional.
- **Scan** = every visit recorded. Three sources: `link` (referral URL click), `checkin` (in-store venue QR), `self_report` (manual log).
- **Business** = can exist as unclaimed (added by an influencer) or claimed (registered owner).
- **Venue token** = each business has a unique token for their in-store QR (`/v/<venue_token>`).

## Environment variables (.env)

| Variable | Description |
|---|---|
| `SECRET_KEY` | Flask session key — must be a long random string in production |
| `BASE_URL` | Full URL of the app (e.g. `https://scanref.yourdomain.com`) — used in QR code generation |

## Roles

- `influencer` — creates mentions, gets referral links, views attribution dashboard
- `business` — views foot traffic data, downloads in-store QR, manages partnerships
- `customer` — optional account to track personal visit history
