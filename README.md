# RADAR — uscite musicali del giorno

Ogni mattina presto (GitHub può ritardare di ore; notifica mai prima delle 7) gira `radar.py`, che:
1. controlla le uscite nuove di ~3.000 artisti su Deezer (tuoi preferiti + simili + "scoperte");
2. cerca uscite di nicchia su MusicBrainz (ultimi 7 giorni, filtrate per i generi dell'artista);
3. dà un voto (fan dell'artista + ascolti del brano) e divide in **Pezzi forti** / **Chicche di nicchia**;
4. salva tutto in `docs/data.json` e manda una notifica al telefono (app ntfy).

La pagina `docs/index.html` è l'app: si apre dal telefono e dal Mac.

## Voti ✕ / ♥
- Nella pagina: ♡ = mi piace, ✕ = non mi piace. I voti vanno al servizio su Cloudflare (`servizio_voti/`, indirizzo in `docs/config.json`).
- `raccogli_voti.py` li salva in `cache/voti.json` (GitHub lo lancia ogni 3 ore, `.github/workflows/voti.yml`).
- Il radar: blocca gli artisti con ✕, segue quelli con ♥, alza/abbassa il voto ai loro "fratelli", generi e tag.
- ♥ Playlist nella pagina: lista da copiare su TuneMyMusic. Notifica ogni domenica.

## Generi
Il genere scritto sopra ogni uscita lo decide `generi.py`: catalogo Apple col codice a barre del disco, poi Deezer; i tag MusicBrainz lo precisano.
Decide anche la sezione. Per rifare i generi di tutte le uscite in pagina: `python3 generi.py`.
I generi veri degli artisti vengono da MusicBrainz (gratis, senza chiave), salvati in `cache/tag_artisti.json`.
Last.fm NON si usa: ora vuole l'abbonamento Pro.

## Pop scuro
Sezione aggiunta il 30/12/2026 (Billie Eilish, The Weeknd, NF, David Kushner, Ethel Cain...). Gli artisti sono scritti a mano in `POP_SCURO` (`prepara_semi.py`),
perché Spotify spesso non ne scrive il genere. Un simile entra solo se è simile ad almeno 2 di loro; `POP_NO` in `radar.py` esclude il pop da classifica.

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
