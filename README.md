# Vom fremden Reel zum eigenen Video

Wenn ich auf Instagram ein Reel mit einer guten Hook sehe, will ich daraus schnell ein eigenes Video machen. Dafür habe ich im Februar 2026 mehrere kleine Dienste gebaut und mit n8n zu einer Kette verbunden.

Ich schicke einem Telegram-Bot den Screenshot des Reels und den Link dazu. Zurück kommt ein fertiges Video aus meiner eigenen Bibliothek, mit derselben Hook als Text darüber.

![Der ganze Workflow](bilder/n8n-gesamt.png)

Die Bausteine:

- **Reel-Analyse** (dieses Repo) liest aus einem Screenshot die Hook und beschreibt das Bild.
- **Caption-API** holt zu einem Instagram-Link den Text, den Account und die Zahlen.
- **Visual Hook Generator** legt eine Hook über ein Video und rendert es im Format 9:16, mit eigener Schrift, Emojis und frei verschiebbarer Textbox.
- **n8n** verbindet alles. Eingang und Ausgang laufen über Telegram.

Caption-API und Visual Hook Generator sind eigene Projekte und hier nicht enthalten.

## So läuft es ab

Zuerst liest die Reel-Analyse Hook und Bildmotiv aus dem Screenshot. Weil sie im Hintergrund arbeitet, fragt n8n alle drei Sekunden den Status ab. Danach holt die Caption-API den Text zum Reel-Link.

![Reel verstehen](bilder/n8n-1-reel-verstehen.png)

Dann sucht n8n das passende eigene Video. Dafür habe ich vorher alle 47 Videos meiner Bibliothek mit der Reel-Analyse beschreiben lassen, jedes nach demselben Raster mit Setting, Bildaufbau, Farbstimmung, Person, Energie und Besonderheiten. Gewählt wird das Video, dessen Beschreibung am meisten mit dem Motiv des fremden Reels gemeinsam hat.

![Passendes Video wählen](bilder/n8n-2-passendes-video.png)

Zum Schluss legt der Visual Hook Generator die Hook über das Video. n8n wartet, bis das Video fertig ist, und schickt es mit Hook und Original-Caption zurück in den Chat. Geht unterwegs etwas schief, kommt eine kurze Fehlermeldung.

![Neues Video rendern und zurückschicken](bilder/n8n-3-neues-video.png)

## Die Reel-Analyse in diesem Repo

Die App bekommt einen Screenshot und schickt ihn an ein Bildmodell von OpenAI. Heraus kommen die Hook, also der Text, der in den ersten Sekunden im Bild steht, und eine kurze Bildbeschreibung. Liefert das Modell keine brauchbare Hook, liest eine Texterkennung (Tesseract) den Text direkt aus dem Bild. Untertitel unten im Bild und die Symbolleiste rechts werden dabei ausgeblendet.

Für die Bibliothek gibt es außerdem einen Stapelmodus. Man lädt eine CSV-Datei und die passenden Bilder hoch und bekommt die Tabelle mit einer zusätzlichen Spalte für die Beschreibung zurück.

### Aufbau

- `backend/` ist eine FastAPI-App. Längere Aufträge laufen über Celery und Redis im Hintergrund, die Daten liegen in Postgres (Migrationen mit Alembic).
- `frontend/` ist eine kleine Next.js-Oberfläche zum Hochladen und zum Ansehen der Ergebnisse.
- `docker-compose.yml` startet alles zusammen.

### Starten

```bash
cp .env.example .env
```

In der `.env` den eigenen `OPENAI_API_KEY` eintragen und die beiden Secrets ändern. Dann:

```bash
docker compose up -d --build
```

Die Oberfläche läuft auf http://localhost:3001, die API-Doku auf http://localhost:8001/docs. Die Ports sind absichtlich nicht die üblichen, damit sie nicht mit anderen lokalen Projekten kollidieren.

Ohne API-Schlüssel kann man `MOCK_EXTERNAL_SERVICES=true` setzen. Dann liefert die App feste Beispielergebnisse.

### Bibliothek beschreiben (CSV anreichern)

`POST /api/v1/csv/enrich` bekommt

- `csv_file`, eine CSV mit beliebigen Spalten, von denen eine die Dateinamen der Bilder enthält,
- `image_files[]`, die Bilder selbst,
- optional `output_format` (`csv` oder `json`).

Zurück kommt dieselbe Tabelle mit der zusätzlichen Spalte `Visuelle Beschreibung`. Die Dateinamen werden ohne Rücksicht auf Groß- und Kleinschreibung zugeordnet, zur Not auch ohne Dateiendung.

Wer ein anderes Raster will, schickt eigene Kriterien als `criteria_text` mit (bis 2000 Zeichen).

### Einzelne Bilder analysieren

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

Im Ergebnis steht unter `hook.source`, woher die Hook kommt (`openai_vision`, `ocr_fallback` oder `none`).

## Workflow einrichten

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
