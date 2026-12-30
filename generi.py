"""Genere VERO di ogni uscita (non quello dell'artista simile da cui il radar è partito).

1. Catalogo Apple (gratis, senza chiave), cercato col codice a barre (UPC): è il disco esatto.
2. Se manca, i generi che Deezer dà a quel disco.
3. I tag MusicBrainz servono solo a precisare ("Elettronica" -> "Darkwave") e solo se sono
   compatibili col genere trovato: cercati per nome possono essere di un omonimo.
Poi decide la sezione: se il genere non torna con la sezione, l'uscita va in "Scoperte e altro".

Uso a mano, per rifare i generi di tutto docs/data.json:  python3 generi.py
"""
import json, pathlib, re, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "RadarUscite/1.0 (progetto personale, uso non commerciale)"

# nome Apple (minuscolo) -> (famiglia, etichetta)
APPLE = {
    "hip-hop/rap": ("rap", "Rap"), "hip-hop": ("rap", "Rap"), "rap": ("rap", "Rap"),
    "rap underground": ("rap", "Rap"), "alternativa - rap": ("rap", "Rap alternativo"),
    "gangsta rap": ("rap", "Rap"), "hardcore rap": ("rap", "Rap"), "dirty south": ("rap", "Rap"),
    "elettronica": ("el", "Elettronica"), "electronica": ("el", "Elettronica"), "dance": ("el", "Dance"),
    "techno": ("el", "Techno"), "house": ("el", "House"), "trance": ("el", "Trance"),
    "hardcore": ("el", "Hardcore"), "industrial": ("el", "Industrial"), "ambient": ("el", "Ambient"),
    "dubstep": ("el", "Dubstep"), "garage": ("el", "Garage"), "breakbeat": ("el", "Breakbeat"),
    "jungle/drum'n'bass": ("el", "Drum and bass"), "idm/sperimentale": ("el", "Sperimentale"),
    "pop": ("pop", "Pop"), "r&b/soul": ("pop", "R&B"), "r&b contemporaneo": ("pop", "R&B"),
    "alternativa": ("alt", "Alternativa"), "indie rock": ("alt", "Indie"), "indie pop": ("alt", "Indie"),
    "gothic rock": ("alt", "Gothic"), "new wave": ("alt", "New wave"),
    "rock": ("rock", "Rock"), "hard rock": ("rock", "Hard rock"), "punk": ("rock", "Punk"),
    "metal": ("rock", "Metal"), "death metal/black metal": ("rock", "Metal"),
}
DEEZER = {
    "Rap/Hip Hop": ("rap", "Rap"), "Trance": ("el", "Trance"), "Electro": ("el", "Elettronica"),
    "Dance": ("el", "Dance"), "Metal": ("rock", "Metal"), "Rock": ("rock", "Rock"),
    "Alternative": ("alt", "Alternativa"), "Pop": ("pop", "Pop"), "R&B": ("pop", "R&B"),
}
# tag MusicBrainz -> (famiglia, etichetta)
TAG = {
    **{t: ("rap", e) for t, e in {
        "trap metal": "Trap metal", "horrorcore": "Horrorcore", "cloud rap": "Cloud rap", "drill": "Drill",
        "uk drill": "Drill", "phonk": "Phonk", "rage": "Rage", "emo rap": "Emo rap", "memphis rap": "Memphis rap",
        "pluggnb": "Pluggnb", "trap": "Trap", "experimental hip hop": "Rap sperimentale"}.items()},
    **{t: ("el", e) for t, e in {
        "techno": "Techno", "minimal techno": "Techno", "industrial techno": "Industrial techno",
        "hard techno": "Hard techno", "schranz": "Hard techno", "hardgroove techno": "Techno",
        "hardgroove": "Techno", "hardcore techno": "Hardcore", "gabber": "Hardcore", "hardtekk": "Hardtekk",
        "hardstyle": "Hardstyle", "hard trance": "Hard trance", "trance": "Trance", "house": "House",
        "tech house": "House", "drum and bass": "Drum and bass", "breakcore": "Breakcore", "dubstep": "Dubstep",
        "ebm": "EBM", "aggrotech": "EBM", "dark electro": "EBM", "industrial": "Industrial",
        "darkwave": "Darkwave", "dark wave": "Darkwave", "coldwave": "Coldwave", "cold wave": "Coldwave",
        "minimal wave": "Coldwave", "witch house": "Witch house", "electroclash": "Electroclash",
        "brazilian phonk": "Phonk", "ambient": "Ambient"}.items()},
    **{t: ("pop", e) for t, e in {"hyperpop": "Hyperpop", "digicore": "Hyperpop", "glitchcore": "Hyperpop",
                                  "synthpop": "Synthpop", "synth-pop": "Synthpop"}.items()},
    "dark pop": ("pop", "Dark pop"), "alternative r&b": ("pop", "R&B alternativo"),
    "slowcore": ("alt", "Slowcore"), "dream pop": ("alt", "Dream pop"),
    "post-punk": ("alt", "Post-punk"), "gothic rock": ("alt", "Gothic"), "gothic": ("alt", "Gothic"),
}
GENERICHE = {"Rap", "Elettronica", "Dance", "Pop", "Alternativa"}
# quali famiglie di tag possono precisare una famiglia (rap non può diventare house, ecc.)
COMPATIBILI = {"rap": {"rap"}, "el": {"el", "pop"}, "pop": {"pop"}, "alt": {"alt", "el", "pop"}, "rock": set()}
DARK = {"Techno", "Industrial techno", "Hard techno", "Hardcore", "Hardtekk", "Hardstyle", "Hard trance", "EBM",
        "Industrial", "Darkwave", "Coldwave", "Post-punk", "Gothic", "New wave"}
HYPER = {"Hyperpop", "Breakcore", "Electroclash"}
# generi Apple che non vuoi (come GENERI_NO in radar.py)
VIETATI = {"jazz", "country", "classica", "musica classica", "latina", "musica latina", "musica per bambini",
           "bambini", "reggae", "blues", "folk", "musica natalizia", "natale", "bollywood", "musica indiana",
           "indiana", "indian pop", "punjabi", "cristiana e gospel", "colonne sonore", "reggaeton", "salsa"}
# Artisti di partenza davvero hyperpop/glitch: gli altri della sezione fanno techno, house o art pop
NUCLEO_HYPER = {"100gecs", "arca", "ascendantvierge", "bassvictim", "charlixcx", "djdave", "dorianelectra", "frostchildren",
                "iglooghost", "kukii", "kuka", "ninajirachi", "okgiorgio", "oklou", "poltergst", "rinasawayama",
                "segabodega", "shygirl", "slayyyter", "sophie", "staarz", "gupi", "gfoty", "eartheater", "ravennagolden", "suburban", "underscores", "wallfacer", "yeule"}
ITALIANO = re.compile(r"\b(il|lo|gli|della|dello|delle|degli|nel|nella|che|non|è|sono|per|con|una|senza|più|perché|mia|mio)\b", re.I)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _titolo(s):
    s = re.sub(r"\s+-\s+(single|ep)$", "", (s or "").lower())
    return re.sub(r"\W", "", s)


def _apple(dischi):
    """dischi: [(id, upc, artista, titolo)] -> {id: genere Apple}. 20 codici per richiesta."""
    out = {}
    for i in range(0, len(dischi), 20):
        gruppo = dischi[i:i + 20]
        url = "https://itunes.apple.com/lookup?" + urllib.parse.urlencode(
            {"upc": ",".join(d[1] for d in gruppo), "country": "it", "entity": "album"}, safe=",")
        ris = None
        for tentativo in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=20) as r:
                    ris = json.loads(r.read().decode("utf-8")).get("results", [])
                break
            except Exception:
                time.sleep(5 * (tentativo + 1))
        for idd, _, artista, titolo in gruppo:
            t, a = _titolo(titolo), re.sub(r"\W", "", artista.lower())
            for x in ris or []:
                xt, xa = _titolo(x.get("collectionName")), re.sub(r"\W", "", x.get("artistName", "").lower())
                stesso_t = bool(t and xt) and (t.startswith(xt) or xt.startswith(t))
                stesso_a = bool(a and xa) and (a in xa or xa in a)
                if stesso_t and (stesso_a or t == xt):
                    out[idd] = x.get("primaryGenreName", "")
                    break
        time.sleep(2)  # Apple accetta circa 20 richieste al minuto
    return out


def etichetta(apple, deezer, tags):
    """-> (famiglia, etichetta) oppure (None, "") se nessuno lo sa."""
    base = APPLE.get((apple or "").lower()) or next((DEEZER[g] for g in deezer if g in DEEZER), None)
    dai_tag = [TAG[t] for t in tags if t in TAG]
    if not base:
        return dai_tag[0] if dai_tag else (None, "")
    if base[1] in GENERICHE:
        for fam, nome in dai_tag:
            if fam in COMPATIBILI[base[0]]:
                return (base[0], nome)
    return base


def sezione(u, fam, nome, italiano, nucleo):
    origine, pref = u["origine"], u.get("preferito")
    if origine == "scoperte":
        return "scoperte"
    # Pop scuro: i tuoi restano qui anche se il disco è segnato rap (NF) o R&B (The Weeknd)
    if origine == "pop_scuro" and (pref or fam in ("pop", "alt") or nome == "Elettronica"):
        return "pop_scuro"
    if fam is None:
        return origine if pref else "scoperte"
    if nome in DARK:
        return "dark_club"
    if nome in HYPER:
        return "hyperpop"
    if fam == "rap":
        return "trap_it" if italiano else "rap_scuro"
    if fam == "rock":
        return "eccezioni" if pref or origine == "eccezioni" else "scoperte"
    if origine == "eccezioni":
        return origine
    if nucleo and nome not in {"House", "Trance", "Ambient", "Drum and bass"}:
        return "hyperpop"
    if origine == "dark_club" and nome in {"Elettronica", "Synthpop", "Witch house"}:
        return "dark_club"
    return "scoperte"


def assegna(uscite, dz):
    """Aggiunge "genere_nome" e corregge "sez". Toglie i generi vietati. -> uscite rimaste"""
    def album(u):
        return dz("album/" + u["id"][2:]) or {}
    with ThreadPoolExecutor(8) as ex:
        dischi = list(ex.map(album, uscite))
    apple = _apple([(u["id"], str(a["upc"]), u["artista"], u["titolo"]) for u, a in zip(uscite, dischi) if a.get("upc")])
    out, contati = [], 0
    for u, a in zip(uscite, dischi):
        u.setdefault("origine", u["sez"])
        g_apple = apple.get(u["id"], "")
        g_deezer = [g["name"] for g in (a.get("genres") or {}).get("data", [])]
        fam, nome = etichetta(g_apple, g_deezer, u.get("tags", []))
        # tolgo solo se anche Deezer non lo dà come rap o elettronica (Apple a volte sbaglia)
        if g_apple.lower() in VIETATI and not u.get("preferito") and fam not in ("rap", "el") \
                and not (g_apple.lower() == "folk" and u["origine"] == "pop_scuro"):
            continue
        italiano = False
        if fam == "rap" and u["origine"] == "trap_it":
            italiano = bool(u.get("preferito") or ITALIANO.search(u["titolo"]) or
                            any("ital" in t for t in u.get("tags", [])))
            if not italiano and u.get("traccia"):  # il codice ISRC comincia col paese
                italiano = (dz(f"track/{u['traccia']['id']}") or {}).get("isrc", "").startswith("IT")
        nucleo = norm(u["artista"]) in NUCLEO_HYPER  # essere "simile a" non basta: portava dentro Ariana Grande
        u["genere_nome"] = nome
        u["sez"] = sezione(u, fam, nome, italiano, nucleo)
        contati += bool(g_apple)
        out.append(u)
    print(f"  generi: {contati} da Apple su {len(uscite)}, {sum(not u['genere_nome'] for u in out)} senza genere, "
          f"{len(uscite) - len(out)} tolte")
    return out


if __name__ == "__main__":
    import radar
    d = json.loads(radar.DATI.read_text(encoding="utf-8"))
    rimaste = {u["id"]: u for u in assegna([u for g in d["giorni"] for u in g["uscite"]], radar.dz)}
    for g in d["giorni"]:
        g["uscite"] = [rimaste[u["id"]] for u in g["uscite"] if u["id"] in rimaste]
    d["sezioni"] = radar.SEZIONI
    radar.DATI.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
