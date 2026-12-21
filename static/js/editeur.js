/* Éditeur de diagrammes PlantUML : aperçu en direct, sauvegarde automatique, versions, exports, IA.
   Fonctionne avec CodeMirror 6 (hébergé en local) ; si son chargement échoue, avec une simple zone de texte. */
import { preparerSnippet } from "./plantuml-lang.js";

const racine = document.getElementById("editeur-app");
const cfg = JSON.parse(document.getElementById("editeur-config").textContent);
const $ = (sel, ctx = racine) => ctx.querySelector(sel);
const $$ = (sel, ctx = racine) => [...ctx.querySelectorAll(sel)];
const formulaire = $("#form-editeur");
const textarea = $("#editeur");
const champTitre = $("#id_titre");
const champType = $("#id_type_diagramme");
const edition = cfg.mode === "edition";
const csrf = $("[name=csrfmiddlewaretoken]").value;

// L'éditeur a besoin de place : le menu latéral se replie ici, sauf si l'utilisateur l'a explicitement déplié (préférence conservée)
try {
  const appli = document.getElementById("app");
  if (appli && localStorage.getItem("sp-sidebar") !== "open") appli.setAttribute("data-sidebar", "collapsed");
} catch { /* stockage indisponible */ }

const notifier = (message, type = "info", duree, action) => (window.notifier ? window.notifier(message, type, duree, action) : null);
const confirmer = (message, options) => (window.confirmer ? window.confirmer(message, options) : Promise.resolve(window.confirm(message)));

async function appel(url, corps, methode = "POST") {
  const options = { method: methode, headers: { "X-CSRFToken": csrf, "Accept": "application/json" } };
  if (corps !== undefined) { options.headers["Content-Type"] = "application/json"; options.body = JSON.stringify(corps); }
  const rep = await fetch(url, options);
  let data = {};
  try { data = await rep.json(); } catch { /* réponse non JSON */ }
  if (!rep.ok && data.ok === undefined) data = { ok: false, erreur: `Erreur serveur (${rep.status})` };
  return data;
}

/* ------------------------------------------------------------------ adaptateur « zone de texte » (repli) */
function adaptateurTexte(valeur, surChangement, surSauvegarde) {
  textarea.hidden = false;
  textarea.classList.add("ed-textarea");
  textarea.setAttribute("aria-label", "Code PlantUML");
  textarea.value = valeur;
  textarea.addEventListener("input", surChangement);
  textarea.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); surSauvegarde(); }
    if (e.key === "Tab") { e.preventDefault(); textarea.setRangeText("  ", textarea.selectionStart, textarea.selectionEnd, "end"); surChangement(); }
  });
  const selectionner = (d, f) => { textarea.focus(); textarea.setSelectionRange(d, f); };
  return {
    nom: "textarea",
    valeur: () => textarea.value,
    remplacer(t) { textarea.focus(); textarea.select(); document.execCommand("insertText", false, t) || (textarea.value = t); surChangement(); },
    annuler() { textarea.focus(); document.execCommand("undo"); },
    retablir() { textarea.focus(); document.execCommand("redo"); },
    focus: () => textarea.focus(),
    inserer(nom) {
      const s = preparerSnippet(nom, textarea.value);
      if (!s) return;
      const code = textarea.value;
      let pos, prefixe = "";
      if (s.mode === "ligne") {
        pos = code.indexOf("\n", textarea.selectionStart); if (pos === -1) pos = code.length; prefixe = "\n";
      } else {
        pos = code.lastIndexOf("@enduml"); if (pos === -1) pos = code.length;
        if (pos > 0 && code[pos - 1] !== "\n") prefixe = "\n";
      }
      const suffixe = s.mode === "ligne" ? "" : "\n";
      textarea.setRangeText(prefixe + s.texte + suffixe, pos, pos, "end");
      selectionner(pos + prefixe.length + s.debut, pos + prefixe.length + s.fin);
      surChangement();
    },
    allerALaLigne(n) {
      const lignes = textarea.value.split(/\r?\n/);
      const debut = lignes.slice(0, Math.max(0, n - 1)).reduce((total, l) => total + l.length + 1, 0);
      selectionner(debut, debut + (lignes[n - 1] || "").length);
    },
    diagnostic() {}, effacerDiagnostic() {},
  };
}

/* ------------------------------------------------------------------ état de l'éditeur */
let editeur;
let visuel = null;            // éditeur visuel (maxGraph) ; null si indisponible
let mode = "code";            // "visuel" | "code" : vue active
let silencieux = false;       // vrai pendant un remplacement programmatique du contenu (pas de « modifié »)
const enVisuel = () => mode === "visuel" && !!visuel;
const signature = () => (enVisuel() ? JSON.stringify(visuel.lireModele()) : editeur.valeur());
let modifie = false;          // modifications non enregistrées
let enSauvegarde = false;
let sauvegardeEnAttente = false;
const indicateur = $("#ed-etat");
const barreErreur = $("#ed-erreur");

function afficherEtat(type, texte) {
  indicateur.dataset.etat = type;
  indicateur.textContent = texte;
}
const heure = (iso) => new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });

/* ------------------------------------------------------------------ aperçu */
const img = $("#ed-image");
const toile = $("#ed-toile");
const viewport = $("#ed-viewport");
const placeholder = $("#ed-placeholder");
const infoMoteur = $("#ed-moteur");
let echelle = 1, tx = 0, ty = 0, premierRendu = true, interagi = false, seqApercu = 0, aUnRenduValide = false;

function appliquerTransformation() {
  toile.style.transform = `translate(${tx}px, ${ty}px) scale(${echelle})`;
  $("#ed-zoom-val").textContent = Math.round(echelle * 100) + " %";
}
function ajuster() {
  const vp = viewport.getBoundingClientRect();
  const w = img.naturalWidth || 1, h = img.naturalHeight || 1;
  echelle = Math.max(0.1, Math.min((vp.width - 32) / w, (vp.height - 32) / h, 2));
  tx = (vp.width - w * echelle) / 2; ty = (vp.height - h * echelle) / 2;
  appliquerTransformation();
}
function zoomer(facteur, cx, cy) {
  const vp = viewport.getBoundingClientRect();
  cx = cx ?? vp.width / 2; cy = cy ?? vp.height / 2;
  const nouvelle = Math.min(8, Math.max(0.1, echelle * facteur));
  tx = cx - (cx - tx) * (nouvelle / echelle); ty = cy - (cy - ty) * (nouvelle / echelle);
  echelle = nouvelle; interagi = true; appliquerTransformation();
}
img.addEventListener("load", () => { if (premierRendu || !interagi) ajuster(); premierRendu = false; });
viewport.addEventListener("wheel", (e) => {
  e.preventDefault();
  const r = viewport.getBoundingClientRect();
  zoomer(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - r.left, e.clientY - r.top);
}, { passive: false });
let drag = null;
viewport.addEventListener("pointerdown", (e) => {
  drag = { x: e.clientX, y: e.clientY, tx, ty }; viewport.setPointerCapture(e.pointerId); viewport.classList.add("deplace");
});
viewport.addEventListener("pointermove", (e) => {
  if (!drag) return;
  tx = drag.tx + e.clientX - drag.x; ty = drag.ty + e.clientY - drag.y; interagi = true; appliquerTransformation();
});
["pointerup", "pointercancel"].forEach(ev => viewport.addEventListener(ev, () => { drag = null; viewport.classList.remove("deplace"); }));
$("#ed-zoom-in").addEventListener("click", () => zoomer(1.25));
$("#ed-zoom-out").addEventListener("click", () => zoomer(1 / 1.25));
$("#ed-zoom-fit").addEventListener("click", () => { interagi = false; ajuster(); });
$("#ed-zoom-100").addEventListener("click", () => { interagi = true; echelle = 1; const vp = viewport.getBoundingClientRect();
  tx = (vp.width - img.naturalWidth) / 2; ty = Math.max(16, (vp.height - img.naturalHeight) / 2); appliquerTransformation(); });
viewport.addEventListener("keydown", (e) => {
  const pas = 40;
  if (e.key === "+" || e.key === "=") zoomer(1.25);
  else if (e.key === "-") zoomer(1 / 1.25);
  else if (e.key === "0") { interagi = false; ajuster(); }
  else if (e.key === "ArrowLeft") { tx += pas; interagi = true; appliquerTransformation(); }
  else if (e.key === "ArrowRight") { tx -= pas; interagi = true; appliquerTransformation(); }
  else if (e.key === "ArrowUp") { ty += pas; interagi = true; appliquerTransformation(); }
  else if (e.key === "ArrowDown") { ty -= pas; interagi = true; appliquerTransformation(); }
  else return;
  e.preventDefault();
});
$("#ed-plein-ecran").addEventListener("click", () => {
  if (document.fullscreenElement) document.exitFullscreen(); else racine.requestFullscreen?.();
});
document.addEventListener("fullscreenchange", () => {
  const actif = !!document.fullscreenElement;
  $("#ed-plein-ecran").setAttribute("aria-pressed", String(actif));
  setTimeout(() => { if (!interagi) ajuster(); }, 100);
});
window.addEventListener("resize", () => { if (!interagi && aUnRenduValide) ajuster(); });

function montrerErreur(message, ligne) {
  barreErreur.hidden = false;
  barreErreur.innerHTML = "";
  const titre = document.createElement("strong");
  titre.textContent = ligne ? `Erreur ligne ${ligne} : ` : "Erreur : ";
  const bouton = document.createElement("button");
  bouton.type = "button"; bouton.className = "lien"; bouton.textContent = "Aller à la ligne";
  bouton.hidden = !ligne;
  bouton.addEventListener("click", () => editeur.allerALaLigne?.(ligne));
  barreErreur.append(titre, document.createTextNode(message + (aUnRenduValide ? " — le dernier rendu valide reste affiché. " : " ")), bouton);
  if (ligne) editeur.diagnostic(ligne, message);
}
function effacerErreur() { barreErreur.hidden = true; barreErreur.textContent = ""; editeur.effacerDiagnostic(); }

async function actualiserApercu() {
  const n = ++seqApercu;
  const code = editeur.valeur();
  infoMoteur.textContent = "mise à jour…";
  let data;
  try { data = await appel(cfg.urls.apercu, { code }); }
  catch { data = { ok: false, erreur: "Serveur injoignable" }; }
  if (n !== seqApercu) return;           // une frappe plus récente a relancé un rendu
  if (data.ok) {
    img.src = data.image; placeholder.hidden = true; toile.hidden = false; aUnRenduValide = true;
    effacerErreur();
    infoMoteur.textContent = "rendu : " + data.moteur;
  } else {
    montrerErreur(data.erreur || "Erreur inconnue", data.ligne);
    infoMoteur.textContent = "erreur de syntaxe";
    if (!aUnRenduValide) { placeholder.hidden = false; toile.hidden = true; }
  }
}
let minuterieApercu;
const planifierApercu = () => { clearTimeout(minuterieApercu); minuterieApercu = setTimeout(actualiserApercu, 600); };

/* ------------------------------------------------------------------ sauvegarde */
let minuterieAuto;
let signatureEnregistree = null;   // contenu (visuel) tel qu'enregistré : évite de se croire « modifié » après une sauvegarde
function auChangement() {
  if (silencieux) return;
  if (enVisuel() && signatureEnregistree !== null && signature() === signatureEnregistree) return;
  modifie = true;
  afficherEtat("modifie", "Modifications non enregistrées");
  if (!enVisuel()) planifierApercu();
  if (edition) { clearTimeout(minuterieAuto); minuterieAuto = setTimeout(() => sauver("auto"), 2500); }
}

async function sauver(origine = "manuel") {
  clearTimeout(minuterieAuto);
  if (!edition) { preparerSoumission(); formulaire.requestSubmit(); return false; }
  if (enSauvegarde) { sauvegardeEnAttente = true; return false; }
  if (!modifie && origine === "auto") return true;
  enSauvegarde = true;
  afficherEtat("enregistrement", "Enregistrement…");
  const code = signature();
  const titre = champTitre.value.trim();
  const charge = enVisuel() ? { modele: visuel.lireModele(), type: champType.value, titre, origine } : { code: editeur.valeur(), type: champType.value, titre, origine };
  let data;
  try { data = await appel(cfg.urls.sauvegarder, charge); }
  catch { data = { ok: false, erreur: "Serveur injoignable" }; }
  enSauvegarde = false;
  if (!data.ok) {
    afficherEtat("erreur", "Échec de l'enregistrement");
    notifier(data.erreur || "Échec de l'enregistrement", "error");
    return false;
  }
  if (signature() === code && champTitre.value.trim() === titre) {
    modifie = false;
    signatureEnregistree = code;
    afficherEtat("ok", `Enregistré à ${heure(data.enregistre_a)}`);
  } else {
    afficherEtat("modifie", "Modifications non enregistrées");
  }
  $("#ed-nb-versions").textContent = data.nb_versions;
  if (origine === "manuel") notifier(data.version ? `Version ${data.version} enregistrée` : "Déjà à jour", "success");
  if (sauvegardeEnAttente) { sauvegardeEnAttente = false; sauver("auto"); }
  return true;
}
formulaire.addEventListener("submit", (e) => {
  if (edition) { e.preventDefault(); sauver("manuel"); } else { preparerSoumission(); }
});
/* Création : le formulaire part avec le modèle visuel (le serveur en déduit le PlantUML) ou avec le code */
function preparerSoumission() {
  const champModele = $("#id_modele_json");
  if (enVisuel()) { champModele.value = JSON.stringify(visuel.lireModele()); textarea.value = ""; }
  else { champModele.value = ""; textarea.value = editeur.valeur(); }
}
racine.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); sauver("manuel"); }
});
window.addEventListener("beforeunload", (e) => { if (modifie && edition) { e.preventDefault(); e.returnValue = ""; } });
champTitre.addEventListener("input", auChangement);

/* ------------------------------------------------------------------ barre d'outils et snippets */
$("#ed-annuler").addEventListener("click", () => editeur.annuler());
$("#ed-retablir").addEventListener("click", () => editeur.retablir());
$$("[data-snippet]").forEach(b => b.addEventListener("click", () => editeur.inserer(b.dataset.snippet)));
function filtrerSnippets() {
  const type = champType.value;
  $$("[data-pour]").forEach(el => { el.hidden = el.dataset.pour !== "tous" && el.dataset.pour !== type; });
}
let typePrecedent = champType.value;
champType.addEventListener("change", () => {
  if (enVisuel()) {
    if (visuel.nombreElements() > 0) {
      champType.value = typePrecedent;
      notifier("Le type d'un diagramme déjà rempli ne peut pas changer. Créez un nouveau diagramme.", "warning");
      return;
    }
    visuel.charger({ version: 1, type: champType.value, elements: [], relations: [] });
  }
  typePrecedent = champType.value;
  filtrerSnippets();
  if (edition) auChangement();
});
$("#ed-enregistrer").addEventListener("click", () => sauver("manuel"));

/* ------------------------------------------------------------------ menus déroulants (export, IA, historique) */
function lierMenu(declencheur, panneau) {
  declencheur.addEventListener("click", (e) => {
    e.stopPropagation();
    const ouvert = panneau.hidden;
    $$(".ed-popover").forEach(p => { p.hidden = true; });
    $$("[aria-expanded]").forEach(b => b.setAttribute("aria-expanded", "false"));
    panneau.hidden = !ouvert;
    declencheur.setAttribute("aria-expanded", String(ouvert));
    if (ouvert) panneau.querySelector("textarea, button, a")?.focus();
  });
  panneau.addEventListener("click", (e) => e.stopPropagation());
}
document.addEventListener("click", () => { $$(".ed-popover").forEach(p => { p.hidden = true; }); $$("[aria-expanded]").forEach(b => b.setAttribute("aria-expanded", "false")); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") $$(".ed-popover").forEach(p => { p.hidden = true; }); });
if (edition) {
  lierMenu($("#ed-btn-export"), $("#ed-menu-export"));
}

/* Exports : on enregistre d'abord les modifications en cours, puis on télécharge */
$$("[data-export]").forEach(lien => lien.addEventListener("click", async (e) => {
  e.preventDefault();
  $$(".ed-popover").forEach(p => { p.hidden = true; });
  $("#ed-btn-export").setAttribute("aria-expanded", "false");
  if (modifie && !(await sauver("auto"))) return;
  window.location.href = cfg.urls.export.replace("FMT", lien.dataset.export);
}));

/* ------------------------------------------------------------------ historique des versions */
const tiroir = $("#ed-versions");
async function chargerVersions() {
  const liste = $("#ed-versions-liste");
  liste.innerHTML = '<li class="ed-chargement">Chargement…</li>';
  const data = await appel(cfg.urls.versions, undefined, "GET");
  if (!data.ok) { liste.innerHTML = ""; const li = document.createElement("li"); li.textContent = data.erreur || "Erreur"; liste.append(li); return; }
  liste.innerHTML = "";
  for (const v of data.versions) {
    const li = document.createElement("li");
    li.className = "ed-version" + (v.courante ? " courante" : "");
    const tete = document.createElement("div"); tete.className = "ed-version-tete";
    const num = document.createElement("strong"); num.textContent = `v${v.numero}`;
    const badge = document.createElement("span"); badge.className = `badge badge-${v.origine}`; badge.textContent = v.origine_label;
    tete.append(num, badge);
    if (v.courante) { const c = document.createElement("span"); c.className = "badge badge-courante"; c.textContent = "actuelle"; tete.append(c); }
    const meta = document.createElement("div"); meta.className = "ed-version-meta";
    meta.textContent = new Date(v.date).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) + (v.commentaire ? " · " + v.commentaire : "");
    const actions = document.createElement("div"); actions.className = "ed-version-actions";
    const voir = document.createElement("details"); const sum = document.createElement("summary"); sum.textContent = "Code";
    const pre = document.createElement("pre"); pre.textContent = v.code; voir.append(sum, pre);
    li.append(tete, meta);
    if (!v.courante) {
      const b = document.createElement("button"); b.type = "button"; b.className = "btn btn-sm"; b.textContent = "Restaurer";
      b.addEventListener("click", () => restaurer(v.numero));
      actions.append(b);
    }
    li.append(actions, voir);
    liste.append(li);
  }
}
async function restaurer(numero) {
  const ok = await confirmer(`Restaurer la version ${numero} ? Le contenu actuel reste disponible dans l'historique.`, { titre: "Restaurer une version", bouton: "Restaurer" });
  if (!ok) return;
  if (modifie) await sauver("auto");
  const data = await appel(cfg.urls.restaurer.replace("/0/", `/${numero}/`), {});
  if (!data.ok) { notifier(data.erreur || "Restauration impossible", "error"); return; }
  appliquerEtatServeur(data);
  notifier(`Version ${numero} restaurée`, "success");
  chargerVersions();
}
function appliquerEtatServeur(data) {
  silencieux = true;
  editeur.remplacer(data.code);
  silencieux = false;
  champTitre.value = data.titre;
  if (visuel && data.modele) {
    visuel.charger(data.modele, { organiserSiBesoin: true });
    signatureEnregistree = JSON.stringify(visuel.lireModele());
    if (mode !== "visuel") basculer("visuel", { sansConversion: true });
  } else if (!data.modele && mode === "visuel") {
    basculer("code", { sansConversion: true });
    montrerBandeau(data.conversion_erreur || "Ce diagramme ne peut pas être converti en éditeur visuel.");
  }
  modifie = false;
  afficherEtat("ok", `Enregistré à ${heure(data.enregistre_a)}`);
  $("#ed-nb-versions").textContent = data.nb_versions;
  clearTimeout(minuterieAuto);
  actualiserApercu();
}
if (edition) {
  $("#ed-btn-versions").addEventListener("click", () => {
    tiroir.hidden = !tiroir.hidden;
    $("#ed-btn-versions").setAttribute("aria-expanded", String(!tiroir.hidden));
    if (!tiroir.hidden) chargerVersions();
  });
  $("#ed-versions-fermer").addEventListener("click", () => { tiroir.hidden = true; $("#ed-btn-versions").setAttribute("aria-expanded", "false"); });
}

/* ------------------------------------------------------------------ « Améliorer avec l'IA » : demande -> progression -> aperçu -> application */
if (edition) {
  const tiroirIA = $("#ia-tiroir");
  const champIA = $("#ia-instruction");
  const SUGGESTIONS = {
    classe: ["Ajouter les méthodes manquantes", "Vérifier les relations et multiplicités", "Ajouter une classe Paiement liée à Commande", "Ajouter les attributs manquants"],
    usecase: ["Ajouter les cas d'utilisation manquants", "Ajouter un acteur Administrateur", "Ajouter des relations include / extend pertinentes", "Regrouper les cas d'utilisation dans le système"],
  };
  const etape = (nom) => $$(".ia-etape", tiroirIA).forEach((s) => { s.hidden = s.dataset.etape !== nom; });
  let tacheEnCours = null, interrogation = 0, proposition = null, derniereDemande = "";

  function suggestions() {
    const zone = $("#ia-suggestions");
    zone.replaceChildren(...(SUGGESTIONS[cfg.type] || SUGGESTIONS.usecase).map((texte) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "ia-suggestion"; b.textContent = texte;
      b.addEventListener("click", () => { champIA.value = texte; champIA.focus(); $("#ia-saisie-erreur").hidden = true; });
      return b;
    }));
  }
  function ouvrirIA() {
    suggestions(); etape("saisie");
    if (!tiroirIA.open) tiroirIA.showModal();
    champIA.focus();
  }
  function arreterSuivi() { clearTimeout(interrogation); interrogation = 0; }
  async function fermerIA({ annulerTache = true } = {}) {
    arreterSuivi();
    if (annulerTache && tacheEnCours) { const t = tacheEnCours; appel(cfg.urls.proposition.replace("TACHE", t) + "annuler/", {}).catch(() => {}); }
    tacheEnCours = null; proposition = null;
    if (tiroirIA.open) tiroirIA.close();
  }
  function montrerErreur(texte) {
    arreterSuivi(); tacheEnCours = null;
    $("#ia-erreur-texte").textContent = texte || "L'IA n'a pas pu modifier le diagramme.";
    etape("erreur"); $("#ia-reessayer").focus();
  }
  function progression(pct, message) {
    $("#ia-barre").style.width = `${Math.max(5, pct)}%`;
    $("#ia-progression").setAttribute("aria-valuenow", String(pct));
    $("#ia-message").textContent = message;
  }

  async function lancerIA() {
    const instruction = champIA.value.trim();
    const err = $("#ia-saisie-erreur");
    if (instruction.length < 5) { err.textContent = "Décrivez la modification souhaitée (au moins 5 caractères)."; err.hidden = false; champIA.focus(); return; }
    err.hidden = true; derniereDemande = instruction;
    etape("attente"); progression(5, "Préparation de la demande…");
    let data;
    try { data = await appel(cfg.urls.proposer, enVisuel() ? { instruction, modele: visuel.lireModele() } : { instruction, code: editeur.valeur() }); }
    catch { data = { ok: false, erreur: "Serveur injoignable. Vérifiez votre connexion puis réessayez." }; }
    if (!data.ok) { montrerErreur(data.erreur); return; }
    tacheEnCours = data.tache;
    suivre(data.tache);
  }
  function suivre(tache) {
    arreterSuivi();
    interrogation = setTimeout(async () => {
      if (tacheEnCours !== tache) return;
      let data;
      try { data = await appel(cfg.urls.proposition.replace("TACHE", tache), undefined, "GET"); }
      catch { data = { ok: false, erreur: "Connexion perdue pendant l'attente de l'IA." }; }
      if (tacheEnCours !== tache) return;
      if (!data.ok) { montrerErreur(data.erreur); return; }
      if (data.statut === "en_cours") { progression(data.pourcentage, data.message); suivre(tache); return; }
      if (data.statut === "erreur") { montrerErreur(data.erreur); return; }
      if (data.statut === "terminee") { proposition = data.proposition; montrerApercu(); return; }
      montrerErreur("La demande a été annulée.");
    }, 700);
  }

  const NOMS_TYPE = { class: "classe", interface: "interface", abstract: "classe abstraite", enum: "énumération", note: "note", actor: "acteur", usecase: "cas d'utilisation", boundary: "système" };
  const NOMS_REL = { association: "association", heritage: "héritage", realisation: "réalisation", composition: "composition", agregation: "agrégation", dependance: "dépendance", include: "include", extend: "extend", note: "note" };
  function ligne(classe, signe, texte, detail) {
    const li = document.createElement("li"); li.className = `ia-diff ia-diff-${classe}`;
    const s = document.createElement("span"); s.className = "ia-signe"; s.textContent = signe; s.setAttribute("aria-hidden", "true");
    const t = document.createElement("span"); t.className = "ia-diff-texte"; t.textContent = texte;
    li.append(s, t);
    if (detail && detail.length) { const d = document.createElement("small"); d.textContent = detail.join(" · "); t.append(document.createElement("br"), d); }
    return li;
  }
  const texteRel = (r) => `${r.de} → ${r.vers} (${NOMS_REL[r.type] || r.type}${r.label ? ` « ${r.label} »` : ""}${r.mult_de || r.mult_vers ? `, ${r.mult_de || "·"} / ${r.mult_vers || "·"}` : ""})`;
  function montrerApercu() {
    const zone = $("#ia-apercu"); zone.replaceChildren();
    const p = proposition;
    const resume = document.createElement("p"); resume.className = "ia-resume"; resume.textContent = p.resume || "Proposition de l'IA.";
    zone.append(resume);
    if (!p.modele) {
      const w = document.createElement("p"); w.className = "ia-alerte";
      w.textContent = `Le résultat ne peut pas être affiché dans l'éditeur visuel (${p.conversion_erreur || "syntaxe non prise en charge"}). Il s'ouvrira en mode code, sans perte.`;
      zone.append(w);
    }
    const d = p.diff;
    if (d) {
      const sections = [
        ["Ajoutés", "ajoute", "+", [...d.elements.ajoutes.map((e) => [`${e.nom} (${NOMS_TYPE[e.kind] || e.kind})`]), ...d.relations.ajoutees.map((r) => [texteRel(r)])]],
        ["Modifiés", "modifie", "~", [...d.elements.modifies.map((e) => [`${e.nom} (${NOMS_TYPE[e.kind] || e.kind})`, e.plus ? [...e.details, `+ ${e.plus} autre(s)`] : e.details]),
          ...d.relations.modifiees.map((r) => [texteRel(r), [`avant : ${NOMS_REL[r.avant.type] || r.avant.type}${r.avant.label ? ` « ${r.avant.label} »` : ""}, ${r.avant.mult_de || "·"} / ${r.avant.mult_vers || "·"}`]])]],
        ["Supprimés", "supprime", "−", [...d.elements.supprimes.map((e) => [`${e.nom} (${NOMS_TYPE[e.kind] || e.kind})`]), ...d.relations.supprimees.map((r) => [texteRel(r)])]],
      ];
      for (const [titre, classe, signe, lignes] of sections) {
        if (!lignes.length) continue;
        const h = document.createElement("h3"); h.className = `ia-diff-titre ia-diff-titre-${classe}`; h.textContent = `${titre} (${lignes.length})`;
        const ul = document.createElement("ul"); ul.className = "ia-diff-liste";
        lignes.forEach(([texte, detail]) => ul.append(ligne(classe, signe, texte, detail)));
        zone.append(h, ul);
      }
      if (!d.total) { const v = document.createElement("p"); v.textContent = "Aucune différence détectée dans le modèle (seul le code PlantUML change)."; zone.append(v); }
    }
    etape("apercu"); $("#ia-appliquer").focus();
  }

  async function appliquerIA() {
    if (!proposition || !tacheEnCours) return;
    const bouton = $("#ia-appliquer"); bouton.disabled = true;
    const corps = enVisuel() ? { avant: visuel.lireModele() } : { avant_code: editeur.valeur() };
    let data;
    try { data = await appel(cfg.urls.proposition.replace("TACHE", tacheEnCours) + "appliquer/", corps); }
    catch { data = { ok: false, erreur: "Serveur injoignable. Réessayez." }; }
    bouton.disabled = false;
    if (!data.ok) { montrerErreur(data.erreur); return; }
    tacheEnCours = null; proposition = null;
    arreterSuivi(); tiroirIA.close();
    appliquerEtatServeur(data);
    if (!tiroir.hidden) chargerVersions();
    champIA.value = "";
    const precedente = data.version_precedente;
    notifier(`Diagramme amélioré${data.resume ? " : " + data.resume : ""}`, "success", 9000, precedente ? {
      libelle: "Annuler",
      action: async () => {
        const r = await appel(cfg.urls.restaurer.replace("/0/", `/${precedente}/`), {});
        if (!r.ok) { notifier(r.erreur || "Annulation impossible", "error"); return; }
        appliquerEtatServeur(r); if (!tiroir.hidden) chargerVersions();
        notifier("Amélioration annulée", "info");
      },
    } : undefined);
  }

  $("#ed-btn-ia").addEventListener("click", ouvrirIA);
  $("#ia-lancer").addEventListener("click", lancerIA);
  $("#ia-appliquer").addEventListener("click", appliquerIA);
  $("#ia-reessayer").addEventListener("click", () => { champIA.value = derniereDemande || champIA.value; ouvrirIA(); lancerIA(); });
  $("#ia-modifier-demande").addEventListener("click", () => { tacheEnCours && appel(cfg.urls.proposition.replace("TACHE", tacheEnCours) + "annuler/", {}).catch(() => {}); tacheEnCours = null; proposition = null; ouvrirIA(); });
  $("#ia-annuler-attente").addEventListener("click", () => fermerIA());
  $$("[data-ia-fermer]", tiroirIA).forEach((b) => b.addEventListener("click", () => fermerIA()));
  tiroirIA.addEventListener("cancel", () => { arreterSuivi(); if (tacheEnCours) appel(cfg.urls.proposition.replace("TACHE", tacheEnCours) + "annuler/", {}).catch(() => {}); tacheEnCours = null; proposition = null; });
  tiroirIA.addEventListener("click", (e) => { if (e.target === tiroirIA) fermerIA(); });          // clic sur le fond
  champIA.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); lancerIA(); } });
}

/* ------------------------------------------------------------------ séparateur redimensionnable */
const principal = $("#ed-principal");
const sep = $("#ed-separateur");
const CLE_SPLIT = "smartprojects.editeur.split";
function fixerSplit(pct) {
  pct = Math.min(80, Math.max(20, pct));
  principal.style.setProperty("--ed-split", pct + "%");
  sep.setAttribute("aria-valuenow", Math.round(pct));
  localStorage.setItem(CLE_SPLIT, String(pct));
  if (!interagi && aUnRenduValide) ajuster();
}
sep.addEventListener("pointerdown", (e) => { sep.setPointerCapture(e.pointerId); sep.classList.add("actif"); });
sep.addEventListener("pointermove", (e) => {
  if (!sep.hasPointerCapture(e.pointerId)) return;
  const r = principal.getBoundingClientRect();
  fixerSplit(((e.clientX - r.left) / r.width) * 100);
});
sep.addEventListener("pointerup", () => sep.classList.remove("actif"));
sep.addEventListener("keydown", (e) => {
  const actuel = Number(sep.getAttribute("aria-valuenow")) || 50;
  if (e.key === "ArrowLeft") { fixerSplit(actuel - 3); e.preventDefault(); }
  if (e.key === "ArrowRight") { fixerSplit(actuel + 3); e.preventDefault(); }
});
const memo = parseFloat(localStorage.getItem(CLE_SPLIT));
if (memo) fixerSplit(memo);

/* ------------------------------------------------------------------ éditeur visuel : bascule visuel <-> code */
const vueVisuel = $("#ed-vue-visuel");
const vueCode = $("#ed-vue-code");
const ongletVisuel = $("#ed-onglet-visuel");
const ongletCode = $("#ed-onglet-code");
let bandeau = null;
function montrerBandeau(texte) {
  if (!bandeau) { bandeau = document.createElement("div"); bandeau.className = "dv-message"; bandeau.setAttribute("role", "alert"); vueCode.prepend(bandeau); }
  bandeau.textContent = texte; bandeau.hidden = !texte;
}
function afficherOnglets() {
  const v = mode === "visuel";
  vueVisuel.hidden = !v; vueCode.hidden = v;
  ongletVisuel.setAttribute("aria-selected", String(v)); ongletCode.setAttribute("aria-selected", String(!v));
  ongletVisuel.tabIndex = v ? 0 : -1; ongletCode.tabIndex = v ? -1 : 0;
  racine.dataset.mode = racine.dataset.mode; racine.dataset.vue = mode;
  racine.__menus?.synchroniser();
}
async function basculer(cible, { sansConversion = false } = {}) {
  if (cible === mode) return true;
  if (cible === "code") {
    if (!sansConversion && visuel) {
      const data = await appel(cfg.urls.modele_code, { modele: visuel.lireModele(), type: champType.value });
      if (!data.ok) { notifier(data.erreur || "Conversion impossible", "error"); return false; }
      silencieux = true; editeur.remplacer(data.code); silencieux = false;
    }
    mode = "code"; afficherOnglets();
    montrerBandeau("");
    actualiserApercu();
    return true;
  }
  if (!visuel) { notifier("L'éditeur visuel n'est pas disponible.", "error"); return false; }
  if (!sansConversion) {
    const data = await appel(cfg.urls.code_modele, { code: editeur.valeur(), type: champType.value, ancien: visuel.lireModele() });
    if (!data.ok) {
      const message = data.erreur || "Ce code ne peut pas être converti.";
      montrerBandeau(`Ce code ne peut pas être affiché dans l'éditeur visuel : ${message} Il reste modifiable ici, sans perte.`);
      notifier("Conversion en visuel impossible : le diagramme reste en mode code.", "warning");
      return false;
    }
    visuel.charger(data.modele);
  }
  mode = "visuel"; afficherOnglets(); montrerBandeau("");
  requestAnimationFrame(() => { visuel.redimensionner(); visuel.ajuster(); });
  return true;
}
ongletVisuel.addEventListener("click", () => basculer("visuel"));
ongletCode.addEventListener("click", () => basculer("code"));
[ongletVisuel, ongletCode].forEach((o) => o.addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") { (o === ongletVisuel ? ongletCode : ongletVisuel).click(); (o === ongletVisuel ? ongletCode : ongletVisuel).focus(); e.preventDefault(); }
}));

async function demarrerVisuel() {
  try {
    const module = await import("./diagramme-visuel.js");
    visuel = module.creerVisuel({
      zone: $("#dv-corps"), canvas: $("#dv-canvas"), notifier, besoins: cfg.besoins_f || [],
      surChangement: () => { if (enVisuel()) auChangement(); },
    });
  } catch (erreur) {
    console.warn("Éditeur visuel indisponible, mode code :", erreur);
    visuel = null;
    ongletVisuel.disabled = true;
    return false;
  }
  racine.__visuel = visuel;
  $("#dv-annuler").addEventListener("click", () => { visuel.annuler(); visuel.focus(); });
  $("#dv-retablir").addEventListener("click", () => { visuel.retablir(); visuel.focus(); });
  $("#dv-zoom-plus").addEventListener("click", () => visuel.zoomer(1.25));
  $("#dv-zoom-moins").addEventListener("click", () => visuel.zoomer(1 / 1.25));
  $("#dv-ajuster").addEventListener("click", () => visuel.ajuster());
  $("#dv-organiser").addEventListener("click", () => { visuel.organiser(); notifier("Éléments réorganisés (Ctrl+Z pour annuler).", "success", 2500); });
  $("#dv-grille").addEventListener("click", (e) => e.currentTarget.setAttribute("aria-pressed", String(visuel.basculerGrille())));
  $("#dv-minimap-bouton").addEventListener("click", (e) => e.currentTarget.setAttribute("aria-pressed", String(visuel.basculerMinimap())));
  return true;
}

/* ------------------------------------------------------------------ démarrage */
async function demarrer() {
  const valeur = textarea.value;
  let adaptateur;
  try {
    const module = await import("./cm-adapter.js");
    textarea.hidden = true;
    adaptateur = await module.creerEditeur({ parent: $("#ed-cm"), valeur, surChangement: auChangement, surSauvegarde: () => sauver("manuel") });
  } catch (erreur) {
    console.warn("CodeMirror indisponible, repli sur une zone de texte :", erreur);
    adaptateur = adaptateurTexte(valeur, auChangement, () => sauver("manuel"));
    $("#ed-cm").hidden = true;
    notifier("Éditeur avancé indisponible : mode simple activé.", "info");
  }
  editeur = adaptateur;
  racine.dataset.editeur = adaptateur.nom;
  filtrerSnippets();
  const visuelOk = await demarrerVisuel();
  if (visuelOk && cfg.mode_initial === "visuel" && cfg.modele) {
    visuel.charger(cfg.modele);
    mode = "visuel";
    signatureEnregistree = JSON.stringify(visuel.lireModele());
  } else {
    mode = "code";
    if (cfg.conversion_erreur) montrerBandeau(`Ce diagramme ne peut pas être converti en éditeur visuel (${cfg.conversion_erreur}). Il est ouvert en mode code : rien n'est perdu.`);
  }
  afficherOnglets();
  try {
    const menus = await import("./editeur-menus.js");
    racine.__menus = menus.installerMenus({ racine, visuel, editeur: () => editeur, notifier });
  } catch (erreur) { console.warn("Barre de menus indisponible :", erreur); }
  if (mode === "visuel") requestAnimationFrame(() => { visuel.redimensionner(); visuel.ajuster(); });
  modifie = false;
  afficherEtat("ok", edition ? "Enregistré" : "Nouveau diagramme (non enregistré)");
  if (mode === "code") actualiserApercu();
  if (new URLSearchParams(location.search).get("historique") && edition) $("#ed-btn-versions").click();
}
demarrer();
