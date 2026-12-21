// Riceve i voti ♥ / ✕ dalla pagina RADAR e li conserva (Cloudflare Worker + database D1, gratis).
// POST /  = salva un voto     GET /  = tutti i voti, uno per riga (li legge raccogli_voti.py)
const PAGINA = "https://xalex-29.github.io";
const CORS = { "Access-Control-Allow-Origin": PAGINA, "Vary": "Origin" };
const risposta = (testo, status = 200) => new Response(testo, { status, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, { headers: { ...CORS, "Access-Control-Allow-Methods": "GET, POST", "Access-Control-Allow-Headers": "Content-Type" } });
    if (req.method === "GET") {
      const { results } = await env.DB.prepare("SELECT id, time, message FROM voti ORDER BY time, rowid").all();
      return risposta(results.map(r => JSON.stringify({ event: "message", ...r })).join("\n"));
    }
    if (req.method !== "POST") return risposta('{"errore":"metodo"}', 405);
    if (req.headers.get("Origin") !== PAGINA) return risposta('{"errore":"origine"}', 403);
    const testo = await req.text();
    if (testo.length > 3000) return risposta('{"errore":"troppo lungo"}', 413);
    let d;
    try { d = JSON.parse(testo); } catch { return risposta('{"errore":"json"}', 400); }
    if (!d || !["si", "no", "annulla"].includes(d.azione) || typeof d.id !== "string") return risposta('{"errore":"voto"}', 400);
    const ora = Math.floor(Date.now() / 1000);
    const { n } = await env.DB.prepare("SELECT COUNT(*) AS n FROM voti WHERE time > ?").bind(ora - 86400).first();
    if (n >= 1000) return risposta('{"errore":"troppi voti oggi"}', 429);
    await env.DB.prepare("INSERT INTO voti (id, time, message) VALUES (?, ?, ?)").bind(crypto.randomUUID(), ora, testo).run();
    return risposta('{"ok":true}');
  }
};
