"""RADAR — raccoglie le uscite musicali del giorno nei generi di Alexander.

Fonti (aperte e gratuite, senza chiavi):
  - Deezer API: uscite degli artisti del "pool" (preferiti + simili + simili dei simili)
  - MusicBrainz: uscite di nicchia cercate per genere (tag)

Scrive docs/data.json (letto dalla pagina docs/index.html) e, se c'è la
variabile NTFY_TOPIC, manda una notifica al telefono con ntfy.

Uso:  python3 radar.py            (normale)
      python3 radar.py --giorni 7 (guarda indietro di 7 giorni, per prova)
"""
import argparse, datetime as dt, json, math, os, pathlib, re, threading, time
import urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

QUI = pathlib.Path(__file__).parent
SEMI = QUI / "seeds.json"
POOL = QUI / "cache/pool.json"
VERSIONE_POOL = 3  # cambiala per forzare la ricostruzione
DATI = QUI / "docs/data.json"
UA = "RadarUscite/1.0 (progetto personale, uso non commerciale)"

SEZIONI = {
    "trap_it": "Trap italiana",
    "rap_scuro": "Rap scuro",
    "hyperpop": "Hyperpop / glitch",
    "dark_club": "Dark / EBM / techno",
    "eccezioni": "Eccezioni (rock/metal)",
    "scoperte": "Scoperte",
}
# Gente che non deve MAI comparire (indie/itpop italiano)
VIETATI = {"frah quintale", "coez", "franco126", "calcutta", "chiello", "carl brave", "gazzelle",
           "tommaso paradiso", "thegiornalisti", "ultimo", "tananai", "fulminacci", "colapesce",
           "dimartino", "pinguini tattici nucleari", "lda", "olly", "the zen circus", "zen circus",
           "burial", "dargen d'amico", "brunori sas", "cosmo", "motta", "ex-otago", "canova"}
# Titoli da scartare: Natale, live, ristampe
TITOLI_NO = re.compile(r"christmas|xmas|weihnacht|natale|navidad|no[eë]l|santa|live at|\(live|live in |"
                       r"anniversary|karaoke|sped up|slowed|lullab|kinderl", re.I)
# Generi Deezer esclusi: Jazz, Country, Salsa, Classica, Bambini, Blues, Cumbia, Reggaeton, Reggae, Folk, Soul&Funk
GENERI_NO = {129, 84, 67, 98, 95, 153, 71, 122, 144, 466, 169, 173, 81, 16, 2, 197}
# Generi Deezer ammessi per sezione (le Scoperte usano quelli della sezione da cui vengono)
# 116 Rap, 106 Electro, 113 Dance, 85 Alternative, 132 Pop, 152 Rock, 464 Metal, 75 Brasile
SEZ_GENERI = {
    "trap_it": {116, 106, 113},
    "rap_scuro": {116, 106, 113, 85, 152, 464, 75},
    "hyperpop": {132, 106, 113, 85, 116},
    "dark_club": {106, 113, 85, 152},
    "eccezioni": {152, 464, 85, 132, 106, 113},
}
# Scoperte "diverse": generi fuori dalla sezione d'origine, ammessi solo se il pezzo è solido
GENERI_LARGHI = {116, 106, 113, 85, 132, 152, 464, 75}

TAG_MB = {  # tag MusicBrainz -> sezione
    "hyperpop": "hyperpop", "digicore": "hyperpop", "glitchcore": "hyperpop",
    "darkwave": "dark_club", "coldwave": "dark_club", "cold wave": "dark_club", "ebm": "dark_club",
    "industrial": "dark_club", "hard techno": "dark_club", "hardgroove": "dark_club",
    "industrial techno": "dark_club", "witch house": "rap_scuro", "trap metal": "rap_scuro",
    "horrorcore": "rap_scuro", "cloud rap": "rap_scuro", "italian trap": "trap_it",
    "trap italiana": "trap_it", "italian hip hop": "trap_it", "italian rap": "trap_it",
    "drill": "rap_scuro", "uk drill": "rap_scuro", "phonk": "rap_scuro", "rage": "rap_scuro",
    "emo rap": "rap_scuro", "deutschrap": "rap_scuro", "memphis rap": "rap_scuro",
    "breakcore": "hyperpop", "jersey club": "hyperpop", "pluggnb": "hyperpop", "electroclash": "hyperpop",
    "post-punk": "dark_club", "synth-punk": "dark_club", "minimal wave": "dark_club",
    "techno": "dark_club", "hardstyle": "dark_club", "gabber": "dark_club", "hardcore techno": "dark_club",
    "schranz": "dark_club", "hard trance": "dark_club", "aggrotech": "dark_club", "dark electro": "dark_club",
}

# ---------------------------------------------------------------- rete
_lock = threading.Lock()
_ultimo = [0.0]


def _aspetta(intervallo):
    with _lock:
        attesa = _ultimo[0] + intervallo - time.time()
        if attesa > 0:
            time.sleep(attesa)
        _ultimo[0] = time.time()


def get_json(url, intervallo=0.13, tentativi=4):
    for i in range(tentativi):
        _aspetta(intervallo)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode("utf-8"))
            if isinstance(d, dict) and "error" in d and isinstance(d["error"], dict):
                if d["error"].get("code") == 4:  # troppe richieste
                    time.sleep(5)
                    continue
                return None
            return d
        except Exception:
            time.sleep(2 * (i + 1))
    return None


def dz(percorso, **q):
    return get_json("https://api.deezer.com/" + percorso + ("?" + urllib.parse.urlencode(q) if q else ""))


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


# ---------------------------------------------------------------- pool di artisti
def trova_artista(nome):
    d = dz("search/artist", q=nome, limit=5)
    for a in (d or {}).get("data", []):
        if norm(a["name"]) == norm(nome):
            return a
    return None


def costruisci_pool():
    """preferiti (livello 0) -> simili (1) -> simili dei simili (2, sezione Scoperte)."""
    semi = json.loads(SEMI.read_text(encoding="utf-8"))
    pool = {}

    def aggiungi(a, sez, livello):
        k = str(a["id"])
        if a["name"].lower() in VIETATI:
            return False
        if k in pool and pool[k]["livello"] <= livello:
            return False
        pool[k] = {"nome": a["name"], "sez": sez, "livello": livello, "fan": a.get("nb_fan", 0)}
        return True

    lista = [(n, s) for s, nomi in semi.items() for n in nomi]
    with ThreadPoolExecutor(6) as ex:
        trovati = list(ex.map(lambda x: (trova_artista(x[0]), x[1]), lista))
    for a, sez in trovati:
        if a:
            aggiungi(a, sez, 0)
    print(f"  livello 0: {len(pool)} artisti")

    def simili(k):
        return k, (dz(f"artist/{k}/related", limit=20) or {}).get("data", [])

    liv0 = [k for k, v in pool.items() if v["livello"] == 0]
    with ThreadPoolExecutor(6) as ex:
        ris1 = list(ex.map(simili, liv0))
    nuovi1 = []
    for k, rel in ris1:
        sez = pool[k]["sez"]
        for a in rel[:8] if sez == "eccezioni" else rel:
            if sez == "eccezioni" and a.get("nb_fan", 0) < 50_000:
                continue  # in generi che ti piacciono meno: solo artisti solidi
            if aggiungi(a, sez, 1) and sez != "eccezioni":
                nuovi1.append(str(a["id"]))
    print(f"  livello 1: {len(nuovi1)} artisti simili")

    # Scoperte: simili dei simili, solo artisti non troppo famosi.
    # Parto da un campione a rotazione (cambia ogni settimana) per restare veloce.
    import random
    random.seed(dt.date.today().isocalendar()[1])
    campione = random.sample(nuovi1, min(len(nuovi1), 1200))
    with ThreadPoolExecutor(6) as ex:
        ris2 = list(ex.map(simili, campione))
    n2 = 0
    for k, rel in ris2:
        for a in rel[:8]:
            if n2 >= 4000:
                break
            if 300 <= a.get("nb_fan", 0) <= 400_000 and aggiungi(a, "scoperte", 2):
                pool[str(a["id"])]["da"] = pool[k]["sez"]
                n2 += 1
    print(f"  livello 2 (scoperte): {n2} artisti")
    POOL.parent.mkdir(exist_ok=True)
    POOL.write_text(json.dumps({"creato": dt.date.today().isoformat(), "versione": VERSIONE_POOL, "artisti": pool},
                               ensure_ascii=False), encoding="utf-8")
    return pool


def carica_pool():
    if POOL.exists():
        d = json.loads(POOL.read_text(encoding="utf-8"))
        eta = (dt.date.today() - dt.date.fromisoformat(d["creato"])).days
        if eta < 7 and d.get("versione") == VERSIONE_POOL:
            return d["artisti"]
    print("Ricostruisco il pool di artisti (una volta a settimana)...")
    return costruisci_pool()


# ---------------------------------------------------------------- uscite
def punteggio(fan, rank, livello):
    """0-100. Quanto è 'solido' il pezzo: fan dell'artista + ascolti del brano."""
    f = min(max((math.log10(max(fan, 1)) - 2) / 4, 0), 1)       # 100 fan -> 0, 1M fan -> 1
    r = min(max((math.log10(max(rank, 1)) - 4) / 2, 0), 1)      # rank 10k -> 0, 1M -> 1
    s = 70 * f + 30 * r
    if livello == 0:
        s += 5
    return round(min(s, 100))


def dettaglio_album(album_id):
    alb = dz(f"album/{album_id}")
    if not alb:
        return None
    tracce = (alb.get("tracks") or {}).get("data", [])
    if not tracce:
        return None
    lead = max(tracce, key=lambda t: t.get("rank", 0))
    return alb, lead


def uscite_artista(k, info, da, a):
    d = dz(f"artist/{k}/albums", limit=6)
    out = []
    for alb in (d or {}).get("data", []):
        rd = alb.get("release_date", "")
        if da <= rd <= a:
            out.append((k, info, alb))
    return out


def elemento(k, info, alb_breve, fonte="Deezer"):
    det = dettaglio_album(alb_breve["id"])
    if not det:
        return None
    alb, lead = det
    gid = alb.get("genre_id", 0)
    if gid in GENERI_NO or TITOLI_NO.search(alb.get("title", "")):
        return None
    ammessi = SEZ_GENERI.get(info.get("da") or info["sez"])
    fuori_genere = bool(ammessi and gid > 0 and gid not in ammessi)
    if fuori_genere and not (info["sez"] == "scoperte" and gid in GENERI_LARGHI):
        return None
    artista = alb.get("artist", {}).get("name", info["nome"])
    if artista.lower() in VIETATI:
        return None
    fan = alb.get("artist", {}).get("nb_fan") or info.get("fan", 0)
    if not fan:
        fan = (dz(f"artist/{k}") or {}).get("nb_fan", 0)
    if fan < (50 if info["livello"] == 0 else 250):
        return None
    s = punteggio(fan, lead.get("rank", 0), info["livello"])
    if fuori_genere and s < 50:
        return None  # scoperta di un genere diverso: la tengo solo se è forte
    if info["sez"] == "eccezioni" and info["livello"] > 0 and s < 55:
        return None  # eccezioni: dei simili solo pezzi forti
    cerca = f"{artista} {alb['title']}"
    return {
        "id": f"dz{alb['id']}",
        "titolo": alb["title"],
        "artista": artista,
        "tipo": {"single": "Singolo", "ep": "EP", "album": "Album", "compile": "Raccolta"}.get(alb.get("record_type"), "Uscita"),
        "data": alb.get("release_date"),
        "cover": alb.get("cover_medium") or alb.get("cover"),
        "etichetta": alb.get("label", ""),
        "brani": alb.get("nb_tracks", 0),
        "fan": fan,
        "sez": info["sez"],
        "da": info.get("da"),
        "preferito": info["livello"] == 0,
        "voto": s,
        "livello": "forte" if s >= 55 else "chicca",
        "traccia": {"id": lead["id"], "titolo": lead["title"]},
        "link": {
            "deezer": alb.get("link"),
            "spotify": "https://open.spotify.com/search/" + urllib.parse.quote(cerca),
            "youtube": "https://www.youtube.com/results?search_query=" + urllib.parse.quote(cerca),
        },
        "fonte": fonte,
        "genere": gid,
    }


def pulisci(uscite):
    """Toglie doppioni e tiene una sola uscita per artista (la migliore)."""
    per_artista = {}
    for u in sorted(uscite, key=lambda x: -x["voto"]):
        k = norm(u["artista"])
        if k in per_artista:
            per_artista[k]["altre"] = per_artista[k].get("altre", 0) + 1
            continue
        per_artista[k] = u
    return list(per_artista.values())


def da_musicbrainz(da, a, gia):
    """Uscite di nicchia per tag. Poi provo a trovarle su Deezer per avere l'anteprima."""
    out = []
    visti = set()
    for tag, sez in TAG_MB.items():
        q = f'tag:"{tag}" AND firstreleasedate:[{da} TO {a}]'
        url = "https://musicbrainz.org/ws/2/release-group/?" + urllib.parse.urlencode(
            {"query": q, "fmt": "json", "limit": 50})
        d = get_json(url, intervallo=1.2) or {}
        for rg in d.get("release-groups", []):
            artista = "".join(c.get("name", "") + c.get("joinphrase", "") for c in rg.get("artist-credit", []))
            titolo = rg.get("title", "")
            chiave = norm(artista + titolo)
            if chiave in visti or artista.lower() in VIETATI:
                continue
            visti.add(chiave)
            ris = dz("search/album", q=f'artist:"{artista}" album:"{titolo}"', limit=3) or {}
            trovato = next((x for x in ris.get("data", []) if norm(x["title"]) == norm(titolo)), None)
            if trovato:
                if f"dz{trovato['id']}" in gia:
                    continue
                art = trovato.get("artist", {})
                info = {"nome": art.get("name", artista), "sez": sez, "livello": 2, "fan": 0}
                el = elemento(str(art.get("id")), info, trovato, fonte="MusicBrainz")
                if el:
                    out.append(el)
    return out


# ---------------------------------------------------------------- notifica
def notifica(nuovi, url_pagina):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic or not nuovi:
        return
    forti = [x for x in nuovi if x["livello"] == "forte"]
    top = sorted(nuovi, key=lambda x: -x["voto"])[:3]
    testo = f"{len(nuovi)} uscite nuove ({len(forti)} forti). In cima: " + ", ".join(
        f"{x['artista']} – {x['titolo']}" for x in top)
    req = urllib.request.Request(
        "https://ntfy.sh/" + topic, data=testo.encode("utf-8"), method="POST",
        headers={"Title": "RADAR - uscite di oggi", "Tags": "headphones",
                 **({"Click": url_pagina} if url_pagina else {})})
    try:
        urllib.request.urlopen(req, timeout=20)
        print("Notifica inviata.")
    except Exception as e:
        print("Notifica non inviata:", e)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--giorni", type=int, default=2, help="quanti giorni indietro guardare")
    ap.add_argument("--no-mb", action="store_true", help="salta MusicBrainz")
    args = ap.parse_args()

    oggi = dt.date.today()
    da = (oggi - dt.timedelta(days=args.giorni)).isoformat()
    a = oggi.isoformat()

    vecchi = json.loads(DATI.read_text(encoding="utf-8")) if DATI.exists() else {"giorni": []}
    gia = {x["id"] for g in vecchi["giorni"] for x in g["uscite"]}

    pool = carica_pool()
    print(f"Controllo {len(pool)} artisti, uscite dal {da} al {a}...")
    with ThreadPoolExecutor(8) as ex:
        trovate = [u for lst in ex.map(lambda kv: uscite_artista(kv[0], kv[1], da, a), pool.items()) for u in lst]
    trovate = [t for t in trovate if f"dz{t[2]['id']}" not in gia]
    unici = {t[2]["id"]: t for t in trovate}
    print(f"  {len(unici)} uscite nuove su Deezer, prendo i dettagli...")
    with ThreadPoolExecutor(8) as ex:
        nuovi = [e for e in ex.map(lambda t: elemento(*t), unici.values()) if e]

    if not args.no_mb:
        print("Cerco su MusicBrainz...")
        mb = da_musicbrainz(da, a, gia | {x["id"] for x in nuovi})
        nuovi += mb
        print(f"  {len(mb)} da MusicBrainz")

    giorni = [g for g in vecchi["giorni"] if g["data"] != a]
    oggi_prima = next((g for g in vecchi["giorni"] if g["data"] == a), None)
    gia_artisti = {norm(x["artista"]) for g in giorni[:2] for x in g["uscite"]}
    nuovi = [x for x in pulisci(nuovi) if norm(x["artista"]) not in gia_artisti]
    nuovi.sort(key=lambda x: (x["livello"] != "forte", -x["voto"]))
    uscite_oggi = pulisci((oggi_prima["uscite"] if oggi_prima else []) + nuovi)
    uscite_oggi.sort(key=lambda x: (x["livello"] != "forte", -x["voto"]))
    giorni.insert(0, {"data": a, "uscite": uscite_oggi})
    giorni = giorni[:14]  # tengo due settimane

    DATI.write_text(json.dumps({"aggiornato": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
                                "sezioni": SEZIONI, "giorni": giorni}, ensure_ascii=False), encoding="utf-8")
    print(f"Fatto: {len(nuovi)} nuove uscite salvate.")
    notifica(nuovi, os.environ.get("PAGINA_URL", ""))


if __name__ == "__main__":
    main()
