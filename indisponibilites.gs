/**
 * Petit service qui enregistre les indisponibilités saisies sur la page de l'agenda.
 * À coller dans une feuille Google : Extensions > Apps Script (voir LISEZMOI.md).
 *
 * GET ?                                        -> liste des indisponibilités
 * GET ?action=basculer&prenom=Nina&date=2027-01-16 -> ajoute la date, ou l'enlève si elle y est déjà
 */
const ONGLET = 'Indisponibilites';

function doGet(e) {
  const p = e.parameter || {};
  const feuille = onglet_();
  if (p.action === 'basculer') {
    const prenom = String(p.prenom || '').trim();
    const date = String(p.date || '');
    if (!prenom || prenom.length > 40 || !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
      return json_({erreur: 'paramètres invalides'});
    }
    const verrou = LockService.getScriptLock();
    verrou.waitLock(10000);
    try {
      const lignes = feuille.getDataRange().getDisplayValues();
      const i = lignes.findIndex((l, k) => k > 0 && l[0] === prenom && l[1] === date);
      if (i > 0) {
        feuille.deleteRow(i + 1);
      } else {
        // L'apostrophe garde la date en texte (sinon Sheets la reformate).
        feuille.appendRow([prenom, "'" + date, new Date()]);
      }
    } finally {
      verrou.releaseLock();
    }
  }
  const lignes = feuille.getDataRange().getDisplayValues().slice(1);
  return json_(lignes.filter(l => l[0] && l[1]).map(l => ({prenom: l[0], date: l[1]})));
}

function onglet_() {
  const classeur = SpreadsheetApp.getActiveSpreadsheet();
  let feuille = classeur.getSheetByName(ONGLET);
  if (!feuille) {
    feuille = classeur.insertSheet(ONGLET);
    feuille.appendRow(['prenom', 'date', 'modifie_le']);
  }
  return feuille;
}

function json_(objet) {
  return ContentService.createTextOutput(JSON.stringify(objet))
    .setMimeType(ContentService.MimeType.JSON);
}
