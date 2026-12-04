"""Crea seeds.json: gli artisti di partenza per ogni sezione.
Si lancia solo sul Mac, quando cambiano i brani preferiti:
    python3 prepara_semi.py
"""
import csv, json, pathlib, re

QUI = pathlib.Path(__file__).parent
PLAYLIST = pathlib.Path.home() / "Documents/Progetti/spotify_playlists"

SEZIONI = {
    "trap_it": ["trap italiana", "rap italiano", "drill italiana"],
    "rap_scuro": ["indie tedesco", "indie pop tedesco", "trap metal", "horrorcore", "emo rap", "cloud rap", "rap metal", "witch house", "phonk"],
    "hyperpop": ["hyperpop", "glitch", "digicore", "stutter house", "hypertechno", "art pop", "idm", "sperimentale"],
    "dark_club": ["darkwave", "cold wave", "ebm", "industrial", "post-punk", "deathrock", "rock gotico", "synthpop",
                  "techno", "hard techno", "hardcore techno", "gabber", "frenchcore", "tekno", "acid techno",
                  "hip hop tedesco", "hardstyle"],
    # Generi che di solito NON ti piacciono, ma di cui hai salvato qualche artista
    "eccezioni": ["metalcore", "metal", "nu metal", "rap metal", "metal alternativo", "rock", "emo",
                  "screamo", "pop punk", "punk", "garage rock", "indie", "rock alternativo", "post-hardcore"],
}
# Artisti senza genere su Spotify, messi a mano
A_MANO = {"Jutes": "eccezioni"}
# playlist già fatte insieme -> sezione
FILE_PLAYLIST = {
    "04_sangue_freddo.txt": "rap_scuro", "10_lama.txt": "rap_scuro",
    "05_notte_nera_v2.txt": "dark_club", "08_ferro.txt": "dark_club",
    "09_martello.txt": "dark_club", "11_unendlich.txt": "dark_club",
    "06_cortocircuito_v2.txt": "hyperpop",
}

semi = {k: set() for k in SEZIONI}
for r in csv.DictReader(open(PLAYLIST / "Liked_Songs.csv", encoding="utf-8-sig")):
    generi = {g.strip() for g in r["Genres"].split(",")}
    for artista in [a.strip() for a in r["Artist Name(s)"].split(";")][:3]:
        if artista in A_MANO:
            semi[A_MANO[artista]].add(artista)
            continue
        for sez, chiavi in SEZIONI.items():
            if generi & set(chiavi):
                semi[sez].add(artista)
                break
for nome, sez in FILE_PLAYLIST.items():
    f = PLAYLIST / nome
    if f.exists():
        for riga in f.read_text(encoding="utf-8").splitlines():
            if " - " in riga:
                semi[sez].add(re.split(r"\s+(feat\.|ft\.|&|,)\s+", riga.split(" - ")[0])[0].strip())

out = {k: sorted(v, key=str.lower) for k, v in semi.items()}
(QUI / "seeds.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print({k: len(v) for k, v in out.items()})
