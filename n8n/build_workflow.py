"""Baut workflow.json für n8n.

Aufruf:
    python3 build_workflow.py

Die Adressen der drei Dienste und der Ordner mit der Videobibliothek stehen unten
in ADRESSEN. Danach workflow.json in n8n über "Import from File" laden und die
Zugänge auswählen (Telegram-Bot und die beiden API-Schlüssel).
"""
import json
import sys
import uuid
from pathlib import Path

HIER = Path(__file__).parent

ADRESSEN = {
    # n8n läuft in Docker, die Dienste auf dem Rechner daneben
    "analyse": "http://host.docker.internal:8001",   # dieses Repo
    "caption": "http://host.docker.internal:8002",   # Caption-API für Instagram-Links
    "hook_video": "http://host.docker.internal:8003",  # Visual Hook Generator
    # In den n8n-Container eingebundener Ordner mit den eigenen Videos und bibliothek.json
    "bibliothek": "/files/bibliothek",
}

# Optional (nur für lokale Screenshots): Zugänge als JSON, z. B.
# {"telegramApi": {...}, "caption": {...}, "hook_video": {...}}
ZUGAENGE = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}

nodes = []
connections = {}


def nid():
    return str(uuid.uuid4())


def add(name, typ, version, pos, params, zugang=None):
    node = {"parameters": params, "id": nid(), "name": name, "type": typ,
            "typeVersion": version, "position": pos}
    if typ == "n8n-nodes-base.telegramTrigger":
        node["webhookId"] = nid()
    if zugang == "telegram" and "telegramApi" in ZUGAENGE:
        node["credentials"] = {"telegramApi": ZUGAENGE["telegramApi"]}
    if zugang in ("caption", "hook_video") and zugang in ZUGAENGE:
        node["credentials"] = {"httpHeaderAuth": ZUGAENGE[zugang]}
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


def http(name, pos, url, zugang=None, **params):
    p = {"url": url, "options": {}}
    if zugang:
        p.update({"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth"})
    p.update(params)
    add(name, "n8n-nodes-base.httpRequest", 4.2, pos, p, zugang=zugang)


def notiz(text, pos, breite, hoehe, farbe=7):
    add(f"Notiz {len(nodes)}", "n8n-nodes-base.stickyNote", 1, pos,
        {"content": text, "width": breite, "height": hoehe, "color": farbe})


A = ADRESSEN
ANALYSE_KOPF = {"sendHeaders": True,
                "headerParameters": {"parameters": [{"name": "x-user-id", "value": "n8n"}]}}
TRIGGER = "$('Reel per Telegram').first().json.message"
CHAT = f"={{{{ {TRIGGER}.chat.id }}}}"
ERGEBNIS = "$('Hook + Videomotiv').first().json"

# ---------- 1 · Eingang ----------
add("Reel per Telegram", "n8n-nodes-base.telegramTrigger", 1.2, [0, 0],
    {"updates": ["message"], "additionalFields": {"download": True}}, zugang="telegram")

# ---------- 2 · Reel verstehen ----------
http("Analysiere das Foto", [240, 0], f"{A['analyse']}/api/v1/analyses", method="POST",
     **ANALYSE_KOPF, sendBody=True, contentType="multipart-form-data",
     bodyParameters={"parameters": [
         {"parameterType": "formBinaryData", "name": "image_file", "inputDataFieldName": "data"},
         {"name": "language", "value": "de"},
         {"name": "output_mode", "value": "hook_and_description"},
     ]})
http("Status abfragen", [460, 0], f"={A['analyse']}/api/v1/analyses/{{{{ $json.analysis_id }}}}",
     **ANALYSE_KOPF)
wenn("Analyse fertig?", "done", [680, 0])
wenn("Analyse fehlgeschlagen?", "failed", [680, 240])
add("3 Sekunden warten", "n8n-nodes-base.wait", 1.1, [460, 240], {"amount": 3, "unit": "seconds"})
http("Hook + Videomotiv", [900, 0],
     f"={A['analyse']}/api/v1/analyses/{{{{ $json.analysis_id }}}}/result", **ANALYSE_KOPF)
http("Caption holen", [1120, 0], f"{A['caption']}/v1/instagram/caption", zugang="caption",
     method="POST", sendBody=True, specifyBody="json",
     jsonBody=f"={{{{ JSON.stringify({{ url: ({TRIGGER}.caption || '').match(/https?:\\/\\/\\S+/)?.[0] }}) }}}}")

# ---------- 3 · Passendes Video ----------
add("Bibliothek laden", "n8n-nodes-base.readWriteFile", 1, [1380, 0],
    {"operation": "read", "fileSelector": f"{A['bibliothek']}/bibliothek.json", "options": {}})
add("Bibliothek auslesen", "n8n-nodes-base.extractFromFile", 1, [1600, 0],
    {"operation": "fromJson", "options": {}})
add("Passendes Video wählen", "n8n-nodes-base.code", 2, [1820, 0], {"jsCode": (
    "// Videomotiv des fremden Reels mit den Beschreibungen der Bibliothek vergleichen\n"
    f"const motiv = ({ERGEBNIS}.description?.short || '').toLowerCase();\n"
    "const woerter = new Set(motiv.split(/[^a-zäöüß]+/).filter(w => w.length > 3));\n"
    "const videos = $input.first().json.data.rows;\n"
    "let bestes = videos[0], punkte = -1;\n"
    "for (const v of videos) {\n"
    "  const text = (v['Visuelle Beschreibung'] || '').toLowerCase();\n"
    "  const p = [...woerter].filter(w => text.includes(w)).length;\n"
    "  if (p > punkte) { bestes = v; punkte = p; }\n"
    "}\n"
    "return [{ json: { video: bestes.Video, beschreibung: bestes['Visuelle Beschreibung'], treffer: punkte } }];\n")})
add("Video laden", "n8n-nodes-base.readWriteFile", 1, [2040, 0],
    {"operation": "read", "fileSelector": f"={A['bibliothek']}/{{{{ $json.video }}}}", "options": {}})

# ---------- 4 · Neues Video ----------
http("Video mit Hook rendern", [2280, 0], f"{A['hook_video']}/v1/jobs", zugang="hook_video",
     method="POST", sendBody=True, contentType="multipart-form-data",
     bodyParameters={"parameters": [
         {"parameterType": "formBinaryData", "name": "file", "inputDataFieldName": "data"},
         {"name": "hook_text", "value": f"={{{{ {ERGEBNIS}.hook.text }}}}"},
         {"name": "style_mode", "value": "preset"},
         {"name": "style_config", "value": "{\"preset\":\"clean\"}"},
         {"name": "audio_mode", "value": "mute"},
     ]})
http("Render-Status", [2500, 0], f"={A['hook_video']}/v1/jobs/{{{{ $json.job_id }}}}",
     zugang="hook_video")
wenn("Video fertig?", "succeeded", [2720, 0])
wenn("Rendern fehlgeschlagen?", "failed", [2720, 240])
add("5 Sekunden warten", "n8n-nodes-base.wait", 1.1, [2500, 240], {"amount": 5, "unit": "seconds"})
http("Video herunterladen", [2940, 0], f"={A['hook_video']}/v1/jobs/{{{{ $json.job_id }}}}/result",
     zugang="hook_video", options={"response": {"response": {"responseFormat": "file"}}})

# ---------- 5 · Antwort ----------
add("Video an Telegram", "n8n-nodes-base.telegram", 1.2, [3180, 0], {
    "operation": "sendVideo", "chatId": CHAT, "binaryData": True, "binaryPropertyName": "data",
    "additionalFields": {"caption": (
        f"=Hook: {{{{ {ERGEBNIS}.hook.text }}}}\n"
        "Video: {{ $('Passendes Video wählen').first().json.video }}\n\n"
        "Original-Caption:\n{{ $('Caption holen').first().json.caption }}")}},
    zugang="telegram")
def fehler(name, pos):
    add(name, "n8n-nodes-base.telegram", 1.2, pos, {
        "chatId": CHAT, "text": "=Das hat nicht geklappt ({{ $json.error_code }}).",
        "additionalFields": {"appendAttribution": False}}, zugang="telegram")


fehler("Analyse-Fehler melden", [900, 240])
fehler("Render-Fehler melden", [2940, 240])

kette = ["Reel per Telegram", "Analysiere das Foto", "Status abfragen", "Analyse fertig?",
         "Hook + Videomotiv", "Caption holen", "Bibliothek laden", "Bibliothek auslesen",
         "Passendes Video wählen", "Video laden", "Video mit Hook rendern", "Render-Status",
         "Video fertig?", "Video herunterladen", "Video an Telegram"]
for von, nach in zip(kette, kette[1:]):
    verbinde(von, nach)
verbinde("Analyse fertig?", "Analyse fehlgeschlagen?", 1)
verbinde("Analyse fehlgeschlagen?", "Analyse-Fehler melden", 0)
verbinde("Analyse fehlgeschlagen?", "3 Sekunden warten", 1)
verbinde("3 Sekunden warten", "Status abfragen")
verbinde("Video fertig?", "Rendern fehlgeschlagen?", 1)
verbinde("Rendern fehlgeschlagen?", "Render-Fehler melden", 0)
verbinde("Rendern fehlgeschlagen?", "5 Sekunden warten", 1)
verbinde("5 Sekunden warten", "Render-Status")

notiz("## 1 · Reel schicken\nScreenshot eines fremden Reels an den Bot, den Link als Bildunterschrift.",
      [-60, -240], 260, 660, 7)
notiz("## 2 · Reel verstehen\nDie Analyse-App liest Hook und Bildmotiv aus dem Screenshot. Die Caption-API holt den Text zum Link.",
      [220, -240], 1120, 660, 5)
notiz("## 3 · Passendes Video\nIn bibliothek.json hat jedes Video eine Bildbeschreibung. Gewählt wird das Video, das am besten zum Motiv passt.",
      [1360, -240], 860, 660, 6)
notiz("## 4 · Neues Video\nDer Visual Hook Generator legt die Hook über das gewählte Video und liefert ein fertiges 9:16-Video.",
      [2240, -240], 880, 660, 4)
notiz("## 5 · Antwort\nDas Video kommt mit Hook und Original-Caption zurück in den Chat.",
      [3140, -240], 300, 660, 3)

workflow = {
    "id": "ReelZuVideo0001",
    "name": "Fremdes Reel rein, eigenes Video raus",
    "nodes": nodes,
    "connections": connections,
    "settings": {"executionOrder": "v1"},
    "pinData": {},
    "active": False,
}
(HIER / "workflow.json").write_text(json.dumps(workflow, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"workflow.json geschrieben: {len([n for n in nodes if 'sticky' not in n['type']])} Knoten")
