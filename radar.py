"""RADAR — raccoglie le uscite musicali del giorno nei generi di Alexander.

Fonti (gratuite):
  - Deezer API: uscite degli artisti del "pool" (preferiti + simili + simili dei simili)
  - MusicBrainz: uscite di nicchia cercate per genere (tag)
  - MusicBrainz (artisti): generi veri (tag scritti dagli utenti), per filtrare meglio
Impara dai tasti ✕ / ♥ della pagina (cache/voti.json).

Scrive docs/data.json (letto dalla pagina docs/index.html) e, se c'è la
variabile NTFY_TOPIC, manda una notifica al telefono con ntfy.

Uso:  python3 radar.py            (normale)
      python3 radar.py --giorni 7 (guarda indietro di 7 giorni, per prova)
"""
import argparse, datetime as dt, json, math, os, pathlib, re, threading, time
import urllib.parse, urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import generi
from raccogli_voti import carica_voti

QUI = pathlib.Path(__file__).parent
SEMI = QUI / "seeds.json"
POOL = QUI / "cache/pool.json"
VERSIONE_POOL = 7  # cambiala per forzare la ricostruzione
DATI = QUI / "docs/data.json"
UA = "RadarUscite/1.0 (progetto personale, uso non commerciale)"

SEZIONI = {
    "trap_it": "Trap italiana",
    "rap_scuro": "Rap / trap estero",
    "hyperpop": "Hyperpop / glitch",
    "dark_club": "Dark / EBM / techno",
    "pop_scuro": "Pop scuro",
    "eccezioni": "Eccezioni (rock/metal)",
    "scoperte": "Scoperte e altro",
}
# Gente che non deve MAI comparire (indie/itpop italiano)
VIETATI = {"frah quintale", "coez", "franco126", "calcutta", "chiello", "carl brave", "gazzelle",
           "tommaso paradiso", "thegiornalisti", "ultimo", "tananai", "fulminacci", "colapesce",
           "dimartino", "pinguini tattici nucleari", "lda", "olly", "the zen circus", "zen circus",
           "burial", "dargen d'amico", "brunori sas", "cosmo", "motta", "ex-otago", "canova"}
# Titoli da scartare: Natale, live, ristampe
TITOLI_NO = re.compile(r"christmas|xmas|weihnacht|natale|navidad|no[eë]l|\bsanta(?:'s|’s| claus| baby| tell me| is coming)\b|live at|\(live|live in |"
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
    "pop_scuro": {132, 85, 106, 113, 116, 152, 165, 466},  # anche R&B e folk
    "eccezioni": {152, 464, 85, 132, 106, 113},
}
# Pop da classifica che Deezer dà come simile a Billie Eilish & co., ma non è scuro
POP_NO = {"harry styles", "charlie puth", "selena gomez", "olivia rodrigo", "madison beer", "ellie goulding",
          "sam smith", "the kid laroi", "mgk", "lauv", "alessia cara", "vance joy", "bastille", "charli xcx", "dean lewis"}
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
    "dark pop": "pop_scuro", "alternative r&b": "pop_scuro", "southern gothic": "pop_scuro", "slowcore": "pop_scuro",
    "schranz": "dark_club", "hard trance": "dark_club", "aggrotech": "dark_club", "dark electro": "dark_club",
}

# ---------------------------------------------------------------- gusti imparati da ✕ e ♥
SCARTI, PIACIUTI = carica_voti()
# ✕ su un'uscita intera blocca l'artista; ✕ su una sola canzone di un album pesa solo su generi/tag
SCARTI_USCITE = [d for d in SCARTI if not d.get("brano_id")]
BLOCCATI = {norm_ for d in SCARTI_USCITE for norm_ in [re.sub(r"[^a-z0-9]", "", d.get("artista", "").lower())] if norm_}
BLOCCATI_ID = {str(d["artista_id"]) for d in SCARTI_USCITE if d.get("artista_id")}
PADRI_NO = Counter(str(d["padre"]) for d in SCARTI_USCITE if d.get("padre"))
SEZ_GEN_NO = Counter((d.get("sez"), d.get("genere")) for d in SCARTI)
PADRI_SI = Counter(str(d["padre"]) for d in PIACIUTI if d.get("padre"))
SEZ_GEN_SI = Counter((d.get("sez"), d.get("genere")) for d in PIACIUTI)
TAG_NO = Counter(t for d in SCARTI for t in d.get("tags", []))
TAG_SI = Counter(t for d in PIACIUTI for t in d.get("tags", []))


def penalita(padre, sez, genere, tags=()):
    """Punti tolti (positivo) o aggiunti (negativo) in base a ✕ e ♥ su roba simile."""
    meno = 12 * PADRI_NO.get(str(padre), 0) + 4 * SEZ_GEN_NO.get((sez, genere), 0)
    meno += min(2 * sum(TAG_NO.get(t, 0) for t in tags), 12)
    piu = 8 * PADRI_SI.get(str(padre), 0) + 3 * SEZ_GEN_SI.get((sez, genere), 0)
    piu += min(2 * sum(TAG_SI.get(t, 0) for t in tags), 12)
    return min(meno, 45) - min(piu, 25)


# ---------------------------------------------------------------- generi veri da MusicBrainz
# (Last.fm ora vuole l'abbonamento Pro, MusicBrainz è gratis e senza chiave)
TAG_CACHE = QUI / "cache/tag_artisti.json"
# tag che non vuoi mai (se sono tra i primi 3 dell'artista)
TAG_VIETATI = {"jazz", "country", "schlager", "christmas", "classical", "bollywood", "folk",
               "singer-songwriter", "cantautori", "indie pop", "italian indie", "itpop", "easy listening",
               "gospel", "reggaeton", "latin", "children's music", "musica leggera", "volksmusik",
               "smooth jazz", "new age", "worship", "christian", "bhangra", "filmi"}
# tag rock/metal: ok solo in Eccezioni e Rap scuro (trap metal ecc.)
TAG_ROCK = {"rock", "indie rock", "alternative rock", "hard rock", "classic rock", "metal", "heavy metal",
            "metalcore", "post-hardcore", "punk", "pop punk", "garage rock", "grunge", "emo",
            "post-rock", "shoegaze", "stoner rock", "progressive rock", "thrash metal", "death metal"}
# nel Pop scuro questi vanno bene (David Kushner, Ethel Cain, The Neighbourhood...)
TAG_OK_POP_SCURO = {"folk", "singer-songwriter", "indie pop", "rock", "indie rock", "alternative rock", "shoegaze"}
_tag = json.loads(TAG_CACHE.read_text(encoding="utf-8")) if TAG_CACHE.exists() else {}
_tag_lock = threading.Lock()
_mb_ultimo = [0.0]


def generi_artista(artista):
    """Tag dell'artista su MusicBrainz (più votati prima). [] se non trovato. Salvati in cache."""
    k = norm(artista)
    if not k:
        return []
    with _tag_lock:
        if k in _tag:
            return _tag[k]
        attesa = _mb_ultimo[0] + 1.1 - time.time()  # MusicBrainz: max 1 richiesta al secondo
        if attesa > 0:
            time.sleep(attesa)
        _mb_ultimo[0] = time.time()
        url = "https://musicbrainz.org/ws/2/artist/?" + urllib.parse.urlencode(
            {"query": f'artist:"{artista}"', "fmt": "json", "limit": 3})
        d = None
        for tentativo in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=20) as r:
                    d = json.loads(r.read().decode("utf-8"))
                break
            except Exception:
                time.sleep(2 + 2 * tentativo)  # MusicBrainz occupato: aspetto e riprovo
        if d is None:
            return []  # non salvo in cache: riprovo la prossima volta
        tags = []
        for a in d.get("artists", []):
            if norm(a.get("name", "")) == k and a.get("tags"):
                tags = [t["name"].lower() for t in sorted(a["tags"], key=lambda t: -t.get("count", 0))][:5]
                break
        _tag[k] = tags
        return tags


def salva_tag():
    TAG_CACHE.parent.mkdir(exist_ok=True)
    TAG_CACHE.write_text(json.dumps(_tag, ensure_ascii=False), encoding="utf-8")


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
def trova_artista(nome, idd=None):
    """Artista su Deezer. Con l'id (preso dal codice ISRC della canzone) è esatto;
    solo col nome, tra gli omonimi prendo quello con più fan."""
    if idd:
        a = dz(f"artist/{idd}")
        if a and a.get("id"):
            return a
    d = dz("search/artist", q=nome, limit=10)
    uguali = [a for a in (d or {}).get("data", []) if norm(a["name"]) == norm(nome)]
    return max(uguali, key=lambda a: a.get("nb_fan", 0)) if uguali else None


def costruisci_pool():
    """preferiti (livello 0) -> simili (1) -> simili dei simili (2, sezione Scoperte)."""
    semi = json.loads(SEMI.read_text(encoding="utf-8"))
    pool = {}

    def aggiungi(a, sez, livello, padre=None):
        k = str(a["id"])
        if a["name"].lower() in VIETATI or k in BLOCCATI_ID or norm(a["name"]) in BLOCCATI:
            return False
        if k in pool and pool[k]["livello"] <= livello:
            return False
        pool[k] = {"nome": a["name"], "sez": sez, "livello": livello, "fan": a.get("nb_fan", 0), "padre": padre}
        return True

    # seeds.json: {sezione: [[nome, id_deezer_o_null], ...]} (vecchio formato: solo nomi)
    lista = [((v, None) if isinstance(v, str) else tuple(v), sez) for sez, voci in semi.items() for v in voci]
    with ThreadPoolExecutor(6) as ex:
        trovati = list(ex.map(lambda x: (trova_artista(*x[0]), x[1]), lista))
    for a, sez in trovati:
        if a:
            aggiungi(a, sez, 0)
    aggiungi_piaciuti(pool)
    print(f"  livello 0: {len(pool)} artisti")

    def simili(k):
        return k, (dz(f"artist/{k}/related", limit=20) or {}).get("data", [])

    liv0 = [k for k, v in pool.items() if v["livello"] == 0]
    with ThreadPoolExecutor(6) as ex:
        ris1 = list(ex.map(simili, liv0))
    nuovi1 = []
    # Pop scuro: un simile entra solo se è simile ad almeno 2 dei tuoi, sennò arriva il pop da classifica
    volte = Counter(str(a["id"]) for k, rel in ris1 if pool[k]["sez"] == "pop_scuro" for a in rel)
    for k, rel in ris1:
        sez = pool[k]["sez"]
        for a in rel[:8] if sez == "eccezioni" else rel:
            if sez == "eccezioni" and a.get("nb_fan", 0) < 50_000:
                continue  # in generi che ti piacciono meno: solo artisti solidi
            if sez == "pop_scuro" and (volte[str(a["id"])] < 2 or a["name"].lower() in POP_NO):
                continue
            if aggiungi(a, sez, 1, padre=k) and sez not in ("eccezioni", "pop_scuro"):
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
            if 300 <= a.get("nb_fan", 0) <= 400_000 and aggiungi(a, "scoperte", 2, padre=k):
                pool[str(a["id"])]["da"] = pool[k]["sez"]
                n2 += 1
    print(f"  livello 2 (scoperte): {n2} artisti")
    POOL.parent.mkdir(exist_ok=True)
    POOL.write_text(json.dumps({"creato": dt.date.today().isoformat(), "versione": VERSIONE_POOL, "artisti": pool},
                               ensure_ascii=False), encoding="utf-8")
    return pool


def aggiungi_piaciuti(pool):
    """Gli artisti col ♥ diventano 'seguiti' (livello 0)."""
    for d in PIACIUTI:
        k = str(d.get("artista_id") or "")
        if not k and d.get("artista"):  # uscite vecchie senza id: lo cerco per nome
            trovato = trova_artista(d["artista"])
            k = str(trovato["id"]) if trovato else ""
        if not k or (k in pool and pool[k]["livello"] == 0):
            continue
        sez = d.get("sez", "scoperte")
        if sez == "scoperte":
            sez = d.get("da") or "scoperte"
        pool[k] = {"nome": d.get("artista", ""), "sez": sez, "livello": 0, "fan": 0, "padre": None}


def carica_pool():
    if POOL.exists():
        d = json.loads(POOL.read_text(encoding="utf-8"))
        eta = (dt.date.today() - dt.date.fromisoformat(d["creato"])).days
        if eta < 7 and d.get("versione") == VERSIONE_POOL:
            aggiungi_piaciuti(d["artisti"])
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
    return alb, lead, tracce


def migliori(tracce, n=3):
    """I pezzi più ascoltati di un album/EP."""
    return [{"id": t["id"], "titolo": t["title"]}
            for t in sorted(tracce, key=lambda t: -t.get("rank", 0))[:n]]


def uscite_artista(k, info, da, a):
    # Deezer NON ordina per data: con un limite basso si perdono le uscite nuove
    d = dz(f"artist/{k}/albums", limit=100)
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
    alb, lead, tracce = det
    gid = alb.get("genre_id", 0)
    if (gid in GENERI_NO and not (gid == 466 and info["sez"] == "pop_scuro")) or TITOLI_NO.search(alb.get("title", "")):
        return None
    ammessi = SEZ_GENERI.get(info.get("da") or info["sez"])
    fuori_genere = bool(ammessi and gid > 0 and gid not in ammessi)
    if fuori_genere and not (info["sez"] == "scoperte" and gid in GENERI_LARGHI):
        return None
    artista = alb.get("artist", {}).get("name", info["nome"])
    if artista.lower() in VIETATI or norm(artista) in BLOCCATI or str(k) in BLOCCATI_ID:
        return None
    fan = alb.get("artist", {}).get("nb_fan") or info.get("fan", 0)
    if not fan:
        fan = (dz(f"artist/{k}") or {}).get("nb_fan", 0)
    if fan < (50 if info["livello"] == 0 else 250) and not any(norm(artista) == norm(d.get("artista", "")) for d in PIACIUTI):
        return None
    # Artisti seguiti: niente tag MusicBrainz, cercati per nome possono essere di un omonimo (es. Shiva)
    tags = [] if info["livello"] == 0 else info.get("tags") or generi_artista(artista)
    if tags:
        ok = TAG_OK_POP_SCURO if info["sez"] == "pop_scuro" else set()
        primi = set(tags[:3])
        if primi & (TAG_VIETATI - ok):
            return None
        if info["sez"] not in ("eccezioni", "rap_scuro") and tags[0] in TAG_ROCK - ok:
            return None  # rock/metal solo nelle Eccezioni (e nel rap scuro, per il trap metal)
    s = punteggio(fan, lead.get("rank", 0), info["livello"])
    s -= penalita(info.get("padre"), info["sez"], gid, tags or ())
    s = min(s, 100)
    if s < 18:
        return None  # troppo vicino a cose che hai scartato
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
        "pezzi": migliori(tracce) if len(tracce) > 1 else [],
        "link": {
            "deezer": alb.get("link"),
            "spotify": "https://open.spotify.com/search/" + urllib.parse.quote(cerca),
            "youtube": "https://www.youtube.com/results?search_query=" + urllib.parse.quote(cerca),
        },
        "fonte": fonte,
        "genere": gid,
        "artista_id": str(k),
        "padre": info.get("padre"),
        "tags": (tags or [])[:3],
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


MB_MINUTI = 15  # tempo massimo per MusicBrainz: se è lentissimo, il radar salva comunque il resto


def mb_cerca(entita, query, scadenza, offset=0):
    """Ricerca su MusicBrainz. Risponde spesso 503 (occupato): insisto. None se non ce la fa."""
    url = f"https://musicbrainz.org/ws/2/{entita}/?" + urllib.parse.urlencode(
        {"query": query, "fmt": "json", "limit": 100, "offset": offset})
    for tentativo in range(8):
        if time.time() > scadenza:
            return None
        time.sleep(1.2 + tentativo)  # max 1 richiesta al secondo
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            continue
    return None


def mb_uscite(da, a, scadenza):
    """Tutte le uscite con data precisa tra da e a, un giorno alla volta. -> (uscite, ricerche perse)"""
    trovate, perse = {}, 0
    g, fine = dt.date.fromisoformat(da), dt.date.fromisoformat(a)
    while g <= fine:
        # Per MusicBrainz un'uscita datata solo "2026" vale per ogni giorno del 2026: la escludo
        # togliendo quelle che valgono anche per un altro mese o un altro giorno dello stesso mese.
        altro_mese = g.replace(month=1 if g.month > 6 else 12, day=15)
        altro_giorno = g.replace(day=1 if g.day > 14 else 28)
        base = f"firstreleasedate:{g} AND NOT firstreleasedate:{altro_mese} AND NOT firstreleasedate:{altro_giorno}"
        # massimo 500 risultati per ricerca: il venerdì sono di più, quindi divido per tipo
        for tipo in ("primarytype:single", "NOT primarytype:single"):
            offset, totale = 0, 1
            while offset < min(totale, 500):
                d = mb_cerca("release-group", f"{base} AND {tipo}", scadenza, offset)
                if d is None:
                    perse += 1  # salto solo questa pagina, le altre le provo lo stesso
                else:
                    totale = d.get("count", 0)
                    trovate.update({x["id"]: x for x in d.get("release-groups", [])})
                offset += 100
        g += dt.timedelta(days=1)
    return list(trovate.values()), perse


def mb_tag_artisti(ids, scadenza):
    """Generi degli artisti, 50 per volta, con l'id esatto (niente omonimi). -> (tag, ricerche perse)"""
    tag, perse = {}, 0
    for i in range(0, len(ids), 50):
        d = mb_cerca("artist", "arid:(" + " OR ".join(ids[i:i + 50]) + ")", scadenza)
        if d is None:
            perse += 1
            continue
        for x in d.get("artists", []):
            voti = sorted((t for t in x.get("tags", []) if t.get("count", 0) > 0), key=lambda t: -t["count"])
            tag[x["id"]] = [t["name"].lower() for t in voti][:5]
    return tag, perse


def stesso_nome(x, y):
    return (norm(x) or x.casefold().strip()) == (norm(y) or y.casefold().strip())


def da_musicbrainz(da, a, gia, pool):
    """Uscite di nicchia: prendo tutte quelle del periodo, tengo i tuoi generi (tag dell'uscita o
    dell'artista), poi le cerco su Deezer per avere copertina e anteprima."""
    scadenza = time.time() + MB_MINUTI * 60
    uscite, perse1 = mb_uscite(da, a, scadenza)
    uscite = [x for x in uscite if x.get("artist-credit")]
    tag_art, perse2 = mb_tag_artisti(sorted({x["artist-credit"][0]["artist"]["id"] for x in uscite}), scadenza)
    print(f"  {len(uscite)} uscite su MusicBrainz, ricerche non riuscite: {perse1 + perse2}")
    candidate, out, visti = 0, [], set()
    for rg in uscite:
        cred = rg["artist-credit"][0]
        artista, titolo = cred.get("name") or cred["artist"]["name"], rg.get("title", "")
        tags = [t["name"].lower() for t in rg.get("tags", []) if t.get("count", 0) > 0]
        tags = list(dict.fromkeys(tags + tag_art.get(cred["artist"]["id"], [])))
        sez = next((TAG_MB[t] for t in tags if t in TAG_MB), None)
        if not sez or artista.lower() in VIETATI:
            continue
        candidate += 1
        ris = dz("search/album", q=f'artist:"{artista}" album:"{titolo}"', limit=5) or {}
        trovato = next((x for x in ris.get("data", []) if stesso_nome(x["title"], titolo)
                        and stesso_nome(x.get("artist", {}).get("name", ""), artista)), None)
        if not trovato or f"dz{trovato['id']}" in gia or trovato["id"] in visti:
            continue
        visti.add(trovato["id"])
        k = str(trovato["artist"]["id"])
        info = pool.get(k) or {"nome": artista, "sez": sez, "livello": 2, "fan": 0}
        el = elemento(k, {**info, "tags": tags}, trovato, fonte="MusicBrainz")
        if el and da <= (el["data"] or "") <= a:  # via le ristampe di roba vecchia
            out.append(el)
    print(f"  {candidate} nei tuoi generi, {len(visti)} trovate su Deezer e non ancora in pagina")
    return out


# ---------------------------------------------------------------- notifica
def non_di_notte(ora=None):
    """Se è prima delle 7 in Italia, ntfy tiene la notifica e la consegna alle 7."""
    ora = ora or dt.datetime.now(ZoneInfo("Europe/Rome"))
    sette = ora.replace(hour=7, minute=0, second=0, microsecond=0)
    return {"At": str(int(sette.timestamp()))} if (sette - ora).total_seconds() > 60 else {}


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
        headers={"Title": "RADAR - uscite di oggi", "Tags": "headphones", **non_di_notte(),
                 **({"Click": url_pagina} if url_pagina else {})})
    try:
        urllib.request.urlopen(req, timeout=20)
        print("Notifica inviata.")
    except Exception as e:
        print("Notifica non inviata:", e)


def playlist(oggi):
    """Lista dei ♥ (più recenti prima) in formato 'Artista - Brano' per TuneMyMusic."""
    voci = sorted(PIACIUTI, key=lambda d: -(d.get("quando") or 0))
    out = []
    for d in voci:
        titolo = d.get("brano") or d.get("titolo") or ""
        out.append({"id": d.get("id"), "artista": d.get("artista", ""), "brano": titolo,
                    "quando": d.get("quando") or 0})
    sett = int(time.time()) - 7 * 86400
    settimana = [x for x in out if x["quando"] >= sett]
    (QUI / "docs/playlist.txt").write_text("\n".join(f"{x['artista']} - {x['brano']}" for x in out) + "\n",
                                          encoding="utf-8")
    (QUI / "docs/playlist_settimana.txt").write_text(
        "\n".join(f"{x['artista']} - {x['brano']}" for x in settimana) + "\n", encoding="utf-8")
    return out, settimana


def notifica_playlist(settimana, url_pagina):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic or not settimana or dt.date.today().weekday() != 6:  # solo la domenica
        return
    testo = f"{len(settimana)} pezzi col ♥ questa settimana. Apri la pagina, tocca ♥ Playlist e copiala su TuneMyMusic."
    req = urllib.request.Request(
        "https://ntfy.sh/" + topic, data=testo.encode("utf-8"), method="POST",
        headers={"Title": "RADAR - la tua playlist della settimana", "Tags": "heart", **non_di_notte(),
                 **({"Click": url_pagina + "#playlist"} if url_pagina else {})})
    try:
        urllib.request.urlopen(req, timeout=20)
    except Exception as e:
        print("Notifica playlist non inviata:", e)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--giorni", type=int, default=2, help="quanti giorni indietro guardare")
    ap.add_argument("--giorni-mb", type=int, default=7,
                    help="giorni indietro su MusicBrainz (lì le uscite vengono aggiunte in ritardo)")
    ap.add_argument("--no-mb", action="store_true", help="salta MusicBrainz")
    args = ap.parse_args()

    oggi = dt.date.today()
    da = (oggi - dt.timedelta(days=args.giorni)).isoformat()
    a = oggi.isoformat()

    vecchi = json.loads(DATI.read_text(encoding="utf-8")) if DATI.exists() else {"giorni": []}
    gia = {x["id"] for g in vecchi["giorni"] for x in g["uscite"]}
    print(f"Gusti: {len(SCARTI)} ✕, {len(PIACIUTI)} ♥, {len(BLOCCATI)} artisti bloccati. "
          f"Generi in cache: {len(_tag)} artisti.")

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
        da_mb = (oggi - dt.timedelta(days=args.giorni_mb)).isoformat()
        mb = da_musicbrainz(da_mb, a, gia | {x["id"] for x in nuovi}, pool)
        nuovi += mb
        print(f"  {len(mb)} da MusicBrainz")

    giorni = [g for g in vecchi["giorni"] if g["data"] != a]
    oggi_prima = next((g for g in vecchi["giorni"] if g["data"] == a), None)
    gia_artisti = {norm(x["artista"]) for g in giorni[:2] for x in g["uscite"]}
    nuovi = [x for x in pulisci(nuovi) if norm(x["artista"]) not in gia_artisti]
    print("Controllo il genere vero di ogni uscita...")
    nuovi = generi.assegna(nuovi, dz)
    nuovi.sort(key=lambda x: (x["livello"] != "forte", -x["voto"]))
    uscite_oggi = pulisci((oggi_prima["uscite"] if oggi_prima else []) + nuovi)
    uscite_oggi.sort(key=lambda x: (x["livello"] != "forte", -x["voto"]))
    giorni.insert(0, {"data": a, "uscite": uscite_oggi})
    giorni = giorni[:14]  # tengo due settimane

    salva_tag()
    tutti_piaciuti, settimana = playlist(oggi)
    DATI.write_text(json.dumps({"aggiornato": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
                                "sezioni": SEZIONI, "giorni": giorni,
                                "nascosti": sorted({d["id"] for d in SCARTI if d.get("id")}),
                                "piaciuti": tutti_piaciuti}, ensure_ascii=False), encoding="utf-8")
    print(f"Fatto: {len(nuovi)} nuove uscite salvate.")
    notifica(nuovi, os.environ.get("PAGINA_URL", ""))
    notifica_playlist(settimana, os.environ.get("PAGINA_URL", ""))


if __name__ == "__main__":
    main()
