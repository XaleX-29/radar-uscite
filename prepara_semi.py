"""Crea seeds.json: gli artisti di partenza per ogni sezione.
Si lancia solo sul Mac, quando cambiano i brani preferiti:
    python3 prepara_semi.py
"""
import csv, json, pathlib, re, time, urllib.request

QUI = pathlib.Path(__file__).parent
PLAYLIST = pathlib.Path.home() / "Documents/Progetti/spotify_playlists"

SEZIONI = {
    "trap_it": ["trap italiana", "rap italiano", "drill italiana"],
    "rap_scuro": ["indie tedesco", "indie pop tedesco", "trap metal", "horrorcore", "emo rap", "cloud rap", "rap metal", "witch house", "phonk"],
    "hyperpop": ["hyperpop", "glitch", "digicore", "stutter house", "hypertechno", "art pop", "idm", "sperimentale"],
    "dark_club": ["darkwave", "cold wave", "ebm", "industrial", "post-punk", "deathrock", "rock gotico", "synthpop",
                  "techno", "hard techno", "hardcore techno", "gabber", "frenchcore", "tekno", "acid techno",
                  "hip hop tedesco", "hardstyle"],
    "pop_scuro": ["dark r&b", "southern gothic"],
    # Generi che di solito NON ti piacciono, ma di cui hai salvato qualche artista
    "eccezioni": ["metalcore", "metal", "nu metal", "rap metal", "metal alternativo", "rock", "emo",
                  "screamo", "pop punk", "punk", "garage rock", "indie", "rock alternativo", "post-hardcore"],
}
# Pop scuro: Spotify quasi mai scrive il genere di questi artisti, quindi la lista è a mano
POP_SCURO = """Billie Eilish, The Weeknd, NF, David Kushner, Ethel Cain,
The Neighbourhood, Lorde, Shaya Zamora, SYML, Labrinth, Two Feet, Lana Del Rey, Cigarettes After Sex, Artemas,
RAIGN, Ruelle, Tommee Profitt, EDEN, Erin LeCount, 44phantom, Austin George, Cleffy, Sevdaliza, 070 Shake, The xx, Phantogram, Sam Tinnesz,
Fleurie, Bohnes, sombr, Tom Odell, Woodkid, Hozier, Matt Maeson, Gigi Perez, Chance Peña, Temper City, Elley Duhé,
Neoni, Lykke Li, Ursine Vulpine, Jaymes Young, Isak Danielson, Mikky Ekko, Yuston XIII, Halsey"""
# Artisti senza genere su Spotify, messi a mano
A_MANO = {"Jutes": "eccezioni", "Clamö": "trap_it", **{a.strip(): "pop_scuro" for a in POP_SCURO.split(",")}}
# playlist già fatte insieme -> sezione
FILE_PLAYLIST = {
    "04_sangue_freddo.txt": "rap_scuro", "10_lama.txt": "rap_scuro",
    "05_notte_nera_v2.txt": "dark_club", "08_ferro.txt": "dark_club",
    "09_martello.txt": "dark_club", "11_unendlich.txt": "dark_club",
    "06_cortocircuito_v2.txt": "hyperpop",
}

def norm(x):
    return re.sub(r"[^a-z0-9]", "", x.lower())


_cache = {}
def artisti_da_isrc(isrc):
    """Dal codice ISRC della canzone, Deezer dà gli artisti ESATTI: {nome normalizzato: id}."""
    if not isrc or isrc in _cache:
        return _cache.get(isrc, {})
    time.sleep(0.13)
    try:
        req = urllib.request.Request(f"https://api.deezer.com/track/isrc:{isrc}",
                                     headers={"User-Agent": "RadarUscite/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception:
        d = {}
    trovati = {}
    for c in (d.get("contributors") or []) + ([d["artist"]] if d.get("artist") else []):
        trovati[norm(c["name"])] = c["id"]
    _cache[isrc] = trovati
    return trovati


semi = {k: {} for k in SEZIONI}  # sezione -> {nome: id Deezer o None}
for r in csv.DictReader(open(PLAYLIST / "Liked_Songs.csv", encoding="utf-8-sig")):
    generi = {g.strip() for g in r["Genres"].split(",")}
    esatti = artisti_da_isrc(r.get("ISRC", ""))
    for artista in [a.strip() for a in r["Artist Name(s)"].split(";")][:3]:
        sez = A_MANO.get(artista) or next((k for k, chiavi in SEZIONI.items() if generi & set(chiavi)), None)
        if sez:
            idd = esatti.get(norm(artista))
            if idd or artista not in semi[sez]:
                semi[sez][artista] = idd
for nome, sez in FILE_PLAYLIST.items():
    f = PLAYLIST / nome
    if f.exists():
        for riga in f.read_text(encoding="utf-8").splitlines():
            if " - " in riga:
                nome = re.split(r"\s+(feat\.|ft\.|&|,)\s+", riga.split(" - ")[0])[0].strip()
                semi[sez].setdefault(nome, None)

# formato: {sezione: [[nome, id_deezer_o_null], ...]}
out = {k: sorted(([n, i] for n, i in v.items()), key=lambda x: x[0].lower()) for k, v in semi.items()}
(QUI / "seeds.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print({k: len(v) for k, v in out.items()})
print("con id esatto:", sum(1 for v in out.values() for _, i in v if i), "su", sum(len(v) for v in out.values()))
