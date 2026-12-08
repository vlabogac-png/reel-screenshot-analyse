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

Die Tabelle habe ich nicht über die Oberfläche befüllt. Das lief über einen n8n-Workflow, der die App Zeile für Zeile aufruft.

![Der ganze Workflow](bilder/n8n-uebersicht.png)

Zuerst liest der Workflow `reels.csv` und lädt für jede Zeile den passenden Screenshot.

![Tabelle und Bilder laden](bilder/n8n-1-tabelle.png)

Jedes Bild geht einzeln an die App. Weil die App im Hintergrund arbeitet, fragt n8n den Status ab und wartet notfalls fünf Sekunden, bis das Ergebnis da ist.

![Analyse in der App](bilder/n8n-2-analyse.png)

Am Ende kommen Hook und Beschreibung als neue Spalten dazu, und n8n speichert alles als `reels_mit_beschreibung.csv`.

![Ergebnis in die Tabelle schreiben](bilder/n8n-3-tabelle-speichern.png)

Den Workflow aus dem Februar habe ich nicht mehr. Der in `n8n/` ist ein Nachbau vom Dezember 2026 und läuft mit den drei Beispielbildern aus `n8n/beispiel` durch.

So probiert man ihn aus:

1. Die App starten (siehe oben). Für einen Test ohne API-Schlüssel reicht `MOCK_EXTERNAL_SERVICES=true`.
2. `python3 n8n/build_workflow.py` ausführen. Das trägt den Pfad zu `n8n/beispiel` in den Workflow ein.
3. `n8n/workflow.json` in n8n importieren und ausführen.

n8n und die App müssen auf demselben Rechner laufen. Läuft n8n in der Cloud, braucht die App eine öffentliche Adresse, zum Beispiel über ngrok.

## Tests

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
PYTHONPATH=backend pytest backend/tests -q
```

## Altlasten

Anfangs sollte die App Reels direkt über die Instagram-Schnittstelle laden. Das habe ich wieder verworfen, weil Screenshots einfacher und zuverlässiger waren. Die Endpunkte für Meta und Google Sheets antworten deshalb nur noch mit `410 Gone`, und ein paar Dienste wie `meta_client.py` und `frame_sampler.py` liegen noch im Code.
