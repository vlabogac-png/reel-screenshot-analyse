"""Baut workflow.json für n8n.

Aufruf:
    python3 build_workflow.py                      # Ordner n8n/beispiel, App auf 127.0.0.1:8001
    python3 build_workflow.py /pfad/zum/ordner     # eigener Ordner mit reels.csv und screenshots/

Danach in n8n über "Import from File" laden.
"""
import json
import sys
import uuid
from pathlib import Path

HIER = Path(__file__).parent
ORDNER = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else (HIER / "beispiel").resolve()
API = "http://127.0.0.1:8001"

nodes = []
connections = {}


def nid():
    return str(uuid.uuid4())


def add(name, typ, version, pos, params):
    nodes.append({"parameters": params, "id": nid(), "name": name, "type": typ,
                  "typeVersion": version, "position": pos})


def verbinde(von, nach, ausgang=0):
    c = connections.setdefault(von, {"main": []})
    while len(c["main"]) <= ausgang:
        c["main"].append([])
    c["main"][ausgang].append({"node": nach, "type": "main", "index": 0})


def notiz(text, pos, breite, hoehe, farbe=7):
    add(f"Notiz {len(nodes)}", "n8n-nodes-base.stickyNote", 1, pos,
        {"content": text, "width": breite, "height": hoehe, "color": farbe})


KOPF = {"sendHeaders": True,
        "headerParameters": {"parameters": [{"name": "x-user-id", "value": "n8n"}]}}
E = "$('Einstellungen').first().json"

add("Start", "n8n-nodes-base.manualTrigger", 1, [0, 0], {})
add("Einstellungen", "n8n-nodes-base.code", 2, [220, 0], {"jsCode": (
    "// Ordner mit reels.csv und dem Unterordner screenshots/\n"
    f"return [{{ json: {{ ordner: {json.dumps(str(ORDNER))}, api: {json.dumps(API)} }} }}];\n")})
add("Tabelle laden", "n8n-nodes-base.readWriteFile", 1, [440, 0],
    {"operation": "read", "fileSelector": "={{ $json.ordner }}/reels.csv", "options": {}})
add("CSV auslesen", "n8n-nodes-base.extractFromFile", 1, [660, 0], {"options": {}})
add("Screenshot laden", "n8n-nodes-base.readWriteFile", 1, [880, 0],
    {"operation": "read", "fileSelector": f"={{{{ {E}.ordner }}}}/screenshots/{{{{ $json.Bild }}}}",
     "options": {}})

add("An App schicken", "n8n-nodes-base.httpRequest", 4.2, [1100, 0], {
    "method": "POST", "url": f"={{{{ {E}.api }}}}/api/v1/analyses", **KOPF,
    "sendBody": True, "contentType": "multipart-form-data",
    "bodyParameters": {"parameters": [
        {"parameterType": "formBinaryData", "name": "image_file", "inputDataFieldName": "data"},
        {"name": "language", "value": "de"},
        {"name": "output_mode", "value": "hook_and_description"},
    ]},
    "options": {}})
add("Status abfragen", "n8n-nodes-base.httpRequest", 4.2, [1320, 0], {
    "url": f"={{{{ {E}.api }}}}/api/v1/analyses/{{{{ $json.analysis_id }}}}", **KOPF, "options": {}})
add("Fertig?", "n8n-nodes-base.if", 2.2, [1540, 0], {
    "conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
        "conditions": [{"id": nid(), "leftValue": "={{ $json.status }}", "rightValue": "done",
                        "operator": {"type": "string", "operation": "equals"}}],
        "combinator": "and"},
    "looseTypeValidation": True, "options": {}})
add("5 Sekunden warten", "n8n-nodes-base.wait", 1.1, [1540, 220], {"amount": 5, "unit": "seconds"})
add("Ergebnis holen", "n8n-nodes-base.httpRequest", 4.2, [1780, -20], {
    "url": f"={{{{ {E}.api }}}}/api/v1/analyses/{{{{ $json.analysis_id }}}}/result", **KOPF,
    "options": {}})
add("Zeile ergänzen", "n8n-nodes-base.code", 2, [2000, -20], {"jsCode": (
    "// Ergebnis über den Dateinamen der passenden Zeile aus der Tabelle zuordnen\n"
    "const zeilen = $('CSV auslesen').all().map(z => z.json);\n"
    "return $input.all().map(e => {\n"
    "  const r = e.json;\n"
    "  const zeile = zeilen.find(z => z.Bild === r.source.filename) || {};\n"
    "  return { json: {\n"
    "    ...zeile,\n"
    "    'Hook': r.hook?.text ?? '',\n"
    "    'Visuelle Beschreibung': r.description?.short ?? '',\n"
    "  } };\n"
    "});\n")})
add("In CSV umwandeln", "n8n-nodes-base.convertToFile", 1.1, [2220, -20], {"options": {}})
add("Tabelle speichern", "n8n-nodes-base.readWriteFile", 1, [2440, -20], {
    "operation": "write", "fileName": f"={{{{ {E}.ordner }}}}/reels_mit_beschreibung.csv",
    "dataPropertyName": "data", "options": {}})

for von, nach in [("Start", "Einstellungen"), ("Einstellungen", "Tabelle laden"),
                  ("Tabelle laden", "CSV auslesen"), ("CSV auslesen", "Screenshot laden"),
                  ("Screenshot laden", "An App schicken"), ("An App schicken", "Status abfragen"),
                  ("Status abfragen", "Fertig?"), ("5 Sekunden warten", "Status abfragen"),
                  ("Ergebnis holen", "Zeile ergänzen"), ("Zeile ergänzen", "In CSV umwandeln"),
                  ("In CSV umwandeln", "Tabelle speichern")]:
    verbinde(von, nach)
verbinde("Fertig?", "Ergebnis holen", 0)
verbinde("Fertig?", "5 Sekunden warten", 1)

notiz("## 1 · Tabelle und Bilder\nreels.csv hat eine Spalte „Bild“ mit dem Dateinamen des Screenshots. Für jede Zeile wird das passende Bild geladen.",
      [-60, -220], 1120, 420, 7)
notiz("## 2 · Analyse in der App\nJedes Bild geht einzeln an die App. Die arbeitet im Hintergrund, deshalb fragt n8n den Status ab, bis das Ergebnis da ist.",
      [1060, -220], 650, 620, 5)
notiz("## 3 · Zurück in die Tabelle\nHook und Bildbeschreibung kommen als neue Spalten dazu. Gespeichert wird reels_mit_beschreibung.csv im selben Ordner.",
      [1740, -220], 860, 420, 4)

workflow = {
    "id": "ReelAnalyse0001",
    "name": "Reel-Screenshots beschreiben lassen",
    "nodes": nodes,
    "connections": connections,
    "settings": {"executionOrder": "v1"},
    "pinData": {},
    "active": False,
}
(HIER / "workflow.json").write_text(json.dumps(workflow, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"workflow.json geschrieben für Ordner {ORDNER}")
