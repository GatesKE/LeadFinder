"""
lead_finder_app.py  -  local lead finder with a web page on localhost.

Setup:
    pip install flask requests
    Windows PowerShell:  $env:GOOGLE_PLACES_API_KEY="your_key"
    Mac/Linux:           export GOOGLE_PLACES_API_KEY="your_key"
Run:
    python lead_finder_app.py
Then open http://127.0.0.1:5000  (it also opens automatically).

Leads are saved in leads.db next to this file, so nothing is lost when you close it.
"""

import csv
import io
import os
import re
import sqlite3
import threading
import time
import webbrowser
from urllib.parse import urlparse

import requests
from flask import Flask, Response, jsonify, request

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "leads.db")
API_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = ",".join([
    "places.id", "places.displayName", "places.formattedAddress",
    "places.nationalPhoneNumber", "places.internationalPhoneNumber",
    "places.websiteUri", "places.rating", "places.userRatingCount",
    "places.googleMapsUri", "places.businessStatus", "nextPageToken",
])
MAX_PAGES = 3
SOCIAL = ("facebook.com", "fb.com", "fb.me", "instagram.com", "linktr.ee", "wa.me",
          "whatsapp.com", "tiktok.com", "twitter.com", "x.com", "youtube.com",
          "business.site", "sites.google.com", "linkedin.com")

# ---- Add or edit states and cities here --------------------------------
STATES = {
    "Texas": {"abbr": "TX", "cities": [
        "Houston", "San Antonio", "Dallas", "Austin", "Fort Worth", "El Paso", "Arlington",
        "Corpus Christi", "Plano", "Laredo", "Lubbock", "Garland", "Irving", "Amarillo",
        "Grand Prairie", "McKinney", "Frisco", "Brownsville", "Pasadena", "Killeen",
        "McAllen", "Mesquite", "Midland", "Denton", "Waco", "Carrollton", "Round Rock",
        "Abilene", "Odessa", "Beaumont", "Tyler", "Sugar Land", "College Station",
        "The Woodlands", "League City", "San Angelo"]},
    "Florida": {"abbr": "FL", "cities": ["Miami", "Orlando", "Tampa", "Jacksonville", "Fort Lauderdale"]},
    "Georgia": {"abbr": "GA", "cities": ["Atlanta", "Savannah", "Augusta", "Macon", "Columbus"]},
    "Arizona": {"abbr": "AZ", "cities": ["Phoenix", "Tucson", "Mesa", "Chandler", "Scottsdale"]},
}
NICHES = ["roofing contractor", "plumber", "electrician", "HVAC contractor", "auto mechanic",
          "landscaper", "house painter", "cleaning service", "pest control", "towing service",
          "barber shop", "hair salon"]
STATUSES = ["new", "called - no answer", "called - not interested", "interested", "meeting booked", "won"]

app = Flask(__name__)
job = {"running": False, "done": 0, "total": 0, "requests": 0, "new": 0, "msg": ""}


# ---------------------------- database ----------------------------------
def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS leads (
            place_id TEXT PRIMARY KEY, name TEXT, niche TEXT, area TEXT, address TEXT,
            phone TEXT, intl_phone TEXT, website TEXT, website_status TEXT,
            rating REAL, review_count INTEGER, maps_link TEXT,
            status TEXT DEFAULT 'new', notes TEXT DEFAULT '')""")
        con.execute("CREATE TABLE IF NOT EXISTS searched (query TEXT PRIMARY KEY)")


def classify(url):
    if not url:
        return "no_website"
    host = urlparse(url).netloc.lower().replace("www.", "")
    return "social_only" if any(host == d or host.endswith("." + d) for d in SOCIAL) else "has_website"


# ---------------------------- searching ---------------------------------
def run_job(queries, max_requests, force):
    key = os.environ.get("GOOGLE_PLACES_API_KEY")
    job.update(running=True, done=0, total=len(queries), requests=0, new=0, msg="")
    try:
        for q, niche, area in queries:
            with db() as con:
                if not force and con.execute("SELECT 1 FROM searched WHERE query=?", (q,)).fetchone():
                    job["done"] += 1
                    continue
            token, ok = None, True
            for _ in range(MAX_PAGES):
                if job["requests"] >= max_requests:
                    job["msg"] = f"Stopped: reached your request limit ({max_requests})."
                    return
                body = {"textQuery": q, "pageSize": 20}
                if token:
                    body["pageToken"] = token
                r = requests.post(API_URL, json=body, timeout=30, headers={
                    "Content-Type": "application/json", "X-Goog-Api-Key": key,
                    "X-Goog-FieldMask": FIELD_MASK})
                job["requests"] += 1
                if r.status_code != 200:
                    job["msg"] = f"Google API error {r.status_code}: {r.text[:200]}"
                    return
                data = r.json()
                with db() as con:
                    for p in data.get("places", []):
                        if p.get("businessStatus", "OPERATIONAL") != "OPERATIONAL":
                            continue
                        w = p.get("websiteUri", "")
                        cur = con.execute(
                            "INSERT OR IGNORE INTO leads (place_id,name,niche,area,address,phone,intl_phone,"
                            "website,website_status,rating,review_count,maps_link) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (p["id"], p.get("displayName", {}).get("text", ""), niche, area,
                             p.get("formattedAddress", ""), p.get("nationalPhoneNumber", ""),
                             p.get("internationalPhoneNumber", ""), w, classify(w),
                             p.get("rating"), p.get("userRatingCount", 0), p.get("googleMapsUri", "")))
                        job["new"] += cur.rowcount
                token = data.get("nextPageToken")
                if not token:
                    break
                time.sleep(2)
            with db() as con:
                con.execute("INSERT OR IGNORE INTO searched VALUES (?)", (q,))
            job["done"] += 1
    except Exception as e:  # keep the UI informed instead of dying silently
        job["msg"] = f"Error: {e}"
    finally:
        job["running"] = False


def query_leads(args):
    where, params = [], []
    f = args.get("filter", "no_website")
    if f != "all":
        where.append("website_status=?")
        params.append(f)
    if args.get("with_phone", "1") == "1":
        where.append("phone != ''")
    where.append("review_count >= ?")
    params.append(int(args.get("min_reviews") or 0))
    if args.get("q"):
        where.append("(name LIKE ? OR address LIKE ? OR niche LIKE ?)")
        params += [f"%{args['q']}%"] * 3
    sql = "SELECT * FROM leads WHERE " + " AND ".join(where) + " ORDER BY review_count DESC LIMIT 2000"
    with db() as con:
        return [dict(r) for r in con.execute(sql, params).fetchall()]


# ---------------------------- routes ------------------------------------
@app.get("/")
def home():
    return PAGE


@app.get("/api/config")
def config():
    return jsonify(states=STATES, niches=NICHES, statuses=STATUSES,
                   has_key=bool(os.environ.get("GOOGLE_PLACES_API_KEY")))


@app.post("/api/start")
def start():
    if job["running"]:
        return jsonify(error="A search is already running."), 400
    if not os.environ.get("GOOGLE_PLACES_API_KEY"):
        return jsonify(error="GOOGLE_PLACES_API_KEY is not set."), 400
    d = request.get_json()
    queries = [(f"{n} in {a}", n, a) for n in d["niches"] for a in d["areas"]]
    if not queries:
        return jsonify(error="Pick at least one niche and one area."), 400
    threading.Thread(target=run_job, args=(queries, int(d["max_requests"]), d.get("force", False)),
                     daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    return jsonify(job)


@app.get("/api/leads")
def leads():
    return jsonify(query_leads(request.args))


@app.post("/api/lead/<pid>")
def update_lead(pid):
    d = request.get_json()
    with db() as con:
        con.execute("UPDATE leads SET status=?, notes=? WHERE place_id=?", (d["status"], d["notes"], pid))
    return jsonify(ok=True)


@app.get("/export.csv")
def export():
    rows = query_leads(request.args)
    out = io.StringIO()
    cols = ["name", "niche", "area", "phone", "website", "website_status", "rating",
            "review_count", "address", "maps_link", "status", "notes"]
    w = csv.DictWriter(out, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=leads.csv"})


# ---------------------------- web page ----------------------------------
PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lead Finder</title>
<style>
:root{color-scheme:light dark;--bd:#8884;--mut:#888}
*{box-sizing:border-box}body{font:14px system-ui,sans-serif;margin:0;display:flex;height:100vh}
aside{width:340px;padding:14px;overflow:auto;border-right:1px solid var(--bd)}
main{flex:1;padding:14px;overflow:auto}
h3{margin:14px 0 6px;font-size:13px;text-transform:uppercase;color:var(--mut)}
.box{max-height:180px;overflow:auto;border:1px solid var(--bd);padding:6px;border-radius:6px}
.box label{display:block;padding:1px 0}
input,select,textarea,button{font:inherit;padding:5px 8px;border:1px solid var(--bd);border-radius:6px;background:transparent;color:inherit}
textarea{width:100%;height:56px}button{cursor:pointer}.go{background:#2563eb;color:#fff;border:0;width:100%;padding:9px;margin-top:10px}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--bd);vertical-align:top}
th{font-size:12px;color:var(--mut)}td input{width:100%}.mut{color:var(--mut)}.warn{color:#d97706}
#bar{height:6px;background:var(--bd);border-radius:3px;margin-top:8px}#bar div{height:100%;width:0;background:#2563eb;border-radius:3px}
</style></head><body>
<aside>
  <div id="keywarn" class="warn"></div>
  <h3>1. State</h3>
  <select id="state" style="width:100%"></select>
  <h3>2. Cities</h3>
  <div class="row"><button onclick="allCities(true)">Select all</button><button onclick="allCities(false)">Clear state</button></div>
  <div id="cities" class="box"></div>
  <h3>Extra areas (one per line)</h3>
  <textarea id="custom" placeholder="Oak Cliff, Dallas, TX&#10;Katy, TX" oninput="estimate()"></textarea>
  <h3>3. Niches</h3>
  <div id="niches" class="box"></div>
  <input id="customNiche" placeholder="Other niches, comma separated" style="width:100%;margin-top:6px" oninput="estimate()">
  <h3>4. Limits</h3>
  <div class="row">Max API requests <input id="maxreq" type="number" value="300" style="width:80px">
  <label><input id="force" type="checkbox"> re-search done queries</label></div>
  <div id="estimate" class="mut"></div>
  <button class="go" id="goBtn" onclick="startJob()">Find leads</button>
  <div id="bar"><div></div></div><div id="progress" class="mut" style="margin-top:6px"></div>
</aside>
<main>
  <div class="row">
    <select id="filter" onchange="loadLeads()">
      <option value="no_website">No website</option><option value="social_only">Social / link page only</option>
      <option value="has_website">Has website</option><option value="all">All</option></select>
    <label>Min reviews <input id="minrev" type="number" value="0" style="width:70px" onchange="loadLeads()"></label>
    <label><input id="withphone" type="checkbox" checked onchange="loadLeads()"> has phone</label>
    <input id="q" placeholder="Search name / city / niche" oninput="loadLeads()">
    <a id="export" href="#">Export CSV</a><span id="count" class="mut"></span>
  </div>
  <table><thead><tr><th>Business</th><th>Phone</th><th>Rating</th><th>Address</th><th>Links</th><th>Status</th><th>Notes</th></tr></thead>
  <tbody id="rows"></tbody></table>
</main>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
let CFG, selected=new Set(), timer;
async function init(){
  CFG=await (await fetch("/api/config")).json();
  if(!CFG.has_key) $("keywarn").textContent="GOOGLE_PLACES_API_KEY is not set. You can browse saved leads, but searching is disabled.";
  $("state").innerHTML=Object.keys(CFG.states).map(s=>`<option>${s}</option>`).join("");
  $("state").onchange=renderCities;
  $("niches").innerHTML=CFG.niches.map((n,i)=>`<label><input type="checkbox" class="nc" value="${esc(n)}" ${i<3?"checked":""} onchange="estimate()"> ${esc(n)}</label>`).join("");
  renderCities(); loadLeads();
}
function stateInfo(){return CFG.states[$("state").value]}
function renderCities(){
  const st=stateInfo();
  $("cities").innerHTML=st.cities.map(c=>{const v=c+", "+st.abbr;
    return `<label><input type="checkbox" value="${esc(v)}" ${selected.has(v)?"checked":""} onchange="toggle(this)"> ${esc(c)}</label>`}).join("");
}
function toggle(el){el.checked?selected.add(el.value):selected.delete(el.value);estimate()}
function allCities(on){const st=stateInfo();st.cities.forEach(c=>{const v=c+", "+st.abbr;on?selected.add(v):selected.delete(v)});renderCities();estimate()}
function areas(){return [...selected,...$("custom").value.split("\n").map(s=>s.trim()).filter(Boolean)]}
function niches(){return [...document.querySelectorAll(".nc:checked")].map(e=>e.value).concat($("customNiche").value.split(",").map(s=>s.trim()).filter(Boolean))}
function estimate(){
  const n=niches().length*areas().length;
  $("estimate").innerHTML=`${areas().length} areas × ${niches().length} niches = ${n} searches (up to ${n*3} requests; already-searched ones are skipped). `+(n*3>1000?'<span class="warn">Over the 1,000 free requests/month.</span>':"");
}
async function startJob(){
  const r=await fetch("/api/start",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({niches:niches(),areas:areas(),max_requests:$("maxreq").value,force:$("force").checked})});
  const d=await r.json(); if(d.error){alert(d.error);return}
  $("goBtn").disabled=true; timer=setInterval(poll,1500);
}
async function poll(){
  const s=await (await fetch("/api/status")).json();
  $("bar").firstElementChild.style.width=(s.total?100*s.done/s.total:0)+"%";
  $("progress").textContent=`${s.done}/${s.total} searches · ${s.requests} requests used · ${s.new} new businesses. ${s.msg}`;
  loadLeads();
  if(!s.running){clearInterval(timer);$("goBtn").disabled=false}
}
async function loadLeads(){
  const p=new URLSearchParams({filter:$("filter").value,min_reviews:$("minrev").value||0,with_phone:$("withphone").checked?1:0,q:$("q").value});
  $("export").href="/export.csv?"+p;
  const rows=await (await fetch("/api/leads?"+p)).json();
  $("count").textContent=rows.length+" leads";
  $("rows").innerHTML=rows.map(l=>{
    const wa=l.intl_phone?`https://wa.me/${l.intl_phone.replace(/\D/g,"")}`:"";
    const opts=CFG.statuses.map(s=>`<option ${s===l.status?"selected":""}>${esc(s)}</option>`).join("");
    return `<tr data-id="${esc(l.place_id)}"><td><b>${esc(l.name)}</b><br><span class="mut">${esc(l.niche)} · ${esc(l.area)}</span></td>
      <td>${esc(l.phone)}</td><td>${l.rating??"-"} ★<br><span class="mut">${l.review_count} reviews</span></td><td>${esc(l.address)}</td>
      <td><a href="${esc(l.maps_link)}" target="_blank">Maps</a>${wa?` · <a href="${wa}" target="_blank">WhatsApp</a>`:""}${l.website?` · <a href="${esc(l.website)}" target="_blank">Site</a>`:""}</td>
      <td><select class="st" onchange="save(this)">${opts}</select></td>
      <td><input class="nt" value="${esc(l.notes)}" onchange="save(this)"></td></tr>`}).join("");
}
function save(el){
  const tr=el.closest("tr");
  fetch("/api/lead/"+encodeURIComponent(tr.dataset.id),{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({status:tr.querySelector(".st").value,notes:tr.querySelector(".nt").value})});
}
init();
</script></body></html>"""


if __name__ == "__main__":
    init_db()
    threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run(host="127.0.0.1", port=5000, debug=False)
