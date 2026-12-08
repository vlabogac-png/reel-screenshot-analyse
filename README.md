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

Für einzelne Reels geht es schneller über Telegram. Ich schicke den Screenshot an einen Telegram-Bot, n8n gibt ihn an die App weiter und schickt mir Hook und Videomotiv als Antwort in den Chat.

![Der ganze Workflow](bilder/n8n-telegram-workflow.png)

Die App arbeitet im Hintergrund. Deshalb fragt n8n alle drei Sekunden den Status ab, bis die Analyse fertig ist. Bricht sie ab, kommt eine kurze Fehlermeldung in den Chat.

![Foto annehmen und auf die App warten](bilder/n8n-telegram-1-foto-und-warten.png)

Ist das Ergebnis da, holt n8n Hook und Beschreibung ab und baut daraus die Antwort.

![Antwort an Telegram](bilder/n8n-telegram-2-antwort.png)

So richtet man ihn ein:

1. Die App starten (siehe oben).
2. Bei Telegram über den BotFather einen Bot anlegen und den Token in n8n als Telegram-Zugang speichern.
3. `n8n/workflow.json` in n8n importieren und bei den drei Telegram-Knoten diesen Zugang auswählen.
4. Den Workflow aktivieren und dem Bot einen Screenshot schicken.

Der Workflow geht davon aus, dass n8n in Docker läuft und die App unter `http://host.docker.internal:8001` erreicht. Für eine andere Adresse `python3 n8n/build_workflow.py http://deine-adresse:8001` ausführen. Telegram braucht außerdem eine öffentliche HTTPS-Adresse für n8n. Lokal geht das zum Beispiel mit ngrok.

## Tests

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
PYTHONPATH=backend pytest backend/tests -q
```

## Altlasten

Anfangs sollte die App Reels direkt über die Instagram-Schnittstelle laden. Das habe ich wieder verworfen, weil Screenshots einfacher und zuverlässiger waren. Die Endpunkte für Meta und Google Sheets antworten deshalb nur noch mit `410 Gone`, und ein paar Dienste wie `meta_client.py` und `frame_sampler.py` liegen noch im Code.
