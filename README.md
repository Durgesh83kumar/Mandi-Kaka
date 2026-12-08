<p align="center"><a href="https://mandi-kaka.vercel.app/"><img src="static/kaka-avatar.webp" width="96" height="96" alt="Open Mandi Kaka"></a></p>
<h1 align="center">Mandi Kaka · मंडी काका</h1>

<p align="center">Compare mandi prices and take-home earnings in your own dialect.</p>

<p align="center">
  <img src="assets/ai-kaushal.webp" height="46" alt="AI Kaushal">
  &nbsp;&nbsp;
  <a href="https://iiitl.ac.in/"><img src="assets/iiit-lucknow.webp" height="46" alt="IIIT Lucknow"></a><br>
  <strong>AI Kaushal Hackathon</strong> · IIIT Lucknow · 8–9 December 2026
</p>

<p align="center">
  <strong>Team Max</strong><br>
  Urmila Saini · Durgesh Kumar · Kajal Maurya · Sameer Singh
</p>

<p align="center">
  <a href=".python-version"><img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.12"></a>
  <a href="app.py"><img src="https://img.shields.io/badge/API-FastAPI-009688?style=flat-square&amp;logo=fastapi&amp;logoColor=white" alt="API: FastAPI"></a>
  <a href="backend/call.py"><img src="https://img.shields.io/badge/Voice-Gemini%20Live-7356BF?style=flat-square&amp;logo=googlegemini&amp;logoColor=white" alt="Voice: Gemini Live"></a>
  <a href="vercel.json"><img src="https://img.shields.io/badge/Vercel-Mumbai-333333?style=flat-square&amp;logo=vercel&amp;logoColor=white" alt="Vercel region: Mumbai"></a>
</p>

<p align="center">
  <a href="https://mandi-kaka.vercel.app/">Open the web app</a> ·
  <a href="#run-locally">Run locally</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#testing-and-evaluation">Evaluation</a>
</p>

<table>
  <tr>
    <td width="58%" valign="middle">
      <h2>आलू कहाँ बेचें?</h2>
      <p>Farmers near Lucknow can compare mandis by phone, on the web, or in the Android app. Kaka answers in Awadhi, Bhojpuri, or Hindi.</p>
      <blockquote>“हम मोहनलालगंज से हैं। बीस कुंतल आलू है। कहाँ बेचें?”</blockquote>
      <p>Kaka reads out each mandi’s reported price, road distance, and estimated take-home amount after freight. The app shows the same figures side by side. Ask <strong>“भाव किस तारीख का है?”</strong> to hear the reporting date.</p>
    </td>
    <td width="42%" align="center" valign="middle">
      <a href="assets/mandi-kaka-screens.webp"><img src="assets/mandi-kaka-screens.webp" width="340" alt="The Mandi Kaka home screen behind a live call showing potato prices at nearby mandis"></a>
    </td>
  </tr>
</table>

The prototype covers 10 mandis across Lucknow, Barabanki, Unnao, Sitapur, and Hardoi. Ask about potato, wheat, tomato, common paddy, or onion.

## Run locally

From the repository root, use Python 3.12 and PowerShell to create a local environment and install the dependencies.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Set `GEMINI_API_KEY` (voice) and `ORS_API_KEY` (routing) in `.env`, then start the server.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --reload
```

Open [localhost:8000](http://localhost:8000), allow microphone access, and try the question above.

## Architecture

![Browser and phone call paths through Gemini Live, market lookup, spoken reply, and verification](docs/architecture.svg)

1. **Conversation.** FastAPI accepts browser audio at `/api/call` and VoiceLink calls at `/api/phone/{key}`. Gemini Live handles speech and requests a market lookup.
2. **Market lookup.** The backend resolves the village, retrieves dated Agmarknet prices, and gets road distances from openrouteservice. It calculates sale value and estimated freight for the farmer’s quantity. The village directory uses [GeoNames data (CC BY 4.0)](https://www.geonames.org/).
3. **Reply and verification.** Kaka speaks the comparison, and the app displays the market table. After each turn, the backend checks spoken figures against the lookup and the farmer’s inputs. A mismatch can trigger a correction.

## Project structure

| Path | What’s inside |
| --- | --- |
| [app.py](app.py) | FastAPI routes and WebSocket endpoints |
| [backend/](backend/) | Voice calls, village lookup, market prices, and storage |
| [templates/](templates/) | HTML pages for farmers and admins |
| [static/](static/) | Browser audio, market tables, styles, and images |
| [mobile/](mobile/) | Android app and APK build script |
| [tests/](tests/) | Automated tests and opt-in provider checks |
| [evals/](evals/) | Conversation scoring, load tests, and price replays |
| [docs/architecture.svg](docs/architecture.svg) | System architecture diagram |

To follow a single call in code, start with the [voice session](backend/call.py), then the [lookup handler](backend/lookup.py) and [spoken-number checks](backend/numbers.py).

## Testing and evaluation

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q tests
```

Provider checks require credentials and the `--live` flag. [Test instructions](tests/README.md) · [Conversation evaluation results](evals/RESULTS.md)

In a replay of 75 potato trips, **25 earned more after freight and 50 tied** when compared with selling at the nearest mandi. The simulated gain averaged **₹1,683 per trip** across all 75, assuming 20 quintals and freight of ₹4.50 per quintal per kilometre. [Replay method and results](evals/OUTCOME.md)

## Deployment and integrations

| Integration | Configuration |
| --- | --- |
| Vercel | Set both API keys and `FIREBASE_SERVICE_ACCOUNT` for shared Firestore storage. The [deployment config](vercel.json) selects Mumbai and a 300-second function limit. |
| Phone | Set `PHONE_KEY` and point VoiceLink to `wss://<host>/api/phone/<PHONE_KEY>` with G.711 A-law audio. |
| Admin | Set `ADMIN_PASSWORD` to enable access to `/admin`. |

[Environment settings](.env.example) · [Android build instructions](mobile/README.md)
