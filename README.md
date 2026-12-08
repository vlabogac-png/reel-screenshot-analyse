# Reel-Screenshot-Analyse

Ich hatte eine Liste mit 47 Reels und zu jedem einen Screenshot. Für jedes Reel wollte ich wissen, wie es aussieht, damit wir für neue Videos passende Clips aus unserer Bibliothek finden. Das alles von Hand zu beschreiben hätte Stunden gedauert. Also habe ich eine kleine App gebaut, die das übernimmt.

Man lädt eine CSV-Datei und die Bilder hoch. Die App schickt jedes Bild an ein Bildmodell von OpenAI und schreibt die Beschreibung als neue Spalte in die Tabelle zurück. Die Beschreibung folgt immer demselben Raster mit Setting, Bildaufbau, Farbstimmung, Person, Energie und Besonderheiten. Dadurch lassen sich die Reels gut vergleichen und filtern.

Dazu erkennt die App den Hook, also den Text, der in den ersten Sekunden im Bild steht. Wenn das Modell keinen brauchbaren Hook liefert, liest eine Texterkennung (Tesseract) den Text direkt aus dem Bild. Untertitel unten im Bild und die Symbolleiste rechts werden dabei ausgeblendet.

Entstanden im Februar 2026.

## Aufbau

- `backend/` ist eine FastAPI-App. Längere Aufträge laufen über Celery und Redis im Hintergrund, die Daten liegen in Postgres (Migrationen mit Alembic).
- `frontend/` ist eine kleine Next.js-Oberfläche zum Hochladen und zum Ansehen der Ergebnisse.
- `docker-compose.yml` startet alles zusammen.

## Starten

```bash
cp .env.example .env
```

In der `.env` den eigenen `OPENAI_API_KEY` eintragen und die beiden Secrets ändern. Dann:

```bash
docker compose up -d --build
```

Die Oberfläche läuft auf http://localhost:3001, die API-Doku auf http://localhost:8001/docs. Die Ports sind absichtlich nicht die üblichen, damit sie nicht mit anderen lokalen Projekten kollidieren.

Ohne API-Schlüssel kann man `MOCK_EXTERNAL_SERVICES=true` setzen. Dann liefert die App feste Beispielergebnisse.

## CSV anreichern

`POST /api/v1/csv/enrich` bekommt

- `csv_file`, eine CSV mit beliebigen Spalten, von denen eine die Dateinamen der Bilder enthält,
- `image_files[]`, die Bilder selbst,
- optional `output_format` (`csv` oder `json`).

Zurück kommt dieselbe Tabelle mit der zusätzlichen Spalte `Visuelle Beschreibung`. Die Dateinamen werden ohne Rücksicht auf Groß- und Kleinschreibung zugeordnet, zur Not auch ohne Dateiendung.

Wer ein anderes Raster will, schickt eigene Kriterien als `criteria_text` mit (bis 2000 Zeichen).

## Einzelne Bilder analysieren

```bash
curl -X POST "http://localhost:8001/api/v1/analyses" \
  -H "x-user-id: demo-user" \
  -F "image_file=@screenshot.heic" \
  -F "language=de" \
  -F "output_mode=hook_and_description"
```

Weitere Endpunkte:

- `GET /api/v1/analyses` und `GET /api/v1/analyses/{id}` zeigen den Stand der Aufträge
- `GET /api/v1/analyses/{id}/result` liefert das Ergebnis
- `POST /api/v1/analyses/{id}/retry` startet einen fehlgeschlagenen Auftrag neu
- `GET /api/v1/health`

Im Ergebnis steht unter `hook.source`, woher der Hook kommt (`openai_vision`, `ocr_fallback` oder `none`).

## Ablauf mit n8n

Die App ist ein Baustein in einer größeren Kette. Ich schicke einem Telegram-Bot den Screenshot eines fremden Reels, den Link zum Reel als Bildunterschrift. Zurück kommt ein fertiges Video aus meiner eigenen Bibliothek, mit derselben Hook als Text darüber.

![Der ganze Workflow](bilder/n8n-gesamt.png)

Zuerst liest diese App Hook und Bildmotiv aus dem Screenshot. Weil sie im Hintergrund arbeitet, fragt n8n alle drei Sekunden den Status ab. Danach holt eine kleine Caption-API den Text zum Reel-Link.

![Reel verstehen](bilder/n8n-1-reel-verstehen.png)

Dann sucht n8n das passende eigene Video. Die Bibliothek habe ich vorher mit dieser App beschrieben (CSV rein, JSON raus, siehe oben). Gewählt wird das Video, dessen Beschreibung am meisten mit dem Motiv des fremden Reels gemeinsam hat.

![Passendes Video wählen](bilder/n8n-2-passendes-video.png)

Zum Schluss legt der Visual Hook Generator, ein eigenes Tool von mir, die Hook über das Video und rendert es im Format 9:16. n8n wartet, bis das Video fertig ist, und schickt es mit Hook und Original-Caption zurück in den Chat. Geht unterwegs etwas schief, kommt eine kurze Fehlermeldung.

![Neues Video rendern und zurückschicken](bilder/n8n-3-neues-video.png)

So richtet man den Workflow ein:

1. Diese App, die Caption-API und den Visual Hook Generator starten. Die Adressen stehen oben in `n8n/build_workflow.py` und lassen sich dort ändern, danach `python3 n8n/build_workflow.py` ausführen.
2. Den Ordner mit den eigenen Videos und der `bibliothek.json` in den n8n-Container einbinden (Standard: `/files/bibliothek`).
3. Bei Telegram über den BotFather einen Bot anlegen und in n8n drei Zugänge speichern: den Bot und die API-Schlüssel der beiden anderen Dienste.
4. `n8n/workflow.json` importieren, die Zugänge auswählen und den Workflow aktivieren.

Telegram braucht eine öffentliche HTTPS-Adresse für n8n. Lokal geht das zum Beispiel mit ngrok.

## Tests

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
PYTHONPATH=backend pytest backend/tests -q
```

## Altlasten

Anfangs sollte die App Reels direkt über die Instagram-Schnittstelle laden. Das habe ich wieder verworfen, weil Screenshots einfacher und zuverlässiger waren. Die Endpunkte für Meta und Google Sheets antworten deshalb nur noch mit `410 Gone`, und ein paar Dienste wie `meta_client.py` und `frame_sampler.py` liegen noch im Code.
