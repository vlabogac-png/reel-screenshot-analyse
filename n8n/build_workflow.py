"""Baut workflow.json für n8n.

Aufruf:
    python3 build_workflow.py                          # App unter http://host.docker.internal:8001
    python3 build_workflow.py http://127.0.0.1:8001    # andere Adresse der App

Danach in n8n über "Import from File" laden und bei den drei Telegram-Knoten
den eigenen Bot als Zugang auswählen.
"""
import json
import sys
import uuid
from pathlib import Path

HIER = Path(__file__).parent
API = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://host.docker.internal:8001"
TELEGRAM_ZUGANG = json.loads(sys.argv[2]) if len(sys.argv) > 2 else None

nodes = []
connections = {}


def nid():
    return str(uuid.uuid4())


def add(name, typ, version, pos, params, telegram=False):
    node = {"parameters": params, "id": nid(), "name": name, "type": typ,
            "typeVersion": version, "position": pos}
    if typ == "n8n-nodes-base.telegramTrigger":
        node["webhookId"] = nid()
    if telegram and TELEGRAM_ZUGANG:
        node["credentials"] = {"telegramApi": TELEGRAM_ZUGANG}
    nodes.append(node)


def verbinde(von, nach, ausgang=0):
    c = connections.setdefault(von, {"main": []})
    while len(c["main"]) <= ausgang:
        c["main"].append([])
    c["main"][ausgang].append({"node": nach, "type": "main", "index": 0})


def wenn(name, status, pos):
    add(name, "n8n-nodes-base.if", 2.2, pos, {
        "conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
            "conditions": [{"id": nid(), "leftValue": "={{ $json.status }}", "rightValue": status,
                            "operator": {"type": "string", "operation": "equals"}}],
            "combinator": "and"},
        "looseTypeValidation": True, "options": {}})


def notiz(text, pos, breite, hoehe, farbe=7):
    add(f"Notiz {len(nodes)}", "n8n-nodes-base.stickyNote", 1, pos,
        {"content": text, "width": breite, "height": hoehe, "color": farbe})


KOPF = {"sendHeaders": True,
        "headerParameters": {"parameters": [{"name": "x-user-id", "value": "n8n"}]}}
CHAT = "={{ $('Foto per Telegram').first().json.message.chat.id }}"

add("Foto per Telegram", "n8n-nodes-base.telegramTrigger", 1.2, [0, 0],
    {"updates": ["message"], "additionalFields": {"download": True}}, telegram=True)
add("Analysiere das Foto", "n8n-nodes-base.httpRequest", 4.2, [240, 0], {
    "method": "POST", "url": f"{API}/api/v1/analyses", **KOPF,
    "sendBody": True, "contentType": "multipart-form-data",
    "bodyParameters": {"parameters": [
        {"parameterType": "formBinaryData", "name": "image_file", "inputDataFieldName": "data"},
        {"name": "language", "value": "de"},
        {"name": "output_mode", "value": "hook_and_description"},
    ]},
    "options": {}})
add("Status abfragen", "n8n-nodes-base.httpRequest", 4.2, [520, 0], {
    "url": f"={API}/api/v1/analyses/{{{{ $json.analysis_id }}}}", **KOPF, "options": {}})
wenn("Fertig?", "done", [760, 0])
wenn("Fehlgeschlagen?", "failed", [760, 240])
add("3 Sekunden warten", "n8n-nodes-base.wait", 1.1, [520, 240], {"amount": 3, "unit": "seconds"})
add("Hook + Videomotiv", "n8n-nodes-base.httpRequest", 4.2, [1040, 0], {
    "url": f"={API}/api/v1/analyses/{{{{ $json.analysis_id }}}}/result", **KOPF, "options": {}})
add("Antwort schreiben", "n8n-nodes-base.code", 2, [1260, 0], {"jsCode": (
    "const r = $input.first().json;\n"
    "const hook = r.hook?.text || 'kein Hook erkannt';\n"
    "const motiv = r.description?.short || '';\n"
    "return [{ json: { text: `Hook: ${hook}\\n\\nVideomotiv:\\n${motiv}` } }];\n")})
add("Antwort an Telegram", "n8n-nodes-base.telegram", 1.2, [1480, 0], {
    "chatId": CHAT, "text": "={{ $json.text }}", "additionalFields": {"appendAttribution": False}},
    telegram=True)
add("Fehler melden", "n8n-nodes-base.telegram", 1.2, [1040, 240], {
    "chatId": CHAT,
    "text": "=Das Foto konnte nicht ausgewertet werden ({{ $json.error_code }}).",
    "additionalFields": {"appendAttribution": False}}, telegram=True)

for von, nach in [("Foto per Telegram", "Analysiere das Foto"),
                  ("Analysiere das Foto", "Status abfragen"), ("Status abfragen", "Fertig?"),
                  ("3 Sekunden warten", "Status abfragen"),
                  ("Hook + Videomotiv", "Antwort schreiben"),
                  ("Antwort schreiben", "Antwort an Telegram")]:
    verbinde(von, nach)
verbinde("Fertig?", "Hook + Videomotiv", 0)
verbinde("Fertig?", "Fehlgeschlagen?", 1)
verbinde("Fehlgeschlagen?", "Fehler melden", 0)
verbinde("Fehlgeschlagen?", "3 Sekunden warten", 1)

notiz("## 1 · Foto schicken\nScreenshot eines Reels an den Telegram-Bot schicken. n8n lädt das Bild herunter und gibt es an die App.",
      [-60, -220], 480, 640, 7)
notiz("## 2 · Warten auf die App\nDie App arbeitet im Hintergrund. n8n fragt alle drei Sekunden nach, bis die Analyse fertig ist oder abbricht.",
      [440, -220], 500, 640, 5)
notiz("## 3 · Antwort\nHook und Videomotiv gehen als Nachricht zurück in den Chat. Mit dem Videomotiv suche ich passende Clips aus meiner Bibliothek.",
      [960, -220], 680, 640, 4)

workflow = {
    "id": "ReelTelegram001",
    "name": "Reel-Screenshot per Telegram auswerten",
    "nodes": nodes,
    "connections": connections,
    "settings": {"executionOrder": "v1"},
    "pinData": {},
    "active": False,
}
(HIER / "workflow.json").write_text(json.dumps(workflow, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"workflow.json geschrieben, App unter {API}")
