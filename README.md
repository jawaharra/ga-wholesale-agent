# Georgia Wholesale Lead Agent

Scrapes public Georgia data sources daily and emails you a lead list with CSV attachment.

## What it collects

| Source | Lead Type | Counties |
|--------|-----------|----------|
| GSCCCA | Pre-foreclosure (Lis Pendens) | All 20 major GA counties |
| Fulton Probate Court | Probate / estate filings | Fulton |
| Gwinnett Tax Commissioner | Tax delinquent properties | Gwinnett |
| Cobb Sheriff | Foreclosure auction sales | Cobb |
| DeKalb Code Enforcement | Distressed / ugly properties | DeKalb |
| Foreclosure.com | Active foreclosure listings | Statewide |

---

## Setup (one time — 20 minutes)

### Step 1 — Get the code onto your computer

If you have Git installed:
```
git clone https://github.com/YOUR_USERNAME/ga-wholesale-agent.git
cd ga-wholesale-agent
```

Or just download the ZIP from GitHub and unzip it.

### Step 2 — Install Python dependencies

```bash
pip install -r requirements.txt
```

### Step 3 — Create your .env file

Copy the example:
```bash
cp .env.example .env
```

Then open `.env` in any text editor and fill in:
- `GMAIL_USER` — your Gmail address
- `GMAIL_PASS` — your Gmail App Password (see below)
- `RECIPIENT_EMAIL` — where to send the report (can be same as GMAIL_USER)

**How to get a Gmail App Password:**
1. Go to https://myaccount.google.com/security
2. Make sure 2-Step Verification is ON
3. Search for "App passwords"
4. Create one named "GA Wholesale Agent"
5. Copy the 16-character password into your .env

### Step 4 — Test it manually

```bash
python agent.py
```

You should receive an email within a minute. Check spam if you don't see it.

---

## Deploy to GitHub Actions (runs daily automatically — FREE)

This is how you put it on autopilot so it runs every morning at 7am without you touching anything.

### Step 1 — Create a free GitHub account
Go to https://github.com and sign up (free).

### Step 2 — Create a new private repository
Click "New repository" — name it `ga-wholesale-agent` — set it to **Private**.

### Step 3 — Upload your code
Upload all these files to the repo:
- `agent.py`
- `requirements.txt`
- `.github/workflows/daily_agent.yml`
- `.gitignore`

DO NOT upload your `.env` file — keep that on your computer only.

### Step 4 — Add your secrets to GitHub
In your GitHub repo: Settings > Secrets and variables > Actions > New repository secret

Add three secrets:
- `GMAIL_USER` = your Gmail address
- `GMAIL_PASS` = your App Password
- `RECIPIENT_EMAIL` = your email

### Step 5 — That's it
GitHub will now run `agent.py` every morning at 7am Eastern, for free. You can also trigger it manually from the Actions tab anytime.

---

## What happens after you get the email

1. Open the attached CSV file
2. Upload it to **BatchSkipTracing.com** (~$0.12/record) to get owner phone numbers
3. Import the skip-traced CSV into your CRM (GoHighLevel, REISift, etc.)
4. Your CRM triggers your outreach sequences automatically

---

## Customizing

**Add more counties** — edit the `GA_COUNTIES` list in `agent.py`

**Change the run time** — edit the cron schedule in `daily_agent.yml`
- `'0 12 * * *'` = 7am Eastern (noon UTC)
- `'0 14 * * *'` = 9am Eastern
- Use https://crontab.guru to build custom schedules

**Add more sources** — each scraper is its own function. Copy one and adapt the URL/parsing for any new county portal.

---

## Cost

| Item | Cost |
|------|------|
| GitHub Actions | Free (2,000 min/month free) |
| Gmail sending | Free |
| Agent runtime | ~2-3 minutes/day |
| Skip tracing (optional) | ~$0.12/record at BatchSkipTracing |

Total to run the agent itself: **$0/month**
