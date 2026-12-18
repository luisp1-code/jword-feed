#!/usr/bin/env python3
"""Builds data/jobs.json from free, public job sources (standard library only).

Sources (all public, documented, no API key):
  - Greenhouse, Lever and Ashby public job-board APIs (companies you list in sources.json)
  - Remotive's free remote-jobs API (credit shown in the app as the source)
  - Adzuna (needs free keys in GitHub Secrets): broad, all-industry, all-city coverage
Only Canadian (or Canada-remote) jobs are kept. Run it on a schedule; the app
downloads the one finished file, so users never touch these APIs.
"""
import json, os, re, time, html, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone

UA = "JWordFeed/1.0 (job aggregator; polite scheduled fetch)"
PROV = {"AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick",
        "NL": "Newfoundland and Labrador", "NS": "Nova Scotia", "NT": "Northwest Territories",
        "NU": "Nunavut", "ON": "Ontario", "PE": "Prince Edward Island", "QC": "Quebec",
        "SK": "Saskatchewan", "YT": "Yukon"}
PROV_BY_NAME = {v.lower(): k for k, v in PROV.items()}
PROV_BY_NAME["québec"] = "QC"
CITIES = {"toronto": "ON", "vancouver": "BC", "montreal": "QC", "montréal": "QC",
          "calgary": "AB", "edmonton": "AB", "ottawa": "ON", "winnipeg": "MB",
          "halifax": "NS", "victoria": "BC", "saskatoon": "SK", "regina": "SK",
          "mississauga": "ON", "waterloo": "ON", "kitchener": "ON", "quebec city": "QC",
          "burnaby": "BC", "markham": "ON", "brampton": "ON", "oakville": "ON",
          "kelowna": "BC", "fredericton": "NB", "moncton": "NB", "gatineau": "QC",
          "laval": "QC", "surrey": "BC", "guelph": "ON", "richmond hill": "ON",
          "red deer": "AB", "lethbridge": "AB", "st. john's": "NL"}
CANON = {"montreal": "Montréal"}


def fetch(url, tries=2):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return None
            err = f"HTTP {e.code}"
        except Exception as e:  # network hiccup, bad JSON
            err = str(e)
        time.sleep(2)
    print("  fetch failed:", url, err)
    return None


def clean(s):
    s = html.unescape(str(s or ""))
    s = re.sub(r"<[^>]*>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def parse_location(text):
    """Return (city, province_code, is_canadian)."""
    raw = text or ""
    t = raw.lower()
    city, prov = "", ""
    for name, code in CITIES.items():
        if re.search(r"\b" + re.escape(name) + r"\b", t):
            city, prov = CANON.get(name, name.title()), code
            break
    if not prov:
        m = re.search(r"(?:,|\s)\s*(AB|BC|MB|NB|NL|NS|NT|NU|ON|PE|QC|SK|YT)\b", raw)
        if m:
            prov = m.group(1)
        else:
            for name, code in PROV_BY_NAME.items():
                if name in t:
                    prov = code
                    break
    canadian = bool(prov) or "canada" in t
    if canadian and not city:
        if "remote" in t:
            city = "Canada (Remote)"
        else:
            city = PROV.get(prov, "Canada") if prov else "Canada"
    return city, prov, canadian


def guess_mode(*parts):
    t = " ".join(p for p in parts if p).lower()
    if "hybrid" in t:
        return "hybrid"
    if "remote" in t or "work from home" in t:
        return "remote"
    return "onsite"


def guess_type(title, hint=""):
    t, h = title.lower(), (hint or "").lower().replace("_", "").replace("-", "").replace(" ", "")
    if re.search(r"\b(intern|internship|co-?op|student|apprentice)\b", t) or "intern" in h:
        return "internship"
    if "parttime" in h or re.search(r"\bpart[- ]time\b", t):
        return "partTime"
    if "contract" in h or "temp" in h or "freelance" in h or re.search(r"\bcontract\b", t):
        return "contract"
    return "fullTime"


def money(lo, hi, cur=""):
    def k(n):
        return f"${round(n / 1000)}k" if n >= 1000 else f"${round(n)}"
    pre = f"{cur} " if cur and cur != "CAD" else ""
    if not lo and not hi:
        return "Salary not listed"
    if not lo or not hi or round(lo) == round(hi):
        return pre + k(lo or hi)
    return f"{pre}{k(lo)} – {k(hi)}"


def make(source, key, title, company, loc_text, url, posted, desc, mode=None, type_hint="", salary="Salary not listed"):
    city, prov, canadian = parse_location(loc_text)
    if not canadian or not title or not url:
        return None
    return {"id": f"{source}:{key}", "title": clean(title), "company": company, "city": city,
            "province": PROV.get(prov, ""), "type": guess_type(title, type_hint),
            "mode": mode or guess_mode(loc_text, title), "salary": salary, "posted": posted or "",
            "source": source, "url": url, "description": clean(desc)[:500]}


def greenhouse(token, name):
    data = fetch(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true&pay_transparency=true")
    out = []
    for j in (data or {}).get("jobs", []):
        sal = "Salary not listed"
        for r in j.get("pay_input_ranges") or []:
            if r.get("min_cents") or r.get("max_cents"):
                sal = money((r.get("min_cents") or 0) / 100, (r.get("max_cents") or 0) / 100, r.get("currency_type", ""))
                break
        rec = make("Greenhouse", f"{token}:{j['id']}", j.get("title"), name,
                   (j.get("location") or {}).get("name", ""), j.get("absolute_url"),
                   j.get("updated_at"), j.get("content"), salary=sal)
        if rec:
            out.append(rec)
    return out, data is not None


def lever(site, name):
    data = fetch(f"https://api.lever.co/v0/postings/{site}?mode=json")
    out = []
    for j in data or []:
        c = j.get("categories") or {}
        locs = " | ".join([c.get("location") or ""] + (c.get("allLocations") or []))
        sr = j.get("salaryRange") or {}
        sal = money(sr.get("min"), sr.get("max"), sr.get("currency", "")) if sr else "Salary not listed"
        ts = j.get("createdAt")
        posted = datetime.fromtimestamp(ts / 1000, timezone.utc).isoformat() if ts else ""
        rec = make("Lever", f"{site}:{j['id']}", j.get("text"), name, locs, j.get("hostedUrl"),
                   posted, j.get("descriptionPlain"), mode=j.get("workplaceType") or None,
                   type_hint=c.get("commitment", ""), salary=sal)
        if rec:
            if rec["mode"] not in ("remote", "hybrid", "onsite"):
                rec["mode"] = guess_mode(locs, rec["title"])
            out.append(rec)
    return out, data is not None


def ashby(board, name):
    data = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true")
    out = []
    for j in (data or {}).get("jobs", []):
        locs = " | ".join([j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []])
        wt = (j.get("workplaceType") or "").lower()
        mode = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite"}.get(wt) or ("remote" if j.get("isRemote") else None)
        comp = (j.get("compensation") or {}).get("compensationTierSummary") or "Salary not listed"
        comp = comp.split(" •")[0].strip() or "Salary not listed"
        rec = make("Ashby", f"{board}:{j.get('id', j.get('jobUrl'))}", j.get("title"), name, locs,
                   j.get("jobUrl") or j.get("applyUrl"), j.get("publishedAt"), j.get("descriptionPlain"),
                   mode=mode, type_hint=j.get("employmentType", ""), salary=comp)
        if rec:
            out.append(rec)
    return out, data is not None


def remotive():
    data = fetch("https://remotive.com/api/remote-jobs")
    out = []
    for j in (data or {}).get("jobs", []):
        where = (j.get("candidate_required_location") or "").lower()
        if not any(w in where for w in ("canada", "north america", "americas", "worldwide", "anywhere")):
            continue
        out.append({"id": f"Remotive:{j['id']}", "title": clean(j.get("title")), "company": j.get("company_name", ""),
                    "city": "Canada (Remote)", "province": "", "type": guess_type(j.get("title", ""), j.get("job_type", "")),
                    "mode": "remote", "salary": j.get("salary") or "Salary not listed",
                    "posted": j.get("publication_date", ""), "source": "Remotive", "url": j.get("url"),
                    "description": clean(j.get("description"))[:500]})
    return out, data is not None


def entries(lst):
    for e in lst:
        yield (e, e.replace("-", " ").title()) if isinstance(e, str) else (e["token"], e.get("name", e["token"]))



# ───────────── Adzuna: broad coverage (all industries, all cities) ─────────────
# Free tier is limited, so each run spends a small budget on a rotating set of
# (city, category) searches and the results accumulate between runs.
ADZ_CITIES = ["Edmonton", "Calgary", "Toronto", "Vancouver", "Montréal", "Ottawa", "Winnipeg",
              "Halifax", "Saskatoon", "Regina", "Victoria", "Mississauga"]
ADZ_PREFERRED = ["graduate-jobs", "part-time-jobs", "retail-jobs", "hospitality-catering-jobs",
                 "healthcare-nursing-jobs", "trade-construction-jobs", "logistics-warehouse-jobs",
                 "customer-services-jobs", "it-jobs", "admin-jobs", "sales-jobs", "engineering-jobs",
                 "teaching-jobs", "accounting-finance-jobs", "manufacturing-jobs", "energy-oil-gas-jobs"]
STUDENT_OR = "intern internship co-op coop student apprentice"
ADZ_BASE = "https://api.adzuna.com/v1/api/jobs/ca"


def from_adzuna(r, today):
    loc = r.get("location") or {}
    area = loc.get("area") or []
    title = clean(r.get("title"))
    desc = clean(r.get("description"))
    sal = money(r.get("salary_min"), r.get("salary_max"))
    if sal != "Salary not listed" and str(r.get("salary_is_predicted")) == "1":
        sal = "~" + sal
    if not title or not r.get("redirect_url"):
        return None
    return {"id": f"Adzuna:{r['id']}", "title": title,
            "company": (r.get("company") or {}).get("display_name") or "Company",
            "city": area[-1] if len(area) > 2 else (loc.get("display_name") or ""),
            "province": area[1] if len(area) > 1 else "",
            "type": guess_type(title, f"{r.get('contract_time', '')} {r.get('contract_type', '')}"),
            "mode": guess_mode(title, desc), "salary": sal, "posted": r.get("created", ""),
            "source": "Adzuna", "url": r["redirect_url"], "description": desc[:350], "seen": today}


def adzuna(budget, meta, report):
    app_id, app_key = os.environ.get("ADZUNA_ID"), os.environ.get("ADZUNA_KEY")
    if not app_id or not app_key or budget <= 0:
        report["adzuna"] = "skipped (no keys)" if not (app_id and app_key) else "skipped"
        return []
    today = datetime.now(timezone.utc).date().isoformat()
    auth = {"app_id": app_id, "app_key": app_key}
    used = 0
    cats = meta.get("adzuna_cats")
    if not cats:
        d = fetch(f"{ADZ_BASE}/categories?" + urllib.parse.urlencode(auth))
        used += 1
        tags = [c["tag"] for c in (d or {}).get("results", []) if c.get("tag") != "unknown-jobs"]
        cats = [t for t in ADZ_PREFERRED if t in tags] or tags
        meta["adzuna_cats"] = cats
    combos = [(c, k) for c in ADZ_CITIES for k in ["__student__"] + cats]
    cursor = meta.get("adzuna_cursor", 0) % max(len(combos), 1)
    out, fails = [], 0
    while used < budget and combos and fails < 2:
        city, kind = combos[cursor]
        cursor = (cursor + 1) % len(combos)
        q = {**auth, "results_per_page": "50", "where": city, "distance": "30",
             "sort_by": "date", "max_days_old": "21"}
        if kind == "__student__":
            q["what_or"] = STUDENT_OR
        else:
            q["category"] = kind
        d = fetch(f"{ADZ_BASE}/search/1?" + urllib.parse.urlencode(q))
        used += 1
        if d is None:
            fails += 1
            continue
        fails = 0
        for r in d.get("results", []):
            j = from_adzuna(r, today)
            if j:
                out.append(j)
        time.sleep(1)
    meta["adzuna_cursor"] = cursor
    report["adzuna"] = f"{len(out)} jobs from {used} calls"
    print("adzuna:", report["adzuna"])
    return out


def load_existing():
    try:
        return json.load(open("data/jobs.json", encoding="utf-8"))
    except Exception:
        return {}


def carry_adzuna(existing, fresh_ids):
    """Keep Adzuna jobs from earlier runs for 21 days after they were last seen."""
    cutoff = datetime.now(timezone.utc).date().toordinal() - 21
    keep = []
    for j in existing.get("jobs", []):
        if j.get("source") != "Adzuna" or j["id"] in fresh_ids:
            continue
        try:
            if datetime.fromisoformat(j.get("seen", "2000-01-01")).toordinal() >= cutoff:
                keep.append(j)
        except ValueError:
            pass
    return keep


def dedupe(groups):
    seen, out = set(), []
    for group in groups:  # earlier groups win (employer pages beat aggregator copies)
        for j in sorted(group, key=lambda x: x["posted"] or "", reverse=True):
            k = (j["title"].lower(), j["company"].lower(), j["city"].lower())
            if k not in seen:
                seen.add(k)
                out.append(j)
    return sorted(out, key=lambda x: x["posted"] or "", reverse=True)


def main():
    cfg = json.load(open("sources.json", encoding="utf-8"))
    ats, report = [], {}
    for kind, fn in (("greenhouse", greenhouse), ("lever", lever), ("ashby", ashby)):
        for token, name in entries(cfg.get(kind, [])):
            got, ok = fn(token, name)
            report[f"{kind}/{token}"] = len(got) if ok else "not found"
            print(f"{kind}/{token}: {report[f'{kind}/{token}']}")
            ats += got
            time.sleep(0.7)  # be polite
    if cfg.get("remotive", True):
        got, ok = remotive()
        report["remotive"] = len(got) if ok else "failed"
        print("remotive:", report["remotive"])
        ats += got

    existing = load_existing()
    meta = existing.get("meta", {})
    fresh = adzuna(int(os.environ.get("ADZUNA_CALLS") or 8), meta, report)
    adz = fresh + carry_adzuna(existing, {j["id"] for j in fresh})

    unique = dedupe([ats, adz])
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "count": len(unique), "meta": meta, "report": report, "jobs": unique}
    with open("data/jobs.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {len(unique)} Canadian jobs ({len(adz)} from Adzuna).")


if __name__ == "__main__":
    main()
