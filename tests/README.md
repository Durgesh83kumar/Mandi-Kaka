# Mandi Kaka API checks

From the project root in PowerShell:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest --live -q -rs -s tests
```

The `--live` flag enables provider calls. Missing keys or test inputs show as skips. To check one provider at a time, pass its test file, such as `tests/test_prices.py`, or add `-k ceda` to select one test by name.

Run `python -m pytest -q tests/test_decision.py` for the offline comparison and session checks. To try the app, run `python -m uvicorn app:app --reload` and open `http://127.0.0.1:8000`. The app uses `GEMINI_API_KEY` and `ORS_API_KEY`. Direct Agmarknet requests use no key. Conversation memory is kept in the server process for up to 30 minutes of inactivity. The pilot's bundled PINs use approximate areas. Other places are looked up using openrouteservice. [India Post postal directory](https://www.indiapost.gov.in/Financial/DOP_PDFFiles/PostOfficesOnline.pdf)

Fill in the keys in the root `.env` or set them in your shell. Keep actual keys local.

| Key | Provider |
| --- | --- |
| `DATA_GOV_IN_API_KEY` | [data.gov.in](https://data.gov.in/) |
| `CEDA_API_KEY` | [CEDA Agmarknet](https://api.ceda.ashoka.edu.in/) |
| `GEMINI_API_KEY` | [Google AI Studio](https://aistudio.google.com/apikey) |
| `ORS_API_KEY` | [HeiGIT Standard plan](https://account.heigit.org/info/plans) |

## What the checks cover

- **Markets and crops.** `backend/catalog.py` defines Lucknow, Banthara, Barabanki, Safdarganj, Unnao, Purwa, Sitapur, Viswan, Mehmoodabad, and Sandila. The checks look for potato, wheat, tomato, common paddy, and onion.
- **Prices.** The Agmarknet integration check requests ten calendar days, ending today in India, from the public dashboard. The data.gov.in check reads the latest snapshot and CEDA checks historical coverage. The price card in the app uses up to three dates and requires a recent shared report date for a recommendation.
- **Voice.** Save “आलू बेचूँ या रुकूँ?” as a mono 16-bit PCM WAV of up to 15 seconds at `tests/hindi_question.wav`. [Gemini 4 Live](https://aistudio.google.com/docs/models/gemini-4-live) streams back a Hindi reply and transcripts in one session. Play `tests/kaka_reply.wav` to check clarity. The voice test uses the recording alone and does not receive prices from the other checks.
- **Routing.** One [openrouteservice matrix request](https://giscience.github.io/openrouteservice/api-reference/endpoints/matrix/) checks road distances and durations from a sample point in central Lucknow to the same ten mandi areas. The bundled destinations are approximate locality points. To try another origin, set `$env:ROUTE_ORIGIN = 'longitude,latitude'` before running the test.
