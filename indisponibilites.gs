/**
 * Petit service qui enregistre ce que l'on saisit sur la page de l'agenda :
 * les indisponibilités des joueurs et les tournois signalés complets.
 * À coller dans une feuille Google : Extensions > Apps Script (voir README.md).
 *
 * GET ?                                             -> tout ce qui est enregistré
 * GET ?action=basculer&prenom=Nina&date=2027-01-16  -> ajoute l'indisponibilité, ou l'enlève si elle y est déjà
 * GET ?action=complet&id=<identifiant>&nom=<nom>    -> signale le tournoi complet, ou annule le signalement
 * GET ?action=trajet&depart=<adresse>&arrivee=<adresse>&mode=driving|transit&arrivee_le=<date ISO>
 *                                                   -> temps de trajet Google Maps ({secondes} ou {erreur})
 * L'adresse de départ n'est pas enregistrée dans la feuille.
 */
const INDISPOS = {nom: 'Indisponibilites', colonnes: ['prenom', 'date', 'modifie_le']};
const COMPLETS = {nom: 'Complets', colonnes: ['id', 'tournoi', 'modifie_le']};

function doGet(e) {
  const p = (e && e.parameter) || {};
  if (p.action === 'trajet') {
    return json_(trajet_(p));
  }
  if (p.action === 'basculer') {
    const prenom = String(p.prenom || '').trim();
    const date = String(p.date || '');
    if (!prenom || prenom.length > 40 || !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
      return json_({erreur: 'paramètres invalides'});
    }
    // L'apostrophe garde la date en texte (sinon Sheets la reformate).
    basculer_(INDISPOS, [prenom, date], [prenom, "'" + date]);
  } else if (p.action === 'complet') {
    const id = String(p.id || '');
    if (!/^[\w-]{1,80}$/.test(id)) {
      return json_({erreur: 'paramètres invalides'});
    }
    basculer_(COMPLETS, [id], [id, String(p.nom || '').slice(0, 100)]);
  }
  return json_({
    indisponibilites: lignes_(INDISPOS).map(l => ({prenom: l[0], date: l[1]})),
    complets: lignes_(COMPLETS).map(l => ({id: l[0], tournoi: l[1]})),
  });
}

/** Temps de trajet entre deux adresses, gardé 6 heures en cache pour ménager le quota Google Maps. */
function trajet_(p) {
  const depart = String(p.depart || '').trim().slice(0, 200);
  const arrivee = String(p.arrivee || '').trim().slice(0, 200);
  const transports = p.mode === 'transit';
  if (!depart || !arrivee) {
    return {erreur: 'paramètres invalides'};
  }
  const cle = Utilities.base64EncodeWebSafe(Utilities.computeDigest(Utilities.DigestAlgorithm.MD5,
    [depart, arrivee, transports, transports ? p.arrivee_le : ''].join('|'), Utilities.Charset.UTF_8));
  const cache = CacheService.getScriptCache();
  const vu = cache.get(cle);
  if (vu) {
    return JSON.parse(vu);
  }
  let rep;
  try {
    const calcul = Maps.newDirectionFinder().setOrigin(depart).setDestination(arrivee).setLanguage('fr')
      .setMode(transports ? Maps.DirectionFinder.Mode.TRANSIT : Maps.DirectionFinder.Mode.DRIVING);
    // En transports, on vise une arrivée à l'heure du tournoi (si elle est dans le futur).
    const heure = Date.parse(p.arrivee_le || '');
    if (transports && heure > Date.now()) {
      calcul.setArrive(new Date(heure));
    }
    const resultat = calcul.getDirections();
    rep = resultat.routes && resultat.routes.length
      ? {secondes: resultat.routes[0].legs.reduce((s, l) => s + l.duration.value, 0)}
      : {erreur: 'trajet introuvable'};
  } catch (err) {
    return {erreur: 'calcul impossible pour le moment'};   // quota dépassé, etc. : pas de mise en cache
  }
  cache.put(cle, JSON.stringify(rep), 6 * 3600);
  return rep;
}

/** Supprime la ligne dont les premières colonnes valent `cles`, ou ajoute `nouvelle` s'il n'y en a pas. */
function basculer_(def, cles, nouvelle) {
  const verrou = LockService.getScriptLock();
  verrou.waitLock(10000);
  try {
    const feuille = onglet_(def);
    const lignes = feuille.getDataRange().getDisplayValues();
    const i = lignes.findIndex((l, k) => k > 0 && cles.every((c, j) => l[j] === c));
    if (i > 0) {
      feuille.deleteRow(i + 1);
    } else {
      feuille.appendRow(nouvelle.concat([new Date()]));
    }
  } finally {
    verrou.releaseLock();
  }
}

function lignes_(def) {
  return onglet_(def).getDataRange().getDisplayValues().slice(1).filter(l => l[0]);
}

function onglet_(def) {
  const classeur = SpreadsheetApp.getActiveSpreadsheet();
  let feuille = classeur.getSheetByName(def.nom);
  if (!feuille) {
    feuille = classeur.insertSheet(def.nom);
    feuille.appendRow(def.colonnes);
  }
  return feuille;
}

function json_(objet) {
  return ContentService.createTextOutput(JSON.stringify(objet))
    .setMimeType(ContentService.MimeType.JSON);
}
