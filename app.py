"""Lit les calendriers FFvolley et Accrootournois, puis écrit site/index.html."""
import csv, datetime as dt, html, io, json, pathlib, re, sys, time, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

FFVB = "https://www.ffvbbeach.org/ffvbapp/resu/vbspo_calendrier_export.php"
TOURNOIS = "https://accrootournois.fr/api/v1/tournaments/search"
VACANCES = "https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/fr-en-calendrier-scolaire/records"
ENTRAINEMENT = "entraînement"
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

def telecharger_vacances(zone, aujourdhui):
    """Jours de vacances scolaires de la zone (ex. "Zone C"), d'après le calendrier officiel."""
    params = urllib.parse.urlencode({
        "where": f'zones="{zone}" and end_date>="{aujourdhui.isoformat()}"', "limit": 100})
    req = urllib.request.Request(f"{VACANCES}?{params}", headers={"User-Agent": "agenda-volley-entre-amis"})
    for essai in range(3):    # le site coupe parfois la connexion : on réessaie
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                lignes = json.loads(r.read())["results"]
            break
        except OSError:
            if essai == 2:
                raise
            time.sleep(5)
    paris = ZoneInfo("Europe/Paris")
    jours = set()
    for l in lignes:
        # Dates en UTC : minuit heure de Paris. La fin est le jour de la reprise.
        debut = dt.datetime.fromisoformat(l["start_date"]).astimezone(paris).date()
        fin = dt.datetime.fromisoformat(l["end_date"]).astimezone(paris).date()
        if fin <= debut:
            if not l["description"].startswith("Début"):
                continue    # pont d'un jour : pas des vacances
            fin = debut + dt.timedelta(62)    # début des vacances d'été, sans date de fin
        while debut < fin:
            jours.add(debut)
            debut += dt.timedelta(1)
    return jours

def entrainements(regles, vacances, aujourdhui):
    """{prénom: jours d'entraînement} sur un an, en dehors des vacances scolaires."""
    res = {}
    for r in regles:
        num = JOURS.index(r["jour"])
        jours = {aujourdhui + dt.timedelta(i) for i in range(366)
                 if (aujourdhui + dt.timedelta(i)).weekday() == num}
        for p in r["prenoms"]:
            res.setdefault(p, set()).update(jours - vacances)
    return res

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
--accent:#2563eb;--ok-fond:#e3f6ea;--ok-texte:#17683a;--no-fond:#a82828;--no-texte:#fff;
--okg-fond:#c4ead3;--okg-texte:#0e5530;--nog-fond:#7d1818;
--plein:#146c3a;--manque:#b45309;--ombre:0 1px 2px #0f172a0d,0 4px 14px #0f172a0f}
@media (prefers-color-scheme:dark){:root{--fond:#0d1320;--carte:#161e2e;--texte:#e6ebf4;--doux:#94a0b4;
--bord:#263147;--accent:#60a5fa;--ok-fond:#1f4d35;--ok-texte:#8eeab5;--no-fond:#8c2222;--no-texte:#fde8e8;
--okg-fond:#0e2a1c;--okg-texte:#6fd49b;--nog-fond:#661414;
--plein:#4ade80;--manque:#fbbf24;--ombre:none}}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--fond);color:var(--texte);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
header{background:linear-gradient(135deg,#1e3a8a,#2563eb 55%,#0ea5e9);color:#fff;padding:28px 16px 56px}
header div,main{max-width:720px;margin:auto}
h1{margin:0;font-size:26px;letter-spacing:-.02em}header p{margin:4px 0 0;opacity:.85;font-size:14px}
main{padding:0 12px 40px;margin-top:-36px}
.filtres{position:relative;z-index:1;
background:var(--carte);border:1px solid var(--bord);border-radius:14px;padding:10px 14px;box-shadow:var(--ombre);font-size:14px}
.filtres summary{cursor:pointer;font-weight:600;list-style:none;display:flex;align-items:center;gap:8px}
.filtres summary b{white-space:nowrap}
/* Bouton bien visible pour replier / afficher les filtres */
.bascule{flex:none;margin-left:auto;padding:4px 12px;border-radius:99px;font-size:13px;font-weight:600;
background:#2563eb;color:#fff;box-shadow:var(--ombre)}
.bascule::after{content:"Afficher les filtres ▾"}details[open] .bascule::after{content:"Replier ▴"}
summary:hover .bascule{filter:brightness(1.1)}
.astuce{flex-basis:100%;margin:0;font-size:12px;color:var(--doux)}
.filtres summary::-webkit-details-marker{display:none}
details[open] #resume{visibility:hidden}
.filtres summary #resume{flex:1;min-width:0;font-weight:400;font-size:12px;color:var(--doux);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.options{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;margin-top:10px}
.filtres label{display:flex;align-items:center;gap:6px;cursor:pointer}
.filtres input{accent-color:var(--accent);width:16px;height:16px}
.qui{display:flex;flex-wrap:wrap;align-items:center;gap:6px;flex-basis:100%}
.qui label{border:1px solid var(--bord);border-radius:99px;padding:2px 10px 2px 6px;font-size:13px}
.qui label:has(input:checked){background:var(--ok-fond);color:var(--ok-texte);border-color:transparent;font-weight:600}
#etat{margin:6px 0 0;font-size:12px;color:var(--doux)}#etat:empty{display:none}
.saisie .joueurs span:not([data-fixe]){cursor:pointer}
.saisie .joueurs span:not([data-fixe]):hover{outline:2px solid var(--accent);outline-offset:1px}
.joueurs span.attente{opacity:.5;cursor:progress}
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
/* Garçons un peu plus foncés que les filles */
.ok.g{background:var(--okg-fond);color:var(--okg-texte)}.no.g{background:var(--nog-fond)}
ul{list-style:none;padding:0;margin:12px 0 0;display:grid;gap:8px}
li{border:1px solid var(--bord);border-radius:10px;padding:10px 12px;background:color-mix(in srgb,var(--fond) 45%,var(--carte))}
li a{color:var(--texte);font-weight:600;text-decoration:none}li a:hover{color:var(--accent);text-decoration:underline}
.meta{display:flex;flex-wrap:wrap;gap:4px 14px;margin:4px 0;font-size:13px;color:var(--doux)}
.mix{font-weight:600;color:var(--accent)}
li.est-complet{opacity:.55}li.est-complet a{text-decoration:line-through}
.badge{display:none;margin-left:8px;font-style:normal;font-size:11px;font-weight:700;color:#fff;background:#6b7280;
padding:1px 8px;border-radius:99px;vertical-align:middle}li.est-complet .badge{display:inline-block}
.depart{flex-basis:100%;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
.depart input[type=text]{flex:1 1 220px;width:auto;height:auto;font:inherit;padding:4px 10px;border-radius:8px;
border:1px solid var(--bord);background:var(--fond);color:inherit}
.depart button{font:inherit;padding:4px 12px;border-radius:8px;border:0;background:var(--accent);color:#fff;cursor:pointer}
.trajet{font-weight:600;color:var(--texte)}.trajet a{font-weight:400;margin-left:6px;color:var(--accent)}
button.complet{float:right;margin:0 0 4px 8px;font:inherit;font-size:12px;padding:2px 10px;border-radius:99px;cursor:pointer;
border:1px solid var(--bord);background:var(--carte);color:var(--doux)}button.complet:hover{border-color:var(--accent);color:var(--accent)}
li.est-complet button.complet{opacity:1}
.bilan{font-size:13px;color:var(--doux)}.bilan strong{color:var(--manque)}.bilan strong.plein{color:var(--plein)}
.vide{text-align:center;color:var(--doux);padding:24px}
"""

SCRIPT = r"""
const D = JSON.parse(document.getElementById('donnees').textContent);
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const t = $('#t'), n = $('#n'), v = $('#vide'), etat = $('#etat'), q = $$('.qui input'), mc = $('#c'), z = $('#z');
let saisies = new Set();  // "prenom|AAAA-MM-JJ", lues dans la feuille Google
let complets = new Set(); // identifiants des tournois signalés complets

function bilan(libres, taille, minF, minG) {
  const filles = libres.filter(i => D.joueurs[i].genre == 'F').length;
  const mf = Math.max(minF - filles, 0), mg = Math.max(minG - (libres.length - filles), 0);
  const manque = Math.max(taille - libres.length, mf + mg);
  let texte = manque == 0 ? 'Équipe complète' : `Il manque ${manque} joueur(s)`;
  const det = [[mf, 'fille(s)'], [mg, 'garçon(s)']].filter(x => x[0]).map(x => x.join(' '));
  if (det.length) texte += ' dont ' + det.join(' et ');
  return texte;
}

function majAgenda() {
  $$('section').forEach(s => {
    const d = s.dataset.d;
    s.querySelectorAll('.joueurs span[data-i]').forEach(c => {
      if (c.dataset.fixe) return;
      const pris = saisies.has(D.joueurs[c.dataset.i].prenom + '|' + d);
      c.classList.toggle('no', pris);
      c.classList.toggle('ok', !pris);
      c.lastChild.textContent = pris ? ' indisponible' : ' libre';
    });
    s.dataset.l = [...s.querySelectorAll('.joueurs span.ok')].map(c => c.dataset.i).join(' ');
    s.querySelectorAll('li').forEach(li => {
      const jours = li.dataset.jours.split(' ');
      const libres = li.dataset.libres.split(' ').filter(x => x !== '').map(Number)
        .filter(i => !jours.some(j => saisies.has(D.joueurs[i].prenom + '|' + j)));
      li.dataset.nl = libres.length;
      const est = complets.has(li.dataset.id);
      li.classList.toggle('est-complet', est);
      li.querySelector('button.complet').textContent = est ? 'Plus complet ?' : 'Signaler complet';
      const texte = bilan(libres, +li.dataset.taille, +li.dataset.minf, +li.dataset.ming);
      const b = li.querySelector('.bilan strong');
      b.textContent = texte;
      b.classList.toggle('plein', texte.startsWith('Équipe'));
      li.querySelector('.bilan span').textContent = libres.map(i => D.joueurs[i].prenom).join(', ') || 'personne';
    });
  });
  filtrer();
}

function filtrer() {
  const c = q.filter(x => x.checked).map(x => x.value);
  let k = 0;
  $$('section').forEach(s => {
    const l = s.dataset.l.split(' ');
    // Tournois encore affichés ce jour-là (les complets peuvent être masqués)
    let tournois = 0, meilleur = 0;
    s.querySelectorAll('li').forEach(li => {
      li.hidden = (mc.checked && li.classList.contains('est-complet'))
        || (z.value == 'idf' && li.dataset.idf != '1');
      if (!li.hidden) { tournois++; meilleur = Math.max(meilleur, +li.dataset.nl); }
    });
    const em = s.querySelector('h2 em');
    if (em) {
      em.textContent = `${tournois} tournoi${tournois > 1 ? 's' : ''}`;
      em.hidden = !tournois;
    }
    s.hidden = (t.checked && !tournois) || (+n.value > 0 && meilleur < +n.value)
      || c.some(x => !l.includes(x));
    k += !s.hidden;
  });
  v.hidden = k > 0;
  const choix = q.filter(x => x.checked).map(x => D.joueurs[x.value].prenom);
  $('#resume').textContent = [
    z.value == 'idf' ? 'Île-de-France' : 'toute la France',
    t.checked && 'jours avec tournoi',
    mc.checked && 'sans les complets',
    +n.value > 0 && `${n.value} libre(s) min.`,
    choix.length && 'dispo : ' + choix.join(', '),
    adr.value.trim() && (modeT.value == 'transit' ? '🚆' : '🚗') + ' trajets',
  ].filter(Boolean).join(' · ');
  trier();
  calculerTrajets();
}

// ----- Temps de trajet (Google Maps, via le script Google)
const adr = $('#adr'), modeT = $('#mode'), tri = $('#tri');
const trajets = JSON.parse(localStorage.getItem('agenda-trajets') || '{}');  // cache local, 1 jour
const enCours = new Set();
let scriptAncien = false;

function cleTrajet(li) {
  return [adr.value.trim(), li.dataset.adresse, modeT.value, li.dataset.debut].join('|');
}

function duree(sec) {
  const m = Math.round(sec / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')}`;
}

function afficherTrajet(li) {
  const el = li.querySelector('.trajet');
  const depart = adr.value.trim();
  if (!depart || !li.dataset.adresse) { el.hidden = true; return; }
  const res = trajets[cleTrajet(li)];
  const icone = modeT.value == 'transit' ? '🚆' : '🚗';
  const lien = 'https://www.google.com/maps/dir/?' + new URLSearchParams(
    {api: 1, origin: depart, destination: li.dataset.adresse, travelmode: modeT.value});
  el.innerHTML = '';
  el.append(icone + ' ' + (res ? (res.secondes != null ? duree(res.secondes) : 'trajet introuvable') : '…'));
  const a = document.createElement('a');
  a.href = lien; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.textContent = 'Itinéraire';
  el.append(a);
  el.hidden = false;
  li.dataset.sec = res && res.secondes != null ? res.secondes : '';
}

function trier() {
  $$('section ul').forEach(ul => {
    const lis = [...ul.children];
    lis.sort((a, b) => {
      if (tri.checked) {
        const x = a.dataset.sec === '' || a.dataset.sec == null ? Infinity : +a.dataset.sec;
        const y = b.dataset.sec === '' || b.dataset.sec == null ? Infinity : +b.dataset.sec;
        if (x != y) return x - y;
      }
      return a.dataset.ordre - b.dataset.ordre;
    });
    lis.forEach(li => ul.append(li));
  });
}

async function calculerTrajets() {
  if (!D.url || !adr.value.trim()) { $$('li').forEach(afficherTrajet); return; }
  // Seulement les tournois affichés, pour économiser le quota Google Maps
  const a_faire = $$('li').filter(li => {
    afficherTrajet(li);
    return li.dataset.adresse && !li.hidden && !li.closest('section').hidden
      && !trajets[cleTrajet(li)] && !enCours.has(cleTrajet(li));
  });
  const file = [...a_faire];
  async function travailleur() {
    while (file.length) {
      const li = file.shift(), cle = cleTrajet(li);
      enCours.add(cle);
      try {
        const r = await fetch(D.url + '?' + new URLSearchParams({action: 'trajet', depart: adr.value.trim(),
          arrivee: li.dataset.adresse, mode: modeT.value, arrivee_le: li.dataset.debut}));
        const rep = await r.json();
        if (Array.isArray(rep) || rep.indisponibilites) { scriptAncien = true; file.length = 0; }
        else if (rep.secondes != null || rep.erreur == 'trajet introuvable') {
          trajets[cle] = {secondes: rep.secondes ?? null, le: Date.now()};
        }
      } catch (e) { /* réseau : on réessaiera plus tard */ }
      enCours.delete(cle);
      $$('li').filter(x => cleTrajet(x) == cle).forEach(afficherTrajet);
    }
  }
  await Promise.all([1, 2, 3, 4].map(travailleur));
  localStorage.setItem('agenda-trajets', JSON.stringify(trajets));
  if (scriptAncien) etat.textContent = 'Le script Google doit être mis à jour pour calculer les temps de trajet (voir README.md).';
  if (tri.checked) trier();
}

function nouveauDepart() {
  localStorage.setItem('agenda-adresse', adr.value.trim());
  localStorage.setItem('agenda-mode', modeT.value);
  filtrer();  // met à jour le résumé et lance les calculs
}

async function appeler(params) {
  const r = await fetch(D.url + '?' + new URLSearchParams(params));
  const rep = await r.json();
  if (rep.erreur) throw new Error(rep.erreur);
  // L'ancienne version du script Google renvoie seulement la liste des indisponibilités.
  const ancien = Array.isArray(rep);
  saisies = new Set((ancien ? rep : rep.indisponibilites).map(x => x.prenom + '|' + x.date));
  complets = new Set(ancien ? [] : rep.complets.map(x => x.id));
  majAgenda();
  return ancien;
}

t.onchange = n.onchange = mc.onchange = z.onchange = filtrer;
$$('section ul').forEach(ul => [...ul.children].forEach((li, i) => li.dataset.ordre = i));
for (const [cle, val] of Object.entries(trajets)) if (Date.now() - val.le > 864e5) delete trajets[cle];
adr.value = localStorage.getItem('agenda-adresse') || '';
modeT.value = localStorage.getItem('agenda-mode') || 'driving';
tri.onchange = trier;

modeT.onchange = nouveauDepart;
$('#calc').onclick = nouveauDepart;
adr.onkeydown = ev => { if (ev.key == 'Enter') nouveauDepart(); };
q.forEach(x => x.onchange = filtrer);
filtrer();

if (D.url) {
  document.body.classList.add('saisie');
  etat.textContent = 'Chargement des indisponibilités…';
  $$('button.complet').forEach(b => b.hidden = false);
  $('#mc').hidden = false;
  $('.depart').hidden = false;
  appeler({}).then(() => { etat.textContent = ''; $('.astuce').hidden = false; })
    .catch(() => etat.textContent = 'Impossible de lire les indisponibilités saisies.');
  document.addEventListener('click', async ev => {
    const b = ev.target.closest('button.complet');
    if (b) {
      const li = b.closest('li');
      const question = li.classList.contains('est-complet')
        ? 'Annuler le signalement « complet » de ce tournoi ?'
        : 'Signaler ce tournoi comme complet pour tout le monde ?';
      if (b.disabled || !confirm(question)) return;
      b.disabled = true;
      try {
        if (await appeler({action: 'complet', id: li.dataset.id, nom: li.dataset.nom}))
          alert('Le script Google doit être mis à jour pour signaler les tournois complets (voir README.md).');
      } catch (e) { alert("L'enregistrement a échoué, réessayez plus tard."); }
      b.disabled = false;
      return;
    }
    const c = ev.target.closest('.joueurs span[data-i]');
    if (!c || c.dataset.fixe || c.classList.contains('attente')) return;
    const p = D.joueurs[c.dataset.i].prenom, s = c.closest('section');
    const vers = c.classList.contains('ok') ? 'indisponible' : 'libre';
    if (!confirm(`${p} : passer en « ${vers} » le ${s.querySelector('h2').firstChild.textContent} ?`)) return;
    c.classList.add('attente');
    try { await appeler({action: 'basculer', prenom: p, date: s.dataset.d}); }
    catch (e) { alert("L'enregistrement a échoué, réessayez plus tard."); }
    c.classList.remove('attente');
  });
}
"""

def page(joueurs, agendas, tournois, maintenant, url_saisie=""):
    e = html.escape
    aujourdhui = maintenant.date()
    parjour = {}
    for t in tournois:
        parjour.setdefault(dt.date.fromisoformat(t["startDate"]), []).append(t)
    # Un simple entraînement ne suffit pas à faire apparaître un jour dans la liste.
    jours = {d for a in agendas.values() for d, quoi in a.items() if quoi != ENTRAINEMENT} | set(parjour)
    jours |= {aujourdhui + dt.timedelta(i) for i in range(120)
              if (aujourdhui + dt.timedelta(i)).weekday() >= 5}
    blocs = []
    for d in sorted(x for x in jours if x >= aujourdhui):
        puces = ""
        for i, j in enumerate(joueurs):
            pris = d in agendas[j["prenom"]]
            # Les matchs et les indisponibilités de config.json ne se modifient pas depuis la page.
            puces += (f'<span class="{"no" if pris else "ok"}{" g" if j["genre"] == "G" else ""}" data-i="{i}"{" data-fixe=1" if pris else ""}>'
                      f'<b>{e(j["prenom"])}</b> {e(agendas[j["prenom"]].get(d, "libre"))}</span>')
        cartes = ""
        liste = sorted(parjour.get(d, []), key=lambda t: t.get("startTime") or "")
        for t in liste:
            libres, texte = bilan(t, joueurs, agendas)
            lieu = (t.get("mainLocale") or {}).get("address") or ""
            noms = ", ".join(j["prenom"] for j in libres) or "personne"
            n = t.get("nbOfMember") or "?"
            heure = (t.get("startTime") or "")[:5]
            meta = "".join(f"<span>{x}</span>" for x in (
                f"🕘 {e(heure)}" if heure else "",
                f'🏐 {n}x{n} <span class="mix">{e(mixite(t))}</span>',
                f"📍 {e(lieu)}" if lieu else "") if x) + '<span class="trajet" hidden></span>'
            classe = ' class="plein"' if texte.startswith("Équipe") else ""
            debut = dt.datetime.combine(d, dt.time.fromisoformat(t.get("startTime") or "09:00:00"),
                                        ZoneInfo("Europe/Paris"))
            donnees = (f'data-jours="{" ".join(x.isoformat() for x in jours_du_tournoi(t))}" '
                       f'data-adresse="{e(lieu)}" data-debut="{debut.isoformat()}" '
                       f'data-libres="{" ".join(str(joueurs.index(j)) for j in libres)}" '
                       f'data-taille="{t.get("nbOfMember") or 0}" data-minf="{t.get("minFemaleInTeam") or 0}" '
                       f'data-ming="{t.get("minMaleInTeam") or 0}" data-nl="{len(libres)}" '
                       f'data-id="{e(str(t.get("id") or ""))}" data-nom="{e(t["name"][:100])}" '
                       f'data-idf="{int((t.get("mainLocale") or {}).get("region") == "ILE_DE_FRANCE")}"')
            cartes += (f'<li {donnees}><button class="complet" hidden>Signaler complet</button>'
                       f'<a href="{e(lien(t))}" rel="noopener noreferrer">{e(t["name"])}</a><em class="badge">Complet</em>'
                       f'<div class="meta">{meta}</div>'
                       f'<div class="bilan"><strong{classe}>{e(texte)}</strong> · Libres : <span>{e(noms)}</span></div></li>')
        etiquette = f'<em>{len(liste)} tournoi{"s" if len(liste) > 1 else ""}</em>' if liste else ""
        blocs.append(f'<section class="{"tournoi" if cartes else ""}" data-d="{d.isoformat()}" '
                     f'data-t="{int(bool(cartes))}" '
                     f'data-l="{" ".join(str(i) for i, j in enumerate(joueurs) if d not in agendas[j["prenom"]])}">'
                     f'<h2>{nom_jour(d)}{etiquette}</h2><div class="joueurs">{puces}</div>'
                     f'{"<ul>" + cartes + "</ul>" if cartes else ""}</section>')
    donnees = json.dumps({"url": url_saisie,
                          "joueurs": [{"prenom": j["prenom"], "genre": j["genre"]} for j in joueurs]},
                         ensure_ascii=False).replace("<", "\\u003c")
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Agenda tournois volley</title><style>{STYLE}</style></head><body>
<header><div><h1>🏐 Agenda tournois volley</h1><p>Mis à jour le {maintenant:%d/%m/%Y à %H:%M}</p></div></header>
<main><div class="filtres"><details id="opts" open>
<summary><b>⚙️ Filtres</b> <span id="resume"></span><span class="bascule"></span></summary>
<div class="options">
<label>Tournois <select id="z"><option value="idf">en Île-de-France</option><option value="tout">dans toute la France</option></select></label>
<label><input type="checkbox" id="t" checked> Seulement les jours avec tournoi</label>
<label id="mc" hidden><input type="checkbox" id="c"> Masquer les tournois complets</label>
<label>Joueurs libres minimum <select id="n"><option>0</option>{"".join(f"<option>{i}</option>" for i in range(1, len(joueurs) + 1))}</select></label>
<div class="qui">Disponibles :{"".join(f'<label><input type="checkbox" value="{i}"> {e(j["prenom"])}</label>' for i, j in enumerate(joueurs))}</div>
<div class="depart" hidden>
<input id="adr" type="text" placeholder="Mon adresse de départ (gardée sur cet appareil)" autocomplete="street-address">
<select id="mode"><option value="driving">🚗 Voiture</option><option value="transit">🚆 Transports</option></select>
<button id="calc">Temps de trajet</button>
<label><input type="checkbox" id="tri"> Trier par temps de trajet</label>
</div>
<p class="astuce" hidden>Astuce : cliquez sur un prénom pour vous déclarer indisponible ce jour-là (ou de nouveau libre).</p>
</div></details>
<p id="etat"></p>
</div>
{"".join(blocs)}
<p class="vide" id="vide" hidden>Aucun jour ne correspond aux filtres.</p></main>
<script type="application/json" id="donnees">{donnees}</script>
<script>{SCRIPT}</script></body></html>"""

def main():
    cfg = json.loads(pathlib.Path("config.json").read_text(encoding="utf-8"))
    maintenant = dt.datetime.now(ZoneInfo("Europe/Paris"))
    regles = cfg.get("entrainements", [])
    vacances = telecharger_vacances(cfg["zone_vacances"], maintenant.date()) if regles else set()
    seances = entrainements(regles, vacances, maintenant.date())
    agendas = {}
    for j in cfg["joueurs"]:
        a = telecharger_matchs(cfg["saison"], j)
        for d in periodes(cfg.get("indisponibilites", {}).get(j["prenom"], [])):
            a.setdefault(d, "indisponible")
        for d in seances.get(j["prenom"], ()):
            a.setdefault(d, ENTRAINEMENT)
        agendas[j["prenom"]] = a
    tournois = telecharger_tournois(maintenant.date())
    # En cas d'erreur ci-dessus, le script s'arrête et l'ancienne page reste en ligne.
    pathlib.Path("site").mkdir(exist_ok=True)
    pathlib.Path("site/index.html").write_text(
        page(cfg["joueurs"], agendas, tournois, maintenant, cfg.get("url_indisponibilites", "")), encoding="utf-8")
    print(f"OK : {len(tournois)} tournois, {len(agendas)} joueurs")

if __name__ == "__main__":
    sys.exit(main())
