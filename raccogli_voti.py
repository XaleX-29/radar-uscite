"""Raccoglie i "Non mi piace" mandati dalla pagina (servizio su Cloudflare, vedi servizio_voti/) e li salva in cache/voti.json.

GitHub lancia questo script ogni 3 ore. Il servizio conserva tutti i voti, quindi un giro saltato non perde nulla.
Prima passavano da ntfy.sh, che però rifiuta gli invii fatti dalla pagina (403 "blocked").
"""
import json, pathlib, urllib.request

QUI = pathlib.Path(__file__).parent
VOTI = QUI / "cache/voti.json"
INDIRIZZO = json.loads((QUI / "docs/config.json").read_text())["voti"]  # indirizzo del servizio (lo usa anche la pagina)


def main():
    voti = json.loads(VOTI.read_text(encoding="utf-8")) if VOTI.exists() else {"messaggi": {}}
    req = urllib.request.Request(INDIRIZZO, headers={"User-Agent": "RadarUscite/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            righe = r.read().decode("utf-8").splitlines()
    except Exception as e:
        print("il servizio dei voti non risponde, riprovo al prossimo giro:", e)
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
