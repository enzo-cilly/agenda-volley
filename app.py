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

def mixite(t):
    """« mixte » si au moins une fille est exigée par équipe, sinon « libre »."""
    return "mixte" if (t.get("minFemaleInTeam") or 0) >= 1 else "libre"

STYLE = """
:root{color-scheme:light dark;--fond:#eef2f8;--carte:#fff;--texte:#1b2333;--doux:#5d6779;--bord:#dfe5ef;
--accent:#2563eb;--ok-fond:#dcf5e6;--ok-texte:#146c3a;--no-fond:#8f1d1d;--no-texte:#fff;
--plein:#146c3a;--manque:#b45309;--ombre:0 1px 2px #0f172a0d,0 4px 14px #0f172a0f}
@media (prefers-color-scheme:dark){:root{--fond:#0d1320;--carte:#161e2e;--texte:#e6ebf4;--doux:#94a0b4;
--bord:#263147;--accent:#60a5fa;--ok-fond:#123524;--ok-texte:#7ee2a8;--no-fond:#7f1d1d;--no-texte:#fde8e8;
--plein:#4ade80;--manque:#fbbf24;--ombre:none}}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--fond);color:var(--texte);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
header{background:linear-gradient(135deg,#1e3a8a,#2563eb 55%,#0ea5e9);color:#fff;padding:28px 16px 56px}
header div,main{max-width:720px;margin:auto}
h1{margin:0;font-size:26px;letter-spacing:-.02em}header p{margin:4px 0 0;opacity:.85;font-size:14px}
main{padding:0 12px 40px;margin-top:-36px}
.filtres{position:sticky;top:8px;z-index:1;display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;
background:var(--carte);border:1px solid var(--bord);border-radius:14px;padding:10px 14px;box-shadow:var(--ombre);font-size:14px}
.filtres label{display:flex;align-items:center;gap:6px;cursor:pointer}
.filtres input{accent-color:var(--accent);width:16px;height:16px}
.qui{display:flex;flex-wrap:wrap;align-items:center;gap:6px;flex-basis:100%}
.qui label{border:1px solid var(--bord);border-radius:99px;padding:2px 10px 2px 6px;font-size:13px}
.qui label:has(input:checked){background:var(--ok-fond);color:var(--ok-texte);border-color:transparent;font-weight:600}
.filtres select{font:inherit;padding:3px 8px;border-radius:8px;border:1px solid var(--bord);background:var(--fond);color:inherit}
section{background:var(--carte);border:1px solid var(--bord);border-radius:14px;padding:14px 16px;margin:12px 0;box-shadow:var(--ombre)}
section.tournoi{border-left:4px solid var(--accent)}
h2{font-size:16px;margin:0 0 10px;display:flex;align-items:center;gap:8px}
h2 em{font-style:normal;font-size:12px;font-weight:600;color:var(--accent);background:color-mix(in srgb,var(--accent) 12%,transparent);
padding:1px 8px;border-radius:99px}
.joueurs{display:flex;flex-wrap:wrap;gap:6px}
.joueurs span{display:inline-flex;align-items:center;gap:6px;border-radius:99px;padding:3px 11px;font-size:13px}
.joueurs span::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}
.joueurs b{font-weight:600}
.ok{background:var(--ok-fond);color:var(--ok-texte)}.no{background:var(--no-fond);color:var(--no-texte)}
ul{list-style:none;padding:0;margin:12px 0 0;display:grid;gap:8px}
li{border:1px solid var(--bord);border-radius:10px;padding:10px 12px;background:color-mix(in srgb,var(--fond) 45%,var(--carte))}
li a{color:var(--texte);font-weight:600;text-decoration:none}li a:hover{color:var(--accent);text-decoration:underline}
.meta{display:flex;flex-wrap:wrap;gap:4px 14px;margin:4px 0;font-size:13px;color:var(--doux)}
.mix{font-weight:600;color:var(--accent)}
.bilan{font-size:13px;color:var(--doux)}.bilan strong{color:var(--manque)}.bilan strong.plein{color:var(--plein)}
.vide{text-align:center;color:var(--doux);padding:24px}
"""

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
            f'<b>{e(j["prenom"])}</b> {e(agendas[j["prenom"]].get(d, "libre"))}</span>' for j in joueurs)
        cartes, meilleur = "", 0
        liste = sorted(parjour.get(d, []), key=lambda t: t.get("startTime") or "")
        for t in liste:
            libres, texte = bilan(t, joueurs, agendas)
            meilleur = max(meilleur, len(libres))
            lieu = (t.get("mainLocale") or {}).get("address") or ""
            noms = ", ".join(j["prenom"] for j in libres) or "personne"
            n = t.get("nbOfMember") or "?"
            heure = (t.get("startTime") or "")[:5]
            meta = "".join(f"<span>{x}</span>" for x in (
                f"🕘 {e(heure)}" if heure else "",
                f'🏐 {n}x{n} <span class="mix">{e(mixite(t))}</span>',
                f"📍 {e(lieu)}" if lieu else "") if x)
            classe = ' class="plein"' if texte.startswith("Équipe") else ""
            cartes += (f'<li><a href="{e(lien(t))}" rel="noopener noreferrer">{e(t["name"])}</a>'
                       f'<div class="meta">{meta}</div>'
                       f'<div class="bilan"><strong{classe}>{e(texte)}</strong> · Libres : {e(noms)}</div></li>')
        etiquette = f'<em>{len(liste)} tournoi{"s" if len(liste) > 1 else ""}</em>' if liste else ""
        blocs.append(f'<section class="{"tournoi" if cartes else ""}" data-t="{int(bool(cartes))}" data-n="{meilleur}" '
                     f'data-l="{" ".join(str(i) for i, j in enumerate(joueurs) if d not in agendas[j["prenom"]])}">'
                     f'<h2>{nom_jour(d)}{etiquette}</h2><div class="joueurs">{puces}</div>'
                     f'{"<ul>" + cartes + "</ul>" if cartes else ""}</section>')
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Agenda tournois volley</title><style>{STYLE}</style></head><body>
<header><div><h1>🏐 Agenda tournois volley</h1><p>Mis à jour le {maintenant:%d/%m/%Y à %H:%M}</p></div></header>
<main><div class="filtres">
<label><input type="checkbox" id="t" checked> Seulement les jours avec tournoi</label>
<label>Joueurs libres minimum <select id="n"><option>0</option>{"".join(f"<option>{i}</option>" for i in range(1, len(joueurs) + 1))}</select></label>
<div class="qui">Disponibles :{"".join(f'<label><input type="checkbox" value="{i}"> {e(j["prenom"])}</label>' for i, j in enumerate(joueurs))}</div>
</div>
{"".join(blocs)}
<p class="vide" id="vide" hidden>Aucun jour ne correspond aux filtres.</p></main>
<script>const t=document.getElementById('t'),n=document.getElementById('n'),v=document.getElementById('vide'),
q=[...document.querySelectorAll('.qui input')];
function f(){{const c=q.filter(x=>x.checked).map(x=>x.value);let k=0;
document.querySelectorAll('section').forEach(s=>{{const l=s.dataset.l.split(' ');
s.hidden=(t.checked&&s.dataset.t!='1')||(+n.value>0&&+s.dataset.n<+n.value)||c.some(x=>!l.includes(x));k+=!s.hidden}});v.hidden=k>0}}
t.onchange=n.onchange=f;q.forEach(x=>x.onchange=f);f()</script></body></html>"""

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
