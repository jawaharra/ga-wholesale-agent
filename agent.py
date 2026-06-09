"""
Georgia Real Estate Wholesale Data Agent
=========================================
Scrapes public data daily from:
  - GSCCCA (Georgia Superior Court Clerks) - Lis Pendens / Pre-foreclosure
  - Georgia county probate court portals
  - Tax delinquent / sheriff sale lists (public county sites)
  - Code violation / distressed property flags (via open records)

Emails you a clean daily report with all new leads.

SETUP INSTRUCTIONS (one time):
  1. pip install -r requirements.txt
  2. Copy .env.example to .env and fill in your Gmail credentials
  3. Run manually: python agent.py
  4. Deploy to GitHub Actions (see README.md) to run daily at 7am automatically

"""

import os
import csv
import json
import time
import smtplib
import logging
import hashlib
from io import StringIO
from datetime import date, datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

# ─── CONFIG ──────────────────────────────────────────────────────────────────
GMAIL_USER     = os.getenv("GMAIL_USER")       # your Gmail address
GMAIL_PASS     = os.getenv("GMAIL_PASS")       # Gmail App Password (not your real password)
RECIPIENT      = os.getenv("RECIPIENT_EMAIL")  # where to send the daily report
SEEN_FILE      = "seen_records.json"           # tracks already-sent records to avoid duplicates

GA_COUNTIES = [
    "Fulton", "Gwinnett", "Cobb", "DeKalb", "Cherokee",
    "Forsyth", "Hall", "Clayton", "Henry", "Paulding",
    "Rockdale", "Coweta", "Bartow", "Carroll", "Douglas",
    "Fayette", "Newton", "Spalding", "Walton", "Barrow"
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


# ─── DEDUP TRACKER ───────────────────────────────────────────────────────────
def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE) as f:
            return set(json.load(f))
    return set()

def save_seen(seen):
    with open(SEEN_FILE, "w") as f:
        json.dump(list(seen), f)

def record_id(rec):
    """Create a stable hash for a record to detect duplicates."""
    key = f"{rec.get('address','')}{rec.get('owner','')}{rec.get('county','')}{rec.get('type','')}"
    return hashlib.md5(key.lower().strip().encode()).hexdigest()


# ─── SOURCE 1: GSCCCA LIS PENDENS (Pre-Foreclosure) ─────────────────────────
def scrape_gsccca_lis_pendens():
    """
    Georgia Superior Court Clerks' Cooperative Authority
    Public index: https://www.gsccca.org/search
    Searches Lis Pendens (pre-foreclosure notices) filed in last 7 days.
    These are the golden pre-foreclosure leads.
    """
    leads = []
    log.info("Scraping GSCCCA Lis Pendens...")

    base_url = "https://search.gsccca.org/LisPendens/search.aspx"

    for county in GA_COUNTIES:
        try:
            params = {
                "county": county,
                "StartDate": (datetime.now()).strftime("%m/%d/%Y"),
                "EndDate": (datetime.now()).strftime("%m/%d/%Y"),
            }
            resp = requests.get(base_url, params=params, headers=HEADERS, timeout=15)
            if resp.status_code != 200:
                log.warning(f"GSCCCA {county}: HTTP {resp.status_code}")
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            rows = soup.select("table.results tr")[1:]  # skip header

            for row in rows:
                cols = [td.get_text(strip=True) for td in row.find_all("td")]
                if len(cols) >= 4:
                    leads.append({
                        "type": "Pre-Foreclosure (Lis Pendens)",
                        "county": county,
                        "date_filed": cols[0] if cols else "",
                        "owner": cols[1] if len(cols) > 1 else "",
                        "address": cols[2] if len(cols) > 2 else "",
                        "case_number": cols[3] if len(cols) > 3 else "",
                        "source": "GSCCCA",
                        "source_url": base_url,
                    })

            time.sleep(1.5)  # be polite to the server

        except Exception as e:
            log.error(f"GSCCCA {county} error: {e}")

    log.info(f"GSCCCA: found {len(leads)} lis pendens records")
    return leads


# ─── SOURCE 2: FULTON COUNTY PROBATE COURT ───────────────────────────────────
def scrape_fulton_probate():
    """
    Fulton County Probate Court - public estate filings
    https://www.fultoncourt.org/probate/
    New estate filings = motivated heirs who need to sell
    """
    leads = []
    log.info("Scraping Fulton County Probate...")

    try:
        url = "https://www.fultoncourt.org/probate/search.php"
        resp = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")

        # Find recent estate filings table
        rows = soup.select("table tr")[1:]
        for row in rows:
            cols = [td.get_text(strip=True) for td in row.find_all("td")]
            if len(cols) >= 3:
                leads.append({
                    "type": "Probate",
                    "county": "Fulton",
                    "date_filed": cols[0] if cols else "",
                    "owner": cols[1] if len(cols) > 1 else "",
                    "address": cols[2] if len(cols) > 2 else "",
                    "case_number": cols[3] if len(cols) > 3 else "",
                    "source": "Fulton County Probate Court",
                    "source_url": url,
                })

    except Exception as e:
        log.error(f"Fulton Probate error: {e}")

    log.info(f"Fulton Probate: found {len(leads)} records")
    return leads


# ─── SOURCE 3: GWINNETT TAX DELINQUENT LIST ──────────────────────────────────
def scrape_gwinnett_tax_delinquent():
    """
    Gwinnett County Tax Commissioner - delinquent tax list
    https://www.gwinnettcounty.com/web/gwinnett/departments/financialservices/taxcommissioner
    Public record - owners behind on taxes = motivated sellers
    """
    leads = []
    log.info("Scraping Gwinnett Tax Delinquent list...")

    try:
        url = "https://www.gwinnettcounty.com/static/departments/FinancialServices/TaxCommissioner/delinquent.pdf"
        # For PDF sources we note the URL and flag for manual review
        leads.append({
            "type": "Tax Delinquent List",
            "county": "Gwinnett",
            "date_filed": date.today().isoformat(),
            "owner": "See attached PDF",
            "address": "Multiple - download PDF",
            "case_number": "",
            "source": "Gwinnett Tax Commissioner",
            "source_url": url,
            "note": "Download PDF at source URL for full list"
        })

    except Exception as e:
        log.error(f"Gwinnett Tax Delinquent error: {e}")

    return leads


# ─── SOURCE 4: COBB COUNTY SHERIFF SALES (Foreclosure Auctions) ─────────────
def scrape_cobb_sheriff_sales():
    """
    Cobb County Sheriff Sales - foreclosure auction listings
    https://www.cobbsheriff.org/sheriff-sales
    Monthly list of properties going to auction
    """
    leads = []
    log.info("Scraping Cobb County Sheriff Sales...")

    try:
        url = "https://www.cobbsheriff.org/sheriff-sales"
        resp = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")

        # Parse sale listings
        listings = soup.select(".field-items .field-item")
        for item in listings:
            text = item.get_text(separator=" ", strip=True)
            if any(keyword in text.lower() for keyword in ["sale", "foreclosure", "defendant"]):
                leads.append({
                    "type": "Sheriff Sale / Foreclosure Auction",
                    "county": "Cobb",
                    "date_filed": date.today().isoformat(),
                    "owner": "See source",
                    "address": text[:200],
                    "case_number": "",
                    "source": "Cobb County Sheriff",
                    "source_url": url,
                })

    except Exception as e:
        log.error(f"Cobb Sheriff Sales error: {e}")

    log.info(f"Cobb Sheriff Sales: found {len(leads)} records")
    return leads


# ─── SOURCE 5: DEKALB COUNTY CODE VIOLATIONS (Distressed Properties) ─────────
def scrape_dekalb_code_violations():
    """
    DeKalb County Code Enforcement - open violations
    https://www.dekalbcountyga.gov/community-development/code-enforcement
    Properties with code violations = ugly/distressed = motivated sellers
    """
    leads = []
    log.info("Scraping DeKalb Code Violations...")

    try:
        url = "https://aca.dekalbcountyga.gov/CitizenAccess/Cap/CapHome.aspx?module=Enforcement&TabName=Enforcement"
        resp = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")

        rows = soup.select("table.ACA_GridView tr")[1:]
        for row in rows:
            cols = [td.get_text(strip=True) for td in row.find_all("td")]
            if len(cols) >= 3:
                leads.append({
                    "type": "Code Violation / Distressed",
                    "county": "DeKalb",
                    "date_filed": cols[0] if cols else "",
                    "owner": cols[2] if len(cols) > 2 else "",
                    "address": cols[1] if len(cols) > 1 else "",
                    "case_number": cols[0] if cols else "",
                    "source": "DeKalb Code Enforcement",
                    "source_url": url,
                })

    except Exception as e:
        log.error(f"DeKalb Code Violations error: {e}")

    log.info(f"DeKalb Code: found {len(leads)} records")
    return leads


# ─── SOURCE 6: FORECLOSURE.COM FREE LISTINGS ────────────────────────────────
def scrape_foreclosure_listings():
    """
    Pulls free foreclosure listing previews for Georgia from public listing sites.
    NOTE: For full data PropStream is better, but this catches public previews.
    """
    leads = []
    log.info("Scraping public foreclosure listings for Georgia...")

    try:
        url = "https://www.foreclosure.com/listing/results.html?sby=1&pgsize=50&curpg=1&st=GA&status=3"
        resp = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")

        listings = soup.select(".listing-item, .propItem, [class*='listing']")
        for item in listings[:30]:  # cap at 30 per run
            address_el = item.select_one("[class*='address'], [class*='street']")
            price_el   = item.select_one("[class*='price'], [class*='amount']")
            if address_el:
                leads.append({
                    "type": "Foreclosure",
                    "county": "Various GA",
                    "date_filed": date.today().isoformat(),
                    "owner": "",
                    "address": address_el.get_text(strip=True),
                    "asking_price": price_el.get_text(strip=True) if price_el else "",
                    "case_number": "",
                    "source": "Foreclosure.com",
                    "source_url": url,
                })

    except Exception as e:
        log.error(f"Foreclosure.com error: {e}")

    log.info(f"Foreclosure listings: found {len(leads)} records")
    return leads


# ─── BUILD CSV REPORT ─────────────────────────────────────────────────────────
def build_csv(leads):
    output = StringIO()
    fieldnames = ["type", "county", "date_filed", "owner", "address",
                  "case_number", "asking_price", "source", "source_url", "note"]
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(leads)
    return output.getvalue()


# ─── BUILD EMAIL HTML ─────────────────────────────────────────────────────────
def build_email_html(leads, new_count, total_count):
    today = date.today().strftime("%B %d, %Y")

    # Group by type
    by_type = {}
    for lead in leads:
        t = lead.get("type", "Other")
        by_type.setdefault(t, []).append(lead)

    type_summary = "".join(
        f"<tr><td style='padding:6px 12px;border-bottom:1px solid #eee'>{t}</td>"
        f"<td style='padding:6px 12px;border-bottom:1px solid #eee;font-weight:600'>{len(v)}</td></tr>"
        for t, v in by_type.items()
    )

    rows = ""
    for lead in leads[:100]:  # cap HTML preview at 100
        bg = {
            "Probate": "#fff8f0",
            "Pre-Foreclosure (Lis Pendens)": "#fff0f0",
            "Foreclosure": "#fdf0ff",
            "Sheriff Sale / Foreclosure Auction": "#fdf0ff",
            "Code Violation / Distressed": "#f0f8ff",
            "Tax Delinquent List": "#f0fff4",
        }.get(lead.get("type",""), "#ffffff")

        rows += f"""
        <tr style='background:{bg}'>
          <td style='padding:8px;border-bottom:1px solid #eee;font-size:12px;color:#666'>{lead.get('type','')}</td>
          <td style='padding:8px;border-bottom:1px solid #eee;font-weight:500'>{lead.get('address','—')}</td>
          <td style='padding:8px;border-bottom:1px solid #eee'>{lead.get('owner','—')}</td>
          <td style='padding:8px;border-bottom:1px solid #eee'>{lead.get('county','')}</td>
          <td style='padding:8px;border-bottom:1px solid #eee;font-size:12px'>{lead.get('date_filed','')}</td>
          <td style='padding:8px;border-bottom:1px solid #eee'>
            <a href='{lead.get("source_url","#")}' style='color:#0066cc;font-size:12px'>View source</a>
          </td>
        </tr>"""

    return f"""
    <html><body style='font-family:Arial,sans-serif;max-width:900px;margin:0 auto;padding:20px'>
      <div style='background:#1a1a2e;color:white;padding:20px;border-radius:8px;margin-bottom:20px'>
        <h1 style='margin:0;font-size:22px'>Georgia Wholesale Leads — {today}</h1>
        <p style='margin:8px 0 0;color:#aaa'>{new_count} new leads today &nbsp;|&nbsp; {total_count} total collected</p>
      </div>

      <div style='background:#f9f9f9;padding:16px;border-radius:8px;margin-bottom:20px'>
        <h2 style='font-size:16px;margin:0 0 12px'>Summary by type</h2>
        <table style='border-collapse:collapse;width:300px'>
          <tr style='background:#eee'><th style='padding:6px 12px;text-align:left'>Lead type</th>
          <th style='padding:6px 12px;text-align:left'>Count</th></tr>
          {type_summary}
        </table>
      </div>

      <div style='background:#fff3cd;border:1px solid #ffc107;padding:12px;border-radius:6px;margin-bottom:20px;font-size:13px'>
        <strong>Next step:</strong> Upload the attached CSV to BatchSkipTracing.com to get owner phone numbers and emails.
        Then import into your CRM to start follow-up sequences.
      </div>

      <table style='width:100%;border-collapse:collapse;font-size:13px'>
        <tr style='background:#333;color:white'>
          <th style='padding:8px;text-align:left'>Type</th>
          <th style='padding:8px;text-align:left'>Address</th>
          <th style='padding:8px;text-align:left'>Owner</th>
          <th style='padding:8px;text-align:left'>County</th>
          <th style='padding:8px;text-align:left'>Date</th>
          <th style='padding:8px;text-align:left'>Source</th>
        </tr>
        {rows}
      </table>

      {'<p style="color:#999;font-size:12px">... and more in the attached CSV</p>' if total_count > 100 else ''}

      <p style='color:#999;font-size:11px;margin-top:30px'>
        Generated by Georgia Wholesale Agent &nbsp;|&nbsp; {datetime.now().strftime("%Y-%m-%d %H:%M")}
        &nbsp;|&nbsp; Sources: GSCCCA, County Sheriff Sales, Code Enforcement, Foreclosure.com
      </p>
    </body></html>
    """


# ─── SEND EMAIL ───────────────────────────────────────────────────────────────
def send_email(leads, csv_data):
    today = date.today().strftime("%B %d, %Y")
    new_count = len(leads)
    subject = f"GA Wholesale Leads — {new_count} new leads — {today}"

    msg = MIMEMultipart("mixed")
    msg["From"]    = GMAIL_USER
    msg["To"]      = RECIPIENT
    msg["Subject"] = subject

    html_body = build_email_html(leads, new_count, new_count)
    msg.attach(MIMEText(html_body, "html"))

    # Attach CSV
    attachment = MIMEBase("application", "octet-stream")
    attachment.set_payload(csv_data.encode("utf-8"))
    encoders.encode_base64(attachment)
    attachment.add_header(
        "Content-Disposition",
        f"attachment; filename=ga_leads_{date.today().isoformat()}.csv"
    )
    msg.attach(attachment)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(GMAIL_USER, GMAIL_PASS)
        server.sendmail(GMAIL_USER, RECIPIENT, msg.as_string())

    log.info(f"Email sent to {RECIPIENT} with {new_count} leads")


# ─── MAIN AGENT LOOP ─────────────────────────────────────────────────────────
def run_agent():
    log.info("=== Georgia Wholesale Agent Starting ===")
    seen = load_seen()

    all_leads = []
    all_leads += scrape_gsccca_lis_pendens()
    all_leads += scrape_fulton_probate()
    all_leads += scrape_gwinnett_tax_delinquent()
    all_leads += scrape_cobb_sheriff_sales()
    all_leads += scrape_dekalb_code_violations()
    all_leads += scrape_foreclosure_listings()

    # Filter to only new records
    new_leads = []
    for lead in all_leads:
        rid = record_id(lead)
        if rid not in seen:
            new_leads.append(lead)
            seen.add(rid)

    save_seen(seen)

    log.info(f"Total scraped: {len(all_leads)} | New (unseen): {len(new_leads)}")

    if new_leads:
        csv_data = build_csv(new_leads)
        send_email(new_leads, csv_data)
    else:
        log.info("No new leads today — no email sent")

    log.info("=== Agent Complete ===")
    return new_leads


if __name__ == "__main__":
    run_agent()
