"""Generates the synthetic source data for the after-sales KPI dashboard.

Scenario: a (fictional) car importer with 24 authorised service dealers in six Turkish cities and a central
customer care centre. Three source systems export CSV files, like they would in real life:
  - dealer master data              -> data/raw/dealers.csv
  - dealer management system (DMS)  -> data/raw/service_visits.csv
  - call-centre ticketing system    -> data/raw/tickets/tickets_YYYY-MM.csv (one export per month)
plus two small reference tables (SLA targets, KPI targets).

The data has realistic patterns to analyse later (weekday and seasonal peaks, public holidays, growth, a recall
campaign in September 2025) and a small number of deliberate data-quality problems, the kind a report must
catch before management sees it. docs/injected_errors.md lists them as the answer key.

Standard library only, seeded, so every run produces the same files.
Run: python3 data/generate_data.py
"""
import csv
import json
import os
import random
from datetime import date, datetime, timedelta

SEED = 2026
START, END = date(2025, 1, 1), date(2026, 10, 31)
ROOT = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(ROOT, "raw")
DOCS = os.path.join(os.path.dirname(ROOT), "docs")
rng = random.Random(SEED)

# --- reference data ---------------------------------------------------------------------------------------------
CITIES = {  # city: (region, districts)
    "İstanbul": ("Marmara", ["Kadıköy", "Ataşehir", "Maslak", "Beylikdüzü", "Kartal", "Bakırköy", "Ümraniye", "Sarıyer"]),
    "Ankara": ("İç Anadolu", ["Çankaya", "Yenimahalle", "Etimesgut", "Gölbaşı"]),
    "İzmir": ("Ege", ["Bornova", "Karşıyaka", "Çiğli", "Gaziemir"]),
    "Bursa": ("Marmara", ["Nilüfer", "Osmangazi", "Yıldırım"]),
    "Kocaeli": ("Marmara", ["İzmit", "Gebze"]),
    "Antalya": ("Akdeniz", ["Muratpaşa", "Konyaaltı", "Kepez"]),
}
CODES = {"İstanbul": "IST", "Ankara": "ANK", "İzmir": "IZM", "Bursa": "BUR", "Kocaeli": "KOC", "Antalya": "ANT"}
BRANDS = [("Vela", 0.45), ("Kordon", 0.35), ("Atlas", 0.20)]          # fictional brands
SERVICE_TYPES = [  # type, share, labour hours (mean, sd), parts cost TRY (mean, sd), promised days
    ("Periyodik Bakım", 0.46, (1.6, 0.5), (4200, 1500), 1),
    ("Mekanik Onarım", 0.22, (4.5, 2.0), (11000, 6000), 3),
    ("Garanti", 0.12, (3.0, 1.5), (0, 0), 3),
    ("Lastik", 0.10, (0.8, 0.3), (9000, 3500), 1),
    ("Kaporta-Boya", 0.10, (9.0, 4.0), (16000, 9000), 6),
]
LABOUR_RATE = {"Vela": 2400, "Kordon": 2100, "Atlas": 3100}           # TRY per hour, 2025 level
CHANNELS = [("Telefon", 0.52), ("WhatsApp", 0.20), ("E-posta", 0.16), ("Web Form", 0.12)]
CATEGORIES = [  # category, share, first response target (min), resolution target (h)
    ("Randevu", 0.38, 15, 24),
    ("Bilgi Talebi", 0.24, 30, 48),
    ("Şikayet", 0.16, 30, 72),
    ("Garanti", 0.12, 60, 120),
    ("Yol Yardım", 0.10, 5, 4),
]

# Public holidays (approximate religious holiday dates; good enough for a synthetic set)
HOLIDAYS = {date(2025, 1, 1), date(2025, 4, 23), date(2025, 5, 1), date(2025, 5, 19), date(2025, 7, 15),
            date(2025, 8, 30), date(2025, 10, 29), date(2026, 1, 1), date(2026, 4, 23), date(2026, 5, 1),
            date(2026, 5, 19), date(2026, 7, 15), date(2026, 8, 30), date(2026, 10, 29)}
for y, m, d, n in [(2025, 3, 30, 3), (2025, 6, 6, 4), (2026, 3, 20, 3), (2026, 5, 27, 4)]:  # Ramazan / Kurban Bayramı
    HOLIDAYS |= {date(y, m, d) + timedelta(i) for i in range(n)}

WEEKDAY = [1.35, 1.15, 1.05, 1.00, 0.95, 0.55, 0.20]                   # Mon..Sun
MONTH = {1: 0.85, 2: 0.88, 3: 0.97, 4: 1.15, 5: 1.08, 6: 0.95, 7: 0.90, 8: 0.82, 9: 1.00, 10: 1.05, 11: 1.18, 12: 1.02}
RECALL = (date(2025, 9, 8), date(2025, 10, 5))                         # recall campaign: Vela, warranty work spikes


def pick(options):
    r, acc = rng.random(), 0.0
    for opt in options:
        acc += opt[1]
        if r <= acc:
            return opt
    return options[-1]


def day_factor(d):
    if d in HOLIDAYS:
        return 0.15
    growth = 1 + 0.08 * (d - START).days / 365                        # +8 % per year
    return WEEKDAY[d.weekday()] * MONTH[d.month] * growth


def days():
    d = START
    while d <= END:
        yield d
        d += timedelta(1)


def write(path, header, rows, delimiter=","):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=delimiter)
        w.writerow(header)
        w.writerows(rows)


# --- dealers ----------------------------------------------------------------------------------------------------
dealers = []
for city, (region, districts) in CITIES.items():
    for i, district in enumerate(districts, 1):
        did = f"{CODES[city]}-{i:02d}"
        size = round(rng.uniform(0.6, 1.6), 2)                          # relative workshop capacity
        quality = rng.gauss(0, 1)                                       # hidden: drives CSAT, on-time, comebacks
        opened = date(rng.randint(2008, 2022), rng.randint(1, 12), 1)
        dealers.append({"dealer_id": did, "dealer_name": f"{district} Servis", "city": city, "region": region,
                        "bays": max(4, round(10 * size)), "opened_on": opened.isoformat(), "size": size, "q": quality})
write(os.path.join(RAW, "dealers.csv"), ["dealer_id", "dealer_name", "city", "region", "service_bays", "opened_on"],
      [[d["dealer_id"], d["dealer_name"], d["city"], d["region"], d["bays"], d["opened_on"]] for d in dealers])

# --- service visits (DMS export) -----------------------------------------------------------------------------------
errors = {"service_visits": {}, "tickets": {}}
def note(table, kind, ref):
    errors[table].setdefault(kind, []).append(ref)

visits, vid = [], 0
for d in days():
    if d.weekday() == 6 or d in HOLIDAYS:                               # workshops closed on Sundays and holidays
        continue
    for dl in dealers:
        n = max(0, round(rng.gauss(6.5 * dl["size"] * day_factor(d), 1.5)))
        recall = RECALL[0] <= d <= RECALL[1]
        for _ in range(n):
            vid += 1
            brand = pick(BRANDS)[0]
            stype, _, (lh_m, lh_s), (pc_m, pc_s), promised = pick(SERVICE_TYPES)
            if recall and brand == "Vela" and rng.random() < 0.35:
                stype, lh_m, lh_s, pc_m, pc_s, promised = "Garanti", 2.5, 0.8, 0, 0, 2
            hours = round(max(0.3, rng.gauss(lh_m, lh_s)), 1)
            infl = 1 + 0.035 * ((d.year - 2025) * 12 + d.month - 1)    # monthly price increases
            labour = round(hours * LABOUR_RATE[brand] * infl, 2) if stype != "Garanti" else 0.0
            parts = round(max(0, rng.gauss(pc_m, pc_s)) * infl, 2)
            delay = max(0, round(rng.gauss(0.3 - 0.35 * dl["q"], 0.9)))
            closed = d + timedelta(days=max(0, promised - 1 + delay))
            csat = ""
            if rng.random() < 0.42:                                     # survey response rate
                csat = min(5, max(1, round(rng.gauss(4.2 + 0.35 * dl["q"] - 0.6 * (delay > 0), 0.8))))
            comeback = int(rng.random() < max(0.01, 0.045 - 0.015 * dl["q"]))
            visits.append([f"V{vid:07d}", dl["dealer_id"], d.isoformat(), closed.isoformat(), brand, stype,
                           hours, labour, parts, promised, csat, comeback])

# deliberate data-quality problems in the DMS export
for row in rng.sample(visits, 120):
    row[8] = -abs(row[8]) or -1250.0; note("service_visits", "negative parts cost", row[0])
for row in rng.sample(visits, 60):
    row[10] = rng.choice([0, 6, 9]); note("service_visits", "CSAT outside 1-5", row[0])
for row in rng.sample(visits, 50):
    row[3] = (date.fromisoformat(row[2]) - timedelta(days=rng.randint(1, 5))).isoformat()
    note("service_visits", "closed before opened", row[0])
for row in rng.sample(visits, 25):
    row[6] = rng.choice([48.0, 75.5, 120.0]); note("service_visits", "labour hours > 40", row[0])
for row in rng.sample(visits, 200):
    row[1] = row[1].lower(); note("service_visits", "dealer_id in lower case", row[0])
write(os.path.join(RAW, "service_visits.csv"),
      ["visit_id", "dealer_id", "opened_on", "closed_on", "brand", "service_type", "labour_hours", "labour_cost_try",
       "parts_cost_try", "promised_days", "csat_score", "comeback_30d"], visits)

# --- call-centre tickets (one export per month) ------------------------------------------------------------------
tickets, tid = [], 0
for d in days():
    base = 135 * day_factor(d) if d.weekday() != 6 else 40 * day_factor(d) / WEEKDAY[6]
    recall = RECALL[0] <= d <= RECALL[1]
    for _ in range(max(0, round(rng.gauss(base * (1.45 if recall else 1), 8)))):
        tid += 1
        hour = min(21, max(8, round(rng.gauss(12.5, 2.8))))
        created = datetime(d.year, d.month, d.day, hour, rng.randint(0, 59), rng.randint(0, 59))
        channel = pick(CHANNELS)[0]
        cat, _, fr_target, res_target = pick(CATEGORIES)
        if recall and rng.random() < 0.30:
            cat, fr_target, res_target = "Garanti", 60, 120
        dl = rng.choice(dealers) if rng.random() < 0.85 else None        # some tickets concern no dealer
        load = 1.6 if recall else 1.0
        fr = round(max(0.5, rng.expovariate(1 / (fr_target * 0.55 * load))), 1)
        if channel == "E-posta":
            fr = round(fr * 3, 1)
        res_h = max(0.1, rng.lognormvariate(0, 0.8) * res_target * 0.45 * load)
        resolved = created + timedelta(hours=res_h)
        open_now = resolved > datetime(2026, 10, 31, 23, 59)
        csat = ""
        if not open_now and rng.random() < 0.30:
            csat = min(5, max(1, round(rng.gauss(4.4 - 0.25 * (res_h > res_target) - 0.4 * (cat == "Şikayet"), 0.9))))
        tickets.append([f"T{tid:07d}", created.isoformat(sep=" "), channel, cat, dl["dealer_id"] if dl else "", fr,
                        "" if open_now else resolved.replace(microsecond=0).isoformat(sep=" "),
                        "Açık" if open_now else "Çözüldü", csat])

for row in rng.sample(tickets, 40):
    row[6] = (datetime.fromisoformat(row[1]) - timedelta(hours=rng.randint(1, 30))).isoformat(sep=" ")
    note("tickets", "resolved before created", row[0])
for row in rng.sample(tickets, 30):
    row[5] = -row[5]; note("tickets", "negative first response minutes", row[0])
for row in rng.sample([t for t in tickets if t[4]], 150):
    row[4] = rng.choice(["IST-99", "ANK-07", "XXX-00"]); note("tickets", "unknown dealer_id", row[0])
dups = rng.sample(tickets, 400)                                          # the ticketing export repeats some rows
tickets += [list(r) for r in dups]
for r in dups:
    note("tickets", "duplicate row", r[0])

HEADER = ["ticket_id", "created_at", "channel", "category", "dealer_id", "first_response_min", "resolved_at", "status", "csat_score"]
by_month = {}
for t in tickets:
    by_month.setdefault(t[1][:7], []).append(t)
for ym, rows in sorted(by_month.items()):
    rows.sort(key=lambda r: r[1])
    header = list(HEADER)
    if ym == "2026-03":                                                  # schema drift: a column was renamed
        header[2] = "Kanal"
    write(os.path.join(RAW, "tickets", f"tickets_{ym}.csv"), header, rows)
errors["tickets"]["schema drift"] = ["tickets_2026-03.csv: column 'channel' is called 'Kanal'"]

# --- reference tables --------------------------------------------------------------------------------------------
write(os.path.join(RAW, "sla_targets.csv"), ["category", "first_response_target_min", "resolution_target_hours"],
      [[c, fr, rh] for c, _, fr, rh in CATEGORIES])
write(os.path.join(RAW, "kpi_targets.csv"), ["kpi", "target", "amber_threshold", "better_when"], [
    ["Servis CSAT", 4.3, 4.0, "higher"],
    ["Zamanında Teslim %", 0.85, 0.75, "higher"],
    ["30 Gün Tekrar Geliş %", 0.03, 0.045, "lower"],
    ["İlk Yanıt SLA %", 0.90, 0.80, "higher"],
    ["Çözüm SLA %", 0.85, 0.75, "higher"],
    ["Çağrı Merkezi CSAT", 4.3, 4.0, "higher"],
])

# --- answer key ----------------------------------------------------------------------------------------------------
os.makedirs(DOCS, exist_ok=True)
with open(os.path.join(DOCS, "injected_errors.md"), "w", encoding="utf-8") as f:
    f.write("# Injected data-quality problems (answer key)\n\nGenerated by `data/generate_data.py` (seed "
            f"{SEED}). The report's validation page should find exactly these.\n\n| Table | Problem | Rows |\n|---|---|---|\n")
    for table, kinds in errors.items():
        for kind, refs in kinds.items():
            f.write(f"| {table} | {kind} | {len(refs)} |\n")
with open(os.path.join(DOCS, "injected_errors.json"), "w", encoding="utf-8") as f:
    json.dump(errors, f, ensure_ascii=False, indent=1)

print(f"dealers {len(dealers)} | service visits {len(visits):,} | tickets {len(tickets):,} in {len(by_month)} monthly files")
