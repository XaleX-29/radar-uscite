"""Raccoglie i "Non mi piace" mandati dalla pagina (via ntfy) e li salva in cache/voti.json.

ntfy.sh tiene i messaggi solo ~12 ore, quindi GitHub lancia questo script ogni 3 ore.
"""
import json, pathlib, urllib.request

QUI = pathlib.Path(__file__).parent
VOTI = QUI / "cache/voti.json"
TOPIC = json.loads((QUI / "docs/config.json").read_text())["voti"]  # canale dei voti (lo usa anche la pagina)


def main():
    voti = json.loads(VOTI.read_text(encoding="utf-8")) if VOTI.exists() else {"messaggi": {}}
    url = f"https://ntfy.sh/{TOPIC}/json?poll=1&since=all"
    req = urllib.request.Request(url, headers={"User-Agent": "RadarUscite/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            righe = r.read().decode("utf-8").splitlines()
    except Exception as e:
        print("ntfy non risponde, riprovo al prossimo giro:", e)
        righe = []
    nuovi = 0
    for riga in righe:
        try:
            m = json.loads(riga)
            if m.get("event") != "message" or m["id"] in voti["messaggi"]:
                continue
            dato = json.loads(m["message"])
            dato["quando"] = m.get("time")
            voti["messaggi"][m["id"]] = dato
            nuovi += 1
        except Exception:
            continue
    VOTI.parent.mkdir(exist_ok=True)
    VOTI.write_text(json.dumps(voti, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"{nuovi} voti nuovi, {len(voti['messaggi'])} in totale.")


def carica_voti():
    """Restituisce (non_mi_piace, mi_piace): voti validi, tolti quelli annullati."""
    if not VOTI.exists():
        return [], []
    msg = sorted(json.loads(VOTI.read_text(encoding="utf-8"))["messaggi"].values(),
                 key=lambda d: d.get("quando") or 0)
    attivi = {"no": {}, "si": {}}
    for d in msg:
        if d.get("azione") == "annulla":
            attivi[d.get("tipo", "no")].pop(d.get("id"), None)
        elif d.get("azione") in attivi and d.get("id"):
            attivi[d["azione"]][d["id"]] = d
    return list(attivi["no"].values()), list(attivi["si"].values())


if __name__ == "__main__":
    main()
