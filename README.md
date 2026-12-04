# RADAR — uscite musicali del giorno

Ogni mattina (06:30) GitHub fa girare `radar.py`, che:
1. controlla le uscite nuove di ~3.000 artisti su Deezer (tuoi preferiti + simili + "scoperte");
2. cerca uscite di nicchia per genere su MusicBrainz;
3. dà un voto (fan dell'artista + ascolti del brano) e divide in **Pezzi forti** / **Chicche di nicchia**;
4. salva tutto in `docs/data.json` e manda una notifica al telefono (app ntfy).

La pagina `docs/index.html` è l'app: si apre dal telefono e dal Mac.

## File
- `radar.py` — il programma che cerca le uscite.
- `prepara_semi.py` — rifà `seeds.json` (artisti di partenza) dai Liked Songs. Lancialo se aggiorni `Liked_Songs.csv`.
- `seeds.json` — artisti di partenza per sezione.
- `cache/pool.json` — tutti gli artisti controllati (si rifà da solo ogni 7 giorni).
- `.github/workflows/radar.yml` — l'orario automatico.

## Cose da sapere
- Reddit e Bandcamp bloccano i programmi automatici: non ci sono.
- Spotify Web API bloccata (niente Premium): il tasto Spotify apre la ricerca del pezzo.
- Per cambiare generi/esclusioni: `SEZIONI`, `VIETATI`, `TAG_MB` in `radar.py`.
