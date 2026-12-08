"""Lit les calendriers FFvolley et Accrootournois, puis écrit site/index.html."""
import csv, datetime as dt, html, io, json, pathlib, re, sys, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

FFVB = "https://www.ffvbbeach.org/ffvbapp/resu/vbspo_calendrier_export.php"
TOURNOIS = "https://accrootournois.fr/api/v1/tournaments/search"
JOURS = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()
MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()

def post(url, data, type_):
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": type_, "User-Agent": "agenda-volley-entre-amis"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def lire_matchs(texte, equipe):
    """Renvoie {date: description} pour une équipe, depuis l'export CSV."""
    lignes = csv.DictReader(io.StringIO(texte), delimiter=";", quoting=csv.QUOTE_NONE)
    matchs, trouve = {}, False
    for l in lignes:
        dom, ext = (l.get("EQA_nom") or "").strip(), (l.get("EQB_nom") or "").strip()
        if equipe not in (dom, ext):
            continue
        trouve = True
        try:
            jour = dt.date.fromisoformat(l["Date"])
        except ValueError:      # exempt ou date non fixée (0000-00-00)
            continue
        matchs[jour] = f"match {l['Heure']} ({'domicile' if dom == equipe else 'extérieur'})"
    if not trouve:
        raise RuntimeError(f"Équipe introuvable : {equipe} (vérifier config.json)")
    return matchs

def telecharger_matchs(saison, j):
    data = urllib.parse.urlencode({
        "cal_saison": saison, "cal_codent": j["entite"], "cal_codpoule": j["poule"],
        "cal_coddiv": "", "cal_codtour": "", "typ_edition": "E", "type": "RES",
        "rech_equipe": ""}).encode()
    brut = post(FFVB, data, "application/x-www-form-urlencoded")
    return lire_matchs(brut.decode("cp1252"), j["equipe"])

def telecharger_tournois(aujourdhui):
    tous = []
    for page in range(20):
        corps = {"ids": [], "startDate": aujourdhui.isoformat(), "endDate": None, "regions": [],
                 "levelFrom": "OUT_OF_COMPETITION", "levelTo": "LEGEND",
                 "grounds": ["INDOOR", "GREEN", "BEACH", "WATER", "SNOW"],
                 "page": page, "size": 100}
        lot = json.loads(post(TOURNOIS, json.dumps(corps).encode(), "application/json"))
        tous += lot
        if len(lot) < 100:
            break
    return tous

def periodes(liste):
    """["2027-02-13", "2027-02-20/2027-02-28"] -> ensemble de dates."""
    jours = set()
    for p in liste:
        debut, _, fin = p.partition("/")
        d, f = dt.date.fromisoformat(debut), dt.date.fromisoformat(fin or debut)
        while d <= f:
            jours.add(d)
            d += dt.timedelta(1)
    return jours

def jours_du_tournoi(t):
    d = dt.date.fromisoformat(t["startDate"])
    f = dt.date.fromisoformat(t.get("endDate") or t["startDate"])
    return [d + dt.timedelta(i) for i in range(max((f - d).days, 0) + 1)]

def bilan(t, joueurs, agendas):
    """Qui est libre pour ce tournoi, et qui faut-il encore trouver."""
    libres = [j for j in joueurs
              if not any(d in agendas[j["prenom"]] for d in jours_du_tournoi(t))]
    taille = t.get("nbOfMember") or 0
    filles = sum(j["genre"] == "F" for j in libres)
    manque_f = max((t.get("minFemaleInTeam") or 0) - filles, 0)
    manque_g = max((t.get("minMaleInTeam") or 0) - (len(libres) - filles), 0)
    manque = max(taille - len(libres), manque_f + manque_g)
    texte = "Équipe complète" if manque == 0 else f"Il manque {manque} joueur(s)"
    details = [f"{n} {nom}" for n, nom in ((manque_f, "fille(s)"), (manque_g, "garçon(s)")) if n]
    if details:
        texte += " dont " + " et ".join(details)
    return libres, texte

def lien(t):
    m = re.search(r"https?://[^\s\"'<>]+", t.get("detail") or "")
    return m.group(0).rstrip(".,)") if m else "https://accrootournois.fr/"

def nom_jour(d):
    return f"{JOURS[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]} {d.year}"

def page(joueurs, agendas, tournois, maintenant):
    e = html.escape
    aujourdhui = maintenant.date()
    parjour = {}
    for t in tournois:
        parjour.setdefault(dt.date.fromisoformat(t["startDate"]), []).append(t)
    jours = {d for a in agendas.values() for d in a} | set(parjour)
    jours |= {aujourdhui + dt.timedelta(i) for i in range(120)
              if (aujourdhui + dt.timedelta(i)).weekday() >= 5}
    blocs = []
    for d in sorted(x for x in jours if x >= aujourdhui):
        puces = "".join(
            f'<span class="{"no" if d in agendas[j["prenom"]] else "ok"}">'
            f'{e(j["prenom"])} : {e(agendas[j["prenom"]].get(d, "libre"))}</span>' for j in joueurs)
        cartes, meilleur = "", 0
        for t in sorted(parjour.get(d, []), key=lambda t: t.get("startTime") or ""):
            libres, texte = bilan(t, joueurs, agendas)
            meilleur = max(meilleur, len(libres))
            lieu = (t.get("mainLocale") or {}).get("address") or ""
            noms = ", ".join(j["prenom"] for j in libres) or "personne"
            cartes += (f'<li><a href="{e(lien(t))}" rel="noopener noreferrer">{e(t["name"])}</a>'
                       f'<small>{e((t.get("startTime") or "")[:5])} · {t.get("nbOfMember") or "?"}x'
                       f'{t.get("nbOfMember") or "?"} · {e(lieu)}</small>'
                       f'<small>Libres : {e(noms)}. {e(texte)}.</small></li>')
        blocs.append(f'<section data-t="{int(bool(cartes))}" data-n="{meilleur}"><h2>{nom_jour(d)}</h2>'
                     f'<div>{puces}</div>{"<ul>" + cartes + "</ul>" if cartes else ""}</section>')
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Agenda tournois volley</title><style>
:root{{color-scheme:light dark}}body{{max-width:680px;margin:auto;padding:16px;font:15px/1.5 system-ui,sans-serif}}
section{{border:1px solid #8886;border-radius:10px;padding:12px;margin:8px 0}}h2{{font-size:16px;margin:0 0 6px}}
span{{display:inline-block;border-radius:6px;padding:2px 8px;margin:0 6px 4px 0;font-size:13px}}
.ok{{background:#2a9d5c33}}.no{{background:#d9532b33}}ul{{padding-left:18px}}small{{display:block;opacity:.75}}
</style></head><body><h1>Agenda tournois volley</h1>
<p>Mis à jour le {maintenant:%d/%m/%Y à %H:%M}.</p>
<label><input type="checkbox" id="t" checked> Jours avec tournoi</label>
<label>Joueurs libres minimum <select id="n"><option>0</option>{"".join(f"<option>{i}</option>" for i in range(1, len(joueurs) + 1))}</select></label>
{"".join(blocs)}
<script>const t=document.getElementById('t'),n=document.getElementById('n');
function f(){{document.querySelectorAll('section').forEach(s=>s.hidden=(t.checked&&s.dataset.t!='1')||(+n.value>0&&+s.dataset.n<+n.value))}}
t.onchange=n.onchange=f;f()</script></body></html>"""

def main():
    cfg = json.loads(pathlib.Path("config.json").read_text(encoding="utf-8"))
    maintenant = dt.datetime.now(ZoneInfo("Europe/Paris"))
    agendas = {}
    for j in cfg["joueurs"]:
        a = telecharger_matchs(cfg["saison"], j)
        for d in periodes(cfg.get("indisponibilites", {}).get(j["prenom"], [])):
            a.setdefault(d, "indisponible")
        agendas[j["prenom"]] = a
    tournois = telecharger_tournois(maintenant.date())
    # En cas d'erreur ci-dessus, le script s'arrête et l'ancienne page reste en ligne.
    pathlib.Path("site").mkdir(exist_ok=True)
    pathlib.Path("site/index.html").write_text(
        page(cfg["joueurs"], agendas, tournois, maintenant), encoding="utf-8")
    print(f"OK : {len(tournois)} tournois, {len(agendas)} joueurs")

if __name__ == "__main__":
    sys.exit(main())
