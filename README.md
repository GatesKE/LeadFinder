# Lead Finder

A local lead-generation tool for finding local service businesses that need a website (or a better one), tracking outreach, and exporting leads to CSV. It runs entirely on your own PC with a small web UI at `http://127.0.0.1:5000`.

## What it does

- Searches **Google Places (Text Search)** for businesses by niche and area (e.g. "roofing contractor in Houston, TX")
- Auto-classifies each business's web presence: `no_website`, `social_only` (Facebook/Instagram/Linktree/WhatsApp etc.), or `has_website`
- Saves every lead to a local SQLite database (`leads.db`) so nothing is lost between runs
- Skips queries you've already searched so you don't waste API quota
- Lets you filter leads (by website status, minimum reviews, phone, free-text search) and track each lead through a pipeline: `new`, `called - no answer`, `called - not interested`, `interested`, `meeting booked`, `won`
- Opens Google Maps, WhatsApp, and website links for each lead, and exports the filtered list to CSV

## Requirements

- Python 3.9+
- Flask and requests (or just use `run.py`, which falls back to bundled stdlib shims if they aren't installed)
- A **Google Places API (New)** key with the Places API enabled

## Setup

1. Install dependencies (optional but recommended):

   ```powershell
   pip install flask requests
   ```

2. Set your Google Places API key **in the same terminal you start the app from**:

   ```powershell
   # Windows PowerShell
   $env:GOOGLE_PLACES_API_KEY="your_key_here"
   ```

   ```bash
   # macOS / Linux
   export GOOGLE_PLACES_API_KEY="your_key_here"
   ```

3. Run the app:

   ```powershell
   python run.py
   ```

   (or `python lead_finder_app.py` if Flask and requests are installed)

The app opens `http://127.0.0.1:5000` in your browser automatically.

> The API key is only read from the environment variable and is never written to disk or the database. Never commit it to git.

## Usage

1. Pick a **state** and tick **cities** (or add custom areas like `Katy, TX` or `Harris County, TX`, one per line).
2. Tick one or more **niches** (or type custom ones, comma-separated).
3. Set the **max requests** cap and click **Search**. The estimate shows how many searches/requests you're about to spend and warns if you'd exceed Google's 1,000 free requests/month.
4. Browse the results. The default filter is **No website** — your best prospects.
5. Update the **Status** and **Notes** as you call leads; changes save automatically.
6. Click **Export CSV** to download the currently filtered list.

## Customizing

Edit the `STATES` and `NICHES` dictionaries near the top of `lead_finder_app.py` to add more states, cities, or business categories.

## Files

| File | Purpose |
| --- | --- |
| `lead_finder_app.py` | The whole app: Flask server, API calls, SQLite storage, and UI |
| `run.py` | Launcher that uses Flask/requests if installed, otherwise bundled shims |
| `_local_shims/` | Standard-library fallbacks for Flask and requests (zero-dependency mode) |
| `leads.db` | Your local lead database (created on first run, git-ignored) |
