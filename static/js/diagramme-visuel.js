/* Éditeur visuel de diagrammes (classes et cas d'utilisation), basé sur maxGraph (Apache-2.0, hébergé en local).
   Le modèle JSON est la source de vérité : ce module le charge dans un graphe, l'édite, puis le relit avec lireModele().
   Le code PlantUML est généré côté serveur à partir du modèle (ai/modele_diagramme.py). */
import {
  Graph, getDefaultPlugins, RubberBandHandler, UndoManager, Outline, InternalEvent, Point, Geometry,
} from "@maxgraph/core";

const FR_KINDS = { class: "Classe", interface: "Interface", abstract: "Classe abstraite", enum: "Énumération",
  actor: "Acteur", usecase: "Cas d'utilisation", boundary: "Système (frontière)", note: "Note" };
const FR_RELATIONS = {
  association: ["Association", "A — B"],
  heritage: ["Héritage", "A hérite de B"],
  realisation: ["Réalisation", "A implémente B"],
  composition: ["Composition", "A est composé de B"],
  agregation: ["Agrégation", "A agrège B"],
  dependance: ["Dépendance", "A dépend de B"],
  include: ["Inclusion « include »", "A inclut B"],
  extend: ["Extension « extend »", "A étend B"],
  note: ["Lien de note", "Note — élément"],
};
const RELATIONS_PAR_TYPE = {
  classe: ["association", "heritage", "realisation", "composition", "agregation", "dependance", "note"],
  usecase: ["association", "heritage", "include", "extend", "note"],
};
const VISIBILITES = ["+", "-", "#", "~"];
const GRILLE = 10;

const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const copie = (o) => JSON.parse(JSON.stringify(o));
const arrondi = (n, pas = 1) => Math.round(n / pas) * pas;

/* ------------------------------------------------------------------ rendu des éléments (étiquettes HTML) */
function ligneMembre(m) {
  return `<div class="dv-l">${esc(m.v)} ${esc(m.nom)}${m.type ? ` : ${esc(m.type)}` : ""}</div>`;
}
function ligneMethode(m) {
  return `<div class="dv-l">${esc(m.v)} ${esc(m.nom)}(${esc(m.params)})${m.retour ? ` : ${esc(m.retour)}` : ""}</div>`;
}
function etiquetteElement(el) {
  switch (el.kind) {
    case "class": case "interface": case "abstract": case "enum": {
      const stereo = { interface: "«interface»", abstract: "«abstract»", enum: "«enumeration»" }[el.kind];
      const nom = `<div class="dv-nom${el.kind === "abstract" ? " dv-abstrait" : ""}">${esc(el.nom || "(sans nom)")}</div>`;
      const entete = `<div class="dv-ent">${stereo ? `<div class="dv-stereo">${stereo}</div>` : ""}${nom}</div>`;
      const sections = el.kind === "enum"
        ? `<div class="dv-sec">${(el.valeurs || []).map((v) => `<div class="dv-l">${esc(v)}</div>`).join("")}</div>`
        : `<div class="dv-sec">${(el.attributs || []).filter((a) => a.nom).map(ligneMembre).join("")}</div>` +
          `<div class="dv-sec">${(el.methodes || []).filter((m) => m.nom).map(ligneMethode).join("")}</div>`;
      return `<div class="dv-cls">${entete}${sections}</div>`;
    }
    case "boundary": return `<div class="dv-front">${esc(el.nom || "Système")}</div>`;
    case "note": return `<div class="dv-note">${esc(el.texte || "Note").replace(/\n/g, "<br>")}</div>`;
    case "usecase": {
      const n = (el.besoins || []).length;
      return `<div class="dv-txt dv-cas"><span>${esc(el.nom || "(sans nom)")}${n ? `<small class="dv-liens" title="Besoins fonctionnels couverts">${n} BF</small>` : ""}</span></div>`;
    }
    default: return `<div class="dv-txt">${esc(el.nom || "(sans nom)")}</div>`;
  }
}
function etiquetteRelation(r) {
  let label = r.label || "";
  if (r.type === "include") label = "«include»";
  else if (r.type === "extend") label = "«extend»";
  // seul le nom de la relation est au milieu ; les multiplicités sont posées aux extrémités (voir majMultiplicites)
  if (!label) return "";
  return `<div class="dv-rel"><span>${esc(label)}</span></div>`;
}

const LARGEUR_CAR = 7.2;
function tailleMini(el) {
  switch (el.kind) {
    case "class": case "interface": case "abstract": case "enum": {
      const lignes = el.kind === "enum" ? [el.valeurs || []] : [el.attributs || [], el.methodes || []];
      const textes = [el.nom || "", ...(el.kind === "enum" ? el.valeurs || [] : [
        ...(el.attributs || []).map((a) => `+ ${a.nom} : ${a.type}`),
        ...(el.methodes || []).map((m) => `+ ${m.nom}(${m.params}) : ${m.retour}`)])];
      const w = Math.min(320, Math.max(150, Math.ceil(Math.max(...textes.map((t) => t.length)) * LARGEUR_CAR) + 28));
      const entete = el.kind === "class" ? 30 : 44;
      const h = entete + lignes.reduce((t, l) => t + Math.max(l.length, 0) * 18 + 14, 0);
      return { w: arrondi(w, GRILLE) + (w % GRILLE ? GRILLE : 0), h: Math.max(h, entete + 14 * lignes.length) };
    }
    case "actor": return { w: 50, h: 80 };
    case "usecase": {
      const n = (el.nom || "").length * LARGEUR_CAR;
      const w = Math.min(220, Math.max(150, Math.ceil(n) + 50));
      const lignes = Math.max(1, Math.ceil(n / (w - 60)));
      return { w, h: Math.max(64, 36 + lignes * 17) };
    }
    case "boundary": return { w: 340, h: 280 };
    default: return { w: 170, h: Math.max(60, 30 + ((el.texte || "").split("\n").length) * 18) };
  }
}

/* ------------------------------------------------------------------ couleurs (suivent le thème clair / sombre) */
function couleurs() {
  const cs = getComputedStyle(document.documentElement);
  const v = (n, d) => (cs.getPropertyValue(n) || "").trim() || d;
  return {
    surface: v("--surface", "#fff"), encre: v("--ink", "#1b1d21"), trait: v("--line-strong", "#999"),
    accent: v("--accent", "#1f5c4a"), accentDoux: v("--accent-soft", "#e7efeb"), doux: v("--surface-2", "#faf9f6"),
    muted: v("--muted", "#666"), note: v("--ochre-soft", "#f5ecdc"), ocre: v("--ochre", "#8a5710"),
  };
}
function definirStyles(graph) {
  const c = couleurs();
  const feuille = graph.getStylesheet();
  const base = { fontFamily: "Inter, system-ui, sans-serif", fontSize: 12, fontColor: c.encre, strokeColor: c.trait, strokeWidth: 1.25, fillColor: c.surface };
  const put = (nom, s) => feuille.putCellStyle(nom, { ...base, ...s });
  const classe = { shape: "rectangle", rounded: true, arcSize: 6, absoluteArcSize: true, whiteSpace: "wrap", overflow: "fill", verticalAlign: "top", align: "left", spacing: 0 };
  put("class", classe);
  put("interface", { ...classe, strokeColor: c.accent });
  put("abstract", classe);
  put("enum", { ...classe, strokeColor: c.ocre });
  put("actor", { shape: "actor", verticalLabelPosition: "bottom", verticalAlign: "top", whiteSpace: "wrap", strokeColor: c.accent, fillColor: c.accentDoux, strokeWidth: 1.5 });
  put("usecase", { shape: "ellipse", perimeter: "ellipsePerimeter", whiteSpace: "wrap", overflow: "fill", verticalAlign: "top", align: "left", fillColor: c.accentDoux, strokeColor: c.accent });
  put("boundary", { shape: "rectangle", rounded: true, arcSize: 8, absoluteArcSize: true, fillColor: "none", dashed: true, dashPattern: "6 4", verticalAlign: "top", overflow: "fill", strokeColor: c.trait, strokeWidth: 1.5, movable: true });
  put("note", { shape: "rectangle", whiteSpace: "wrap", overflow: "fill", fillColor: c.note, strokeColor: c.ocre, verticalAlign: "top", align: "left" });
  const arete = { labelBackgroundColor: c.surface, strokeColor: c.muted, strokeWidth: 1.4, endArrow: "none", startArrow: "none", endSize: 11, startSize: 13, fillColor: "none" };
  const creux = { endFillColor: c.surface, startFillColor: c.surface, endFill: false, startFill: false };
  put("rel-association", arete);
  put("rel-association-orientee", { ...arete, endArrow: "open", endSize: 9 });
  put("rel-heritage", { ...arete, endArrow: "block", ...creux, endSize: 13 });
  put("rel-realisation", { ...arete, endArrow: "block", ...creux, endSize: 13, dashed: true });
  put("rel-composition", { ...arete, startArrow: "diamond", startFill: true, startFillColor: c.muted, startSize: 15 });
  put("rel-agregation", { ...arete, startArrow: "diamond", ...creux, startSize: 15 });
  put("rel-dependance", { ...arete, endArrow: "open", endSize: 9, dashed: true });
  put("rel-include", { ...arete, endArrow: "open", endSize: 9, dashed: true });
  put("rel-extend", { ...arete, endArrow: "open", endSize: 9, dashed: true });
  put("rel-note", { ...arete, dashed: true, strokeColor: c.ocre, strokeWidth: 1 });
}
const styleVertex = (kind) => ({ baseStyleNames: [kind] });
function styleRelation(r) {
  return { baseStyleNames: [r.type === "association" && r.oriente ? "rel-association-orientee" : `rel-${r.type}`] };
}

/* ------------------------------------------------------------------ module principal */
export function creerVisuel({ zone, canvas, surChangement, notifier = () => {}, besoins = [] }) {
  const $ = (sel, ctx = zone) => ctx.querySelector(sel);
  const $$ = (sel, ctx = zone) => [...ctx.querySelectorAll(sel)];
  const panneauProps = $("#dv-props");
  const calque = $("#dv-calque");
  let type = "classe";
  let chargement = false;

  const graph = new Graph(canvas, undefined, [...getDefaultPlugins(), RubberBandHandler]);
  const modele = graph.getDataModel();
  const vue = graph.getView();
  graph.setHtmlLabels(true);
  graph.isHtmlLabel = () => true;
  graph.setCellsEditable(false);
  graph.setConnectable(false);
  graph.setAllowDanglingEdges(false);
  graph.setDisconnectOnMove(false);
  graph.setCellsDisconnectable(false);
  graph.setCellsCloneable(false);
  graph.setGridEnabled(true);
  graph.setGridSize(GRILLE);
  graph.setDropEnabled(true);
  graph.setTooltips?.(false);
  graph.setPanning?.(false);
  graph.isValidDropTarget = (cell) => !!cell && cell.isVertex() && cell.value?.kind === "boundary";
  graph.isCellResizable = (cell) => cell.isVertex() && cell.value?.kind !== "actor";
  graph.isCellFoldable = () => false;
  graph.convertValueToString = (cell) => {
    const v = cell.value;
    if (!v || typeof v !== "object") return "";
    return cell.isEdge() ? etiquetteRelation(v) : etiquetteElement(v);
  };
  try { const sh = graph.getPlugin("SelectionHandler"); if (sh) { sh.guidesEnabled = true; sh.cloneEnabled = false; } } catch { /* optionnel */ }
  const rubber = graph.getPlugin("RubberBandHandler");
  definirStyles(graph);

  const parentDefaut = () => graph.getDefaultParent();

  /* ---------------- historique annuler / rétablir */
  const historique = new UndoManager(200);
  const surEdition = (_s, evt) => { if (!chargement) historique.undoableEditHappened(evt.getProperty("edit")); };
  modele.addListener(InternalEvent.UNDO, surEdition);
  vue.addListener(InternalEvent.UNDO, surEdition);

  /* ---------------- identifiants et noms */
  function nouvelId(prefixe) {
    let n = 1;
    while (modele.getCell(`${prefixe}${n}`)) n += 1;
    return `${prefixe}${n}`;
  }
  function nomLibre(base) {
    const pris = new Set(elements().map((c) => c.value.nom));
    if (!pris.has(base)) return base;
    let n = 2;
    while (pris.has(`${base}${n}`)) n += 1;
    return `${base}${n}`;
  }
  function tous(cell = parentDefaut(), acc = []) {
    for (const enfant of cell.getChildren() || []) { acc.push(enfant); tous(enfant, acc); }
    return acc;
  }
  const elements = () => tous().filter((c) => c.isVertex() && c.value?.kind);
  const relations = () => tous().filter((c) => c.isEdge());

  /* ---------------- construction du graphe à partir du modèle */
  function creerSommet(el, parent, x, y) {
    const taille = tailleMini(el);
    const w = el.w || taille.w, h = el.h || taille.h;
    return graph.insertVertex({ id: el.id, parent, value: copie(el), position: [x, y], size: [w, h], style: styleVertex(el.kind) });
  }
  function creerArete(r, source, cible) {
    return graph.insertEdge({ id: r.id, parent: parentDefaut(), value: copie(r), source, target: cible, style: styleRelation(r) });
  }
  function charger(m, { organiserSiBesoin = true } = {}) {
    type = m.type;
    chargement = true;
    modele.beginUpdate();
    try {
      graph.removeCells(tous(), true);
      const sansPosition = [];
      const cellules = new Map();
      const ordre = [...m.elements].sort((a, b) => (a.kind === "boundary" ? -1 : 0) - (b.kind === "boundary" ? -1 : 0));
      for (const el of ordre) {
        const parent = el.parent && cellules.get(el.parent) ? cellules.get(el.parent) : parentDefaut();
        const posee = Number.isFinite(el.x) && Number.isFinite(el.y);
        const cell = creerSommet(el, parent, posee ? el.x : 0, posee ? el.y : 0);
        cellules.set(el.id, cell);
        if (posee) cell.__place = true; else sansPosition.push(cell);
      }
      for (const r of m.relations) {
        const a = cellules.get(r.de), b = cellules.get(r.vers);
        if (a && b) creerArete(r, a, b);
      }
      if (organiserSiBesoin && sansPosition.length) {
        // diagramme jamais positionné : mise en page complète ; sinon on ne déplace JAMAIS l'existant, on case les nouveaux éléments
        if (sansPosition.length === cellules.size) organiserCellules(false); else placerNouveaux(sansPosition);
      }
    } finally { modele.endUpdate(); chargement = false; }
    historique.clear();
    selectionner([]);
    construirePanneau();
    requestAnimationFrame(() => ajuster(false));
  }

  /* ---------------- lecture du modèle */
  function lireModele() {
    const els = elements().map((c) => {
      const g = c.getGeometry();
      const parent = c.getParent();
      const v = { ...copie(c.value), id: c.id };
      v.x = Math.round(g.x); v.y = Math.round(g.y); v.w = Math.round(g.width); v.h = Math.round(g.height);
      if (parent && parent !== parentDefaut() && parent.value?.kind === "boundary") v.parent = parent.id; else delete v.parent;
      return v;
    });
    els.sort((a, b) => (a.kind === "boundary" ? 0 : 1) - (b.kind === "boundary" ? 0 : 1));
    const rels = relations().filter((e) => e.source && e.target).map((e) => ({ ...copie(e.value), id: e.id, de: e.source.id, vers: e.target.id }));
    return { version: 1, type, elements: els, relations: rels };
  }

  /* ---------------- modifications (toujours annulables) */
  function changerValeur(cell, patch, { redimensionner = true } = {}) {
    const avant = cell.value;
    const apres = { ...copie(avant), ...patch };
    modele.beginUpdate();
    try {
      modele.setValue(cell, apres);
      if (cell.isVertex() && redimensionner) {
        const g = cell.getGeometry();
        const ancienMin = tailleMini(avant), nouveauMin = tailleMini(apres);
        const auto = Math.abs(g.height - ancienMin.h) < 4 && Math.abs(g.width - ancienMin.w) < 4;
        const nw = auto ? nouveauMin.w : Math.max(g.width, nouveauMin.w), nh = auto ? nouveauMin.h : Math.max(g.height, nouveauMin.h);
        if (nw !== g.width || nh !== g.height) {
          const ng = g.clone(); ng.width = nw; ng.height = nh; modele.setGeometry(cell, ng);
        }
      }
    } finally { modele.endUpdate(); }
    graph.refresh(cell);
  }
  function changerRelation(edge, patch) {
    const apres = { ...copie(edge.value), ...patch };
    modele.beginUpdate();
    try { modele.setValue(edge, apres); modele.setStyle(edge, styleRelation(apres)); } finally { modele.endUpdate(); }
    graph.refresh(edge);
  }

  function ajouterElement(kind, x, y, parent) {
    const el = { id: nouvelId("e"), kind, nom: "", attributs: [], methodes: [], valeurs: [], texte: "" };
    el.nom = { class: nomLibre("Classe"), interface: nomLibre("Interface"), abstract: nomLibre("ClasseAbstraite"), enum: nomLibre("Enumeration"),
      actor: nomLibre("Acteur"), usecase: nomLibre("Cas d'utilisation"), boundary: "Système", note: "" }[kind];
    if (kind === "note") el.texte = "Note";
    if (kind === "enum") el.valeurs = ["VALEUR1"];
    const t = tailleMini(el);
    let cible = parent || parentDefaut();
    let px = x - t.w / 2, py = y - t.h / 2;
    if (!parent && kind !== "boundary") {
      const sous = boundaryA(x, y);
      if (sous) cible = sous;
    }
    if (cible !== parentDefaut()) { const gb = cible.getGeometry(); px -= gb.x; py -= gb.y; }
    px = arrondi(Math.max(px, 0), GRILLE); py = arrondi(Math.max(py, 0), GRILLE);
    modele.beginUpdate();
    let cell;
    try {
      cell = creerSommet(el, cible, px, py);
      if (kind === "boundary") graph.orderCells(true, [cell]);
    } finally { modele.endUpdate(); }
    selectionner([cell]);
    return cell;
  }
  function boundaryA(x, y) {
    // x, y en coordonnées du graphe
    return elements().filter((c) => c.value.kind === "boundary").find((c) => {
      const g = c.getGeometry();
      return x >= g.x && x <= g.x + g.width && y >= g.y && y <= g.y + g.height;
    }) || null;
  }
  function ajouterRelation(source, cible, typeRel) {
    if (!source || !cible || source === cible) return null;
    const r = { id: nouvelId("r"), de: source.id, vers: cible.id, type: typeRel, label: "", mult_de: "", mult_vers: "", oriente: false };
    modele.beginUpdate();
    let edge;
    try { edge = creerArete(r, source, cible); } finally { modele.endUpdate(); }
    selectionner([edge]);
    return edge;
  }
  function supprimerSelection() {
    const cells = graph.getSelectionCells();
    if (!cells.length) return;
    graph.removeCells(cells, true);
  }

  /* ---------------- sélection */
  const selection = () => graph.getSelectionCells();
  function selectionner(cells) { graph.setSelectionCells(cells); }
  graph.getSelectionModel().addListener(InternalEvent.CHANGE, () => { construirePanneau(); majPoignees(); });

  /* ---------------- copier / coller / dupliquer */
  let presse = null;
  function copier() {
    const cells = selection().filter((c) => c.isVertex());
    if (!cells.length) return false;
    const ids = new Set(cells.map((c) => c.id));
    // les enfants d'une frontière copiée suivent leur parent
    for (const c of elements()) if (c.getParent() && ids.has(c.getParent().id)) ids.add(c.id);
    const m = lireModele();
    presse = { elements: m.elements.filter((e) => ids.has(e.id)), relations: m.relations.filter((r) => ids.has(r.de) && ids.has(r.vers)) };
    return true;
  }
  function coller(decalage = 24) {
    if (!presse) return;
    const idMap = new Map();
    const nouveaux = [];
    modele.beginUpdate();
    try {
      for (const el of presse.elements) idMap.set(el.id, nouvelId("e"));
      const ordre = [...presse.elements].sort((a, b) => (a.kind === "boundary" ? -1 : 0) - (b.kind === "boundary" ? -1 : 0));
      const cellules = new Map();
      for (const el of ordre) {
        const copieEl = { ...copie(el), id: idMap.get(el.id) };
        const parentCopie = el.parent && cellules.get(el.parent);
        const parent = parentCopie || parentDefaut();
        if (!parentCopie) delete copieEl.parent;
        if (el.kind !== "boundary" && !["actor", "note"].includes(el.kind) && copieEl.nom) copieEl.nom = nomLibre(copieEl.nom);
        const x = parentCopie ? el.x : el.x + decalage, y = parentCopie ? el.y : el.y + decalage;
        const cell = creerSommet(copieEl, parent, x, y);
        cellules.set(el.id, cell);
        if (!parentCopie) nouveaux.push(cell);
        if (el.kind === "boundary") graph.orderCells(true, [cell]);
      }
      for (const r of presse.relations) {
        creerArete({ ...copie(r), id: nouvelId("r") }, cellules.get(r.de), cellules.get(r.vers));
      }
    } finally { modele.endUpdate(); }
    selectionner(nouveaux);
    presse.elements = presse.elements.map((e) => ({ ...e, x: (e.parent ? e.x : e.x + decalage), y: (e.parent ? e.y : e.y + decalage) }));
  }
  const dupliquer = () => { if (copier()) coller(); };

  /* ---------------- zoom, déplacement, ajustement */
  function zoomer(facteur, cx, cy) {
    const s = vue.scale, t = vue.translate;
    const r = canvas.getBoundingClientRect();
    cx ??= r.width / 2; cy ??= r.height / 2;
    const ns = Math.min(3, Math.max(0.15, s * facteur));
    vue.scaleAndTranslate(ns, t.x + cx / ns - cx / s, t.y + cy / ns - cy / s);
    majGrille(); majPoignees();
  }
  function ajuster(animer = true) {
    const cells = tous();
    const r = canvas.getBoundingClientRect();
    if (!cells.length || !r.width) { vue.scaleAndTranslate(1, 20, 20); majGrille(); return; }
    const b = graph.getGraphBounds();
    const s = vue.scale, t = vue.translate;
    const gx = b.x / s - t.x, gy = b.y / s - t.y, gw = b.width / s, gh = b.height / s;
    const marge = 48;
    const ns = Math.min(1.25, Math.max(0.15, Math.min((r.width - marge * 2) / gw, (r.height - marge * 2) / gh)));
    vue.scaleAndTranslate(ns, (r.width / ns - gw) / 2 - gx, (r.height / ns - gh) / 2 - gy);
    majGrille(); majPoignees();
  }
  function centreVisible() {
    const r = canvas.getBoundingClientRect();
    const s = vue.scale, t = vue.translate;
    return { x: r.width / 2 / s - t.x, y: r.height / 2 / s - t.y };
  }
  function pointGraphe(evt) {
    const r = canvas.getBoundingClientRect();
    return { x: (evt.clientX - r.left) / vue.scale - vue.translate.x, y: (evt.clientY - r.top) / vue.scale - vue.translate.y };
  }
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = canvas.getBoundingClientRect();
    zoomer(e.deltaY < 0 ? 1.1 : 1 / 1.1, e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });

  /* Déplacement de la vue : barre d'espace + glisser, bouton du milieu */
  let espace = false;
  let pan = null;
  const arreter = (e) => { e.stopImmediatePropagation(); e.preventDefault(); };
  ["mousedown", "pointerdown", "touchstart"].forEach((nom) => canvas.addEventListener(nom, (e) => {
    const bouton = e.button;
    if (!(espace || bouton === 1)) return;
    arreter(e);
    if (nom === "touchstart") return;
    if (e.type === "pointerdown" && !pan) {
      pan = { x: e.clientX, y: e.clientY, tx: vue.translate.x, ty: vue.translate.y };
      canvas.classList.add("dv-deplace");
      try { canvas.setPointerCapture(e.pointerId); } catch { /* ignore */ }
    } else if (e.type === "mousedown" && !pan) {
      pan = { x: e.clientX, y: e.clientY, tx: vue.translate.x, ty: vue.translate.y };
      canvas.classList.add("dv-deplace");
    }
  }, true));
  const deplacer = (e) => {
    if (!pan) return;
    vue.setTranslate(pan.tx + (e.clientX - pan.x) / vue.scale, pan.ty + (e.clientY - pan.y) / vue.scale);
    majGrille(); majPoignees();
  };
  const finDeplacement = () => { pan = null; canvas.classList.remove("dv-deplace"); };
  window.addEventListener("pointermove", deplacer);
  window.addEventListener("mousemove", deplacer);
  window.addEventListener("pointerup", finDeplacement);
  window.addEventListener("mouseup", finDeplacement);
  const surEspace = (actif) => {
    espace = actif;
    canvas.classList.toggle("dv-pan", actif);
    if (rubber) rubber.setEnabled(!actif);
  };
  zone.addEventListener("keyup", (e) => { if (e.code === "Space") surEspace(false); });
  window.addEventListener("blur", () => surEspace(false));

  /* ---------------- grille d'arrière-plan et minimap */
  function majGrille() {
    const pas = GRILLE * 2 * vue.scale;
    const zv = document.getElementById("dv-zoom-val"); if (zv) zv.textContent = `${Math.round(vue.scale * 100)} %`;
    canvas.style.backgroundSize = `${pas}px ${pas}px`;
    canvas.style.backgroundPosition = `${vue.translate.x * vue.scale}px ${vue.translate.y * vue.scale}px`;
  }
  vue.addListener(InternalEvent.SCALE_AND_TRANSLATE, () => { majGrille(); majPoignees(); });
  vue.addListener(InternalEvent.SCALE, () => { majGrille(); majPoignees(); });
  vue.addListener(InternalEvent.TRANSLATE, () => { majGrille(); majPoignees(); });
  let grilleActive = true;
  function basculerGrille() {
    grilleActive = !grilleActive;
    graph.setGridEnabled(grilleActive);
    canvas.classList.toggle("dv-sans-grille", !grilleActive);
    return grilleActive;
  }
  let minimap = null;
  function basculerMinimap(afficher) {
    const cadre = $("#dv-minimap");
    const visible = afficher ?? cadre.hidden;
    cadre.hidden = !visible;
    if (visible && !minimap) { minimap = new Outline(graph, cadre.querySelector(".dv-minimap-vue")); }
    if (visible && minimap) { try { minimap.update(true); } catch { /* ignore */ } }
    return visible;
  }

  /* ---------------- placement des nouveaux éléments (ex. ajoutés par l'IA) sans toucher à l'existant */
  function placerNouveaux(nouveaux) {
    const rels = relations().filter((e) => e.source && e.target);
    const rect = (c) => { const g = c.getGeometry(); return { x: g.x, y: g.y, w: g.width, h: g.height }; };
    const libre = (r, autres) => !autres.some((o) => r.x < o.x + o.w + 30 && r.x + r.w + 30 > o.x && r.y < o.y + o.h + 30 && r.y + r.h + 30 > o.y);
    // ceux qui ont un voisin déjà placé d'abord (leur voisin sert d'ancre), puis les autres
    const ancre = (c) => { for (const e of rels) { const v = e.source === c ? e.target : e.target === c ? e.source : null; if (v && v.__place && v.getParent() === c.getParent()) return v; } return null; };
    const ordre = [...nouveaux].sort((a, b) => (ancre(b) ? 1 : 0) - (ancre(a) ? 1 : 0));
    modele.beginUpdate();
    try {
      for (const c of ordre) {
        const parent = c.getParent();
        const freres = tous().filter((o) => o !== c && o.isVertex() && o.__place && o.getParent() === parent && o.getGeometry());
        const occupes = freres.map(rect);
        const g = c.getGeometry().clone();
        const t = { w: g.width, h: g.height };
        const v = ancre(c);
        const candidats = [];
        if (v) {
          const a = rect(v);
          for (let k = 0; k < 6; k += 1) {
            const d = k * 40;
            candidats.push({ x: a.x + d, y: a.y + a.h + 80 }, { x: a.x + a.w + 70, y: a.y + d }, { x: a.x - t.w - 70, y: a.y + d }, { x: a.x - d, y: a.y - t.h - 80 });
          }
        }
        const bas = occupes.reduce((m, o) => Math.max(m, o.y + o.h), 0);
        const gauche = occupes.length ? Math.min(...occupes.map((o) => o.x)) : 40;
        const droite = occupes.reduce((m, o) => Math.max(m, o.x + o.w), 0);
        const parLigne = Math.max(1, Math.floor(((droite - gauche) || 600) / (t.w + 60)));
        for (let k = 0; k < 40; k += 1) candidats.push({ x: gauche + (k % parLigne) * (t.w + 60), y: bas + 60 + Math.floor(k / parLigne) * (t.h + 60) });
        const choix = candidats.find((p) => p.x >= 0 && p.y >= 0 && libre({ x: p.x, y: p.y, w: t.w, h: t.h }, occupes)) || candidats[candidats.length - 1];
        g.x = arrondi(choix.x, GRILLE); g.y = arrondi(choix.y, GRILLE);
        modele.setGeometry(c, g);
        c.__place = true;
        if (parent && parent !== parentDefaut()) {                       // l'élément est dans une frontière : on l'agrandit si besoin
          const pg = parent.getGeometry().clone();
          pg.width = Math.max(pg.width, g.x + g.width + 30); pg.height = Math.max(pg.height, g.y + g.height + 30);
          modele.setGeometry(parent, pg);
        }
      }
    } finally { modele.endUpdate(); }
  }

  /* ---------------- organisation automatique */
  function organiserCellules(seulementSansPosition = false) {
    const els = elements();
    const places = new Map();
    const atelier = els.filter((c) => !c.getParent() || c.getParent() === parentDefaut());
    const rels = relations().filter((e) => e.source && e.target);
    const tailleDe = (c) => { const g = c.getGeometry(); return { w: g.width, h: g.height }; };
    const poser = (c, x, y) => places.set(c.id, { c, x, y });

    if (type === "usecase") {
      const acteurs = atelier.filter((c) => c.value.kind === "actor");
      const frontieres = atelier.filter((c) => c.value.kind === "boundary");
      const libres = atelier.filter((c) => c.value.kind === "usecase");
      const notes = atelier.filter((c) => c.value.kind === "note");
      acteurs.forEach((c, i) => poser(c, 40, 40 + i * 130));
      let x = acteurs.length ? 260 : 40;
      const grille = (cases, x0, y0, colonnes, ex, ey) => {
        let hauteur = 0, largeur = 0;
        cases.forEach((c, i) => {
          const t = tailleDe(c), col = i % colonnes, lig = Math.floor(i / colonnes);
          poser(c, x0 + col * (ex), y0 + lig * ey);
          hauteur = Math.max(hauteur, lig * ey + t.h); largeur = Math.max(largeur, col * ex + t.w);
        });
        return { hauteur, largeur };
      };
      for (const f of frontieres) {
        const enfants = els.filter((c) => c.getParent() === f && c.value.kind === "usecase");
        const colonnes = enfants.length > 6 ? 3 : 2;
        const dims = grille(enfants, 30, 50, colonnes, 260, 100);
        const g = f.getGeometry();
        poser(f, x, 20);
        places.get(f.id).w = Math.max(g.width, dims.largeur + 60); places.get(f.id).h = Math.max(g.height, dims.hauteur + 80);
        x += places.get(f.id).w + 40;
      }
      const dimsLibres = grille(libres, x, 40, 2, 260, 100);
      notes.forEach((c, i) => poser(c, x + dimsLibres.largeur + 40, 40 + i * 100));
    } else {
      const classes = atelier.filter((c) => c.value.kind !== "note");
      const notes = atelier.filter((c) => c.value.kind === "note");
      const ids = new Set(classes.map((c) => c.id));
      // niveaux : le « parent » (héritage / réalisation) et le « tout » (composition, agrégation) sont placés au-dessus
      const dessus = new Map(classes.map((c) => [c.id, new Set()]));
      for (const e of rels) {
        const t = e.value.type;
        if (!ids.has(e.source.id) || !ids.has(e.target.id)) continue;
        if (t === "heritage" || t === "realisation") dessus.get(e.source.id).add(e.target.id);
        else if (t === "composition" || t === "agregation") dessus.get(e.target.id).add(e.source.id);
        else if (t !== "note") dessus.get(e.target.id).add(e.source.id);
      }
      const niveau = new Map();
      const visite = new Set();
      const calc = (id, pile = new Set()) => {
        if (niveau.has(id)) return niveau.get(id);
        if (pile.has(id)) return 0;
        pile.add(id);
        let n = 0;
        for (const p of dessus.get(id)) n = Math.max(n, calc(p, pile) + 1);
        pile.delete(id); niveau.set(id, n); visite.add(id);
        return n;
      };
      classes.forEach((c) => calc(c.id));
      const rangs = [];
      classes.forEach((c) => { const n = niveau.get(c.id) || 0; (rangs[n] ||= []).push(c); });
      const voisins = (c) => rels.filter((e) => e.source === c || e.target === c).map((e) => (e.source === c ? e.target : e.source));
      for (let passe = 0; passe < 3; passe += 1) {
        for (let n = 1; n < rangs.length; n += 1) {
          const pos = new Map(rangs[n - 1].map((c, i) => [c.id, i]));
          const score = (c) => { const v = voisins(c).filter((x) => pos.has(x.id)).map((x) => pos.get(x.id)); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : 1e6; };
          rangs[n].sort((a, b) => score(a) - score(b));
        }
      }
      const largeurRang = (r) => r.reduce((t, c) => t + tailleDe(c).w + 60, -60);
      const maxL = Math.max(...rangs.filter(Boolean).map(largeurRang), 0);
      let y = 40;
      rangs.filter(Boolean).forEach((rang) => {
        let x = 40 + (maxL - largeurRang(rang)) / 2, hMax = 0;
        rang.forEach((c) => { const t = tailleDe(c); poser(c, x, y); x += t.w + 60; hMax = Math.max(hMax, t.h); });
        y += hMax + 90;
      });
      notes.forEach((c, i) => poser(c, 40 + maxL + 80, 40 + i * 110));
    }
    modele.beginUpdate();
    try {
      for (const { c, x, y, w, h } of places.values()) {
        if (seulementSansPosition && c.__place) continue;
        const g = c.getGeometry().clone();
        g.x = arrondi(x, GRILLE); g.y = arrondi(y, GRILLE);
        if (w) g.width = w;
        if (h) g.height = h;
        modele.setGeometry(c, g);
      }
    } finally { modele.endUpdate(); }
  }
  function organiser() { organiserCellules(false); ajuster(); }

  /* ---------------- poignées de connexion (glisser depuis un point d'ancrage) */
  const poignees = $$(".dv-poignee", calque);
  let cibleSurvol = null;
  let liaison = null;       // { source, ligne }
  const connectable = (c) => c && c.isVertex() && c.value?.kind && c.value.kind !== "boundary";
  function cellulePrincipale() {
    if (connectable(cibleSurvol)) return cibleSurvol;
    const s = selection();
    return s.length === 1 && connectable(s[0]) ? s[0] : null;
  }
  /* ---------------- multiplicités aux deux extrémités de chaque relation (norme UML) :
     mult_de près de la classe source, mult_vers près de la classe cible, de part et d'autre du trait */
  const couche = document.createElement("div");
  couche.className = "dv-mults"; couche.setAttribute("aria-hidden", "true");
  calque.appendChild(couche);
  const bouts = new Map();
  let signatureMult = "";
  function majMultiplicites() {
    const calculs = [];
    for (const e of relations()) {
      const r = e.value;
      if (!r || (!r.mult_de && !r.mult_vers)) continue;
      const st = vue.getState(e);
      const pts = st && st.absolutePoints ? st.absolutePoints.filter(Boolean) : [];
      if (pts.length < 2) continue;
      if (r.mult_de) calculs.push([`${e.id}:de`, r.mult_de, pts[0], pts[1]]);
      if (r.mult_vers) calculs.push([`${e.id}:vers`, r.mult_vers, pts[pts.length - 1], pts[pts.length - 2]]);
    }
    const sig = calculs.map(([k, t, p, q]) => `${k}|${t}|${Math.round(p.x)},${Math.round(p.y)},${Math.round(q.x)},${Math.round(q.y)}`).join(";");
    if (sig === signatureMult) return;
    signatureMult = sig;
    const vus = new Set();
    for (const [cle, texte, p, q] of calculs) {
      vus.add(cle);
      let el = bouts.get(cle);
      if (!el) { el = document.createElement("span"); el.className = "dv-mult-bout"; couche.appendChild(el); bouts.set(cle, el); }
      if (el.textContent !== texte) el.textContent = texte;
      const dx = q.x - p.x, dy = q.y - p.y, n = Math.hypot(dx, dy) || 1, ux = dx / n, uy = dy / n;
      let nx = -uy, ny = ux;
      if (ny > 0.01 || (Math.abs(ny) <= 0.01 && nx < 0)) { nx = -nx; ny = -ny; }       // le texte se place plutôt au-dessus / à droite du trait
      const avance = Math.min(24, n / 4) + 6;
      el.style.transform = `translate(${p.x + ux * avance + nx * 13}px, ${p.y + uy * avance + ny * 13}px) translate(-50%, -50%)`;
    }
    for (const [cle, el] of bouts) if (!vus.has(cle)) { el.remove(); bouts.delete(cle); }
  }
  (function boucleMultiplicites() { try { majMultiplicites(); } catch { /* le graphe est en cours de reconstruction */ } requestAnimationFrame(boucleMultiplicites); })();

  function majPoignees() {
    if (liaison) return;
    const c = cellulePrincipale();
    const etat = c && vue.getState(c);
    if (!etat) { poignees.forEach((p) => { p.hidden = true; }); return; }
    const pos = { haut: [etat.x + etat.width / 2, etat.y - 14], bas: [etat.x + etat.width / 2, etat.y + etat.height + 14],
      gauche: [etat.x - 14, etat.y + etat.height / 2], droite: [etat.x + etat.width + 14, etat.y + etat.height / 2] };
    poignees.forEach((p) => { const [x, y] = pos[p.dataset.cote]; p.style.left = `${x}px`; p.style.top = `${y}px`; p.hidden = false; });
  }
  graph.addMouseListener({
    mouseDown() {}, mouseUp() {},
    mouseMove(_s, me) {
      if (liaison || pan) return;
      const c = me.getCell();
      const cible = c && c.isEdge() ? null : c;
      if (cible) { clearTimeout(oubli); if (cible !== cibleSurvol) { cibleSurvol = cible; majPoignees(); } }
      else if (cibleSurvol && !oubli) planifierOubli();
    },
  });
  // le survol est conservé un court instant : les poignées sont à l'extérieur de l'élément, il faut pouvoir les atteindre
  let oubli = 0;
  function planifierOubli() {
    oubli = setTimeout(() => { oubli = 0; if (!liaison) { cibleSurvol = null; majPoignees(); } }, 450);
  }
  canvas.addEventListener("mouseleave", () => { if (cibleSurvol && !oubli) planifierOubli(); });
  poignees.forEach((p) => {
    p.addEventListener("pointerenter", () => { clearTimeout(oubli); oubli = 0; });
    p.addEventListener("pointerleave", () => { if (!liaison && cibleSurvol && !oubli) planifierOubli(); });
    p.addEventListener("pointerdown", (e) => {
      const source = cellulePrincipale();
      if (!source) return;
      e.preventDefault(); e.stopPropagation();
      p.setPointerCapture(e.pointerId);
      const ligne = $("#dv-ligne");
      ligne.hidden = false;
      liaison = { source, ligne, depart: { x: parseFloat(p.style.left), y: parseFloat(p.style.top) } };
      canvas.classList.add("dv-liaison");
      tracerLiaison(e);
    });
    p.addEventListener("pointermove", (e) => { if (liaison) tracerLiaison(e); });
    p.addEventListener("pointerup", (e) => {
      if (!liaison) return;
      const { source, ligne } = liaison;
      ligne.hidden = true; liaison = null; canvas.classList.remove("dv-liaison");
      const r = canvas.getBoundingClientRect();
      const cible = cellSousPoint(e.clientX - r.left, e.clientY - r.top);
      majPoignees();
      if (connectable(cible) && cible !== source) menuRelation(source, cible, e.clientX, e.clientY);
      else notifier("Déposez le lien sur un autre élément pour les relier.", "info");
    });
  });
  function tracerLiaison(e) {
    const r = canvas.getBoundingClientRect();
    const ligne = liaison.ligne;
    ligne.setAttribute("x1", liaison.depart.x); ligne.setAttribute("y1", liaison.depart.y);
    ligne.setAttribute("x2", e.clientX - r.left); ligne.setAttribute("y2", e.clientY - r.top);
    const cible = cellSousPoint(e.clientX - r.left, e.clientY - r.top);
    elements().forEach((c) => { const s = vue.getState(c); if (s?.shape?.node) s.shape.node.classList.remove("dv-cible"); });
    if (connectable(cible) && cible !== liaison.source) vue.getState(cible)?.shape?.node?.classList.add("dv-cible");
  }
  function cellSousPoint(px, py) {
    // du plus haut (dernier dessiné) au plus bas : les éléments prennent le pas sur la frontière qui les contient
    const candidats = elements().filter((c) => { const s = vue.getState(c); return s && px >= s.x && px <= s.x + s.width && py >= s.y && py <= s.y + s.height; });
    return candidats.reverse().find((c) => c.value.kind !== "boundary") || candidats[0] || null;
  }

  /* ---------------- menus flottants (type de relation, menu contextuel) */
  const menu = $("#dv-menu");
  function ouvrirMenu(titre, entrees, clientX, clientY) {
    menu.innerHTML = "";
    if (titre) { const t = document.createElement("div"); t.className = "dv-menu-titre"; t.textContent = titre; menu.append(t); }
    for (const e of entrees) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "dv-menu-item";
      b.innerHTML = `<span>${esc(e.label)}</span>${e.aide ? `<small>${esc(e.aide)}</small>` : ""}`;
      b.addEventListener("click", () => { fermerMenu(); e.action(); });
      menu.append(b);
    }
    menu.hidden = false;
    const zr = canvas.parentElement.getBoundingClientRect();
    menu.style.left = `${Math.min(clientX - zr.left, zr.width - 230)}px`;
    menu.style.top = `${Math.min(clientY - zr.top, zr.height - 40 - entrees.length * 44)}px`;
    menu.querySelector("button")?.focus();
  }
  function fermerMenu() { menu.hidden = true; }
  document.addEventListener("pointerdown", (e) => { if (!menu.hidden && !menu.contains(e.target)) fermerMenu(); });
  menu.addEventListener("keydown", (e) => { if (e.key === "Escape") { fermerMenu(); canvas.focus(); } });
  function menuRelation(source, cible, x, y) {
    const types = RELATIONS_PAR_TYPE[type];
    ouvrirMenu(`${source.value.nom || "Note"} → ${cible.value.nom || "Note"} : type de relation`, types.map((t) => ({
      label: FR_RELATIONS[t][0], aide: FR_RELATIONS[t][1],
      action: () => { const e = ajouterRelation(source, cible, t); if (e) setTimeout(() => panneauProps.querySelector("input, select")?.focus(), 30); },
    })), x, y);
  }

  /* ---------------- édition du nom par double-clic */
  const editeurNom = $("#dv-edition");
  let enEdition = null;
  function renommer(cell) {
    if (!cell) return;
    const etat = vue.getState(cell);
    if (!etat) return;
    const v = cell.value;
    const champ = v.kind === "note" ? "texte" : (cell.isEdge() ? "label" : "nom");
    if (cell.isEdge() && ["include", "extend"].includes(v.type)) return;
    const multi = champ === "texte";
    const zoneSaisie = multi ? document.createElement("textarea") : document.createElement("input");
    zoneSaisie.className = "dv-edition-champ"; zoneSaisie.value = v[champ] || ""; zoneSaisie.setAttribute("aria-label", "Modifier le texte");
    editeurNom.innerHTML = ""; editeurNom.append(zoneSaisie); editeurNom.hidden = false;
    let x = etat.x, y = etat.y, w = etat.width, h = 30;
    if (cell.isEdge()) { const p = etat.absolutePoints; const a = p[0], b = p[p.length - 1]; x = (a.x + b.x) / 2 - 80; y = (a.y + b.y) / 2 - 14; w = 160; }
    else if (["class", "interface", "abstract", "enum"].includes(v.kind)) h = v.kind === "class" ? 30 : 44;
    else if (v.kind === "actor") { y = etat.y + etat.height; h = 28; }
    else if (v.kind === "boundary") h = 32;
    else if (multi) h = etat.height;
    else { y = etat.y + etat.height / 2 - 15; }
    Object.assign(editeurNom.style, { left: `${x}px`, top: `${y}px`, width: `${Math.max(w, 120)}px`, height: `${h}px` });
    zoneSaisie.focus(); zoneSaisie.select();
    enEdition = { cell, champ };
    let fini = false;
    const terminer = (valider) => {
      if (fini) return; fini = true;
      const val = zoneSaisie.value;
      editeurNom.hidden = true; editeurNom.innerHTML = ""; enEdition = null;
      if (valider && val !== (v[champ] || "")) {
        if (cell.isEdge()) changerRelation(cell, { [champ]: val.trim() }); else changerValeur(cell, { [champ]: champ === "nom" ? val.trim() : val });
        construirePanneau();
      }
      canvas.focus();
    };
    zoneSaisie.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.stopPropagation(); terminer(false); }
      else if (e.key === "Enter" && (!multi || e.ctrlKey)) { e.preventDefault(); terminer(true); }
    });
    zoneSaisie.addEventListener("blur", () => terminer(true));
  }
  graph.addListener(InternalEvent.DOUBLE_CLICK, (_s, evt) => {
    const cell = evt.getProperty("cell");
    if (cell) { evt.consume(); renommer(cell); }
  });

  /* ---------------- panneau de propriétés */
  function el(tag, attrs = {}, ...enfants) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") n.className = v; else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else if (v !== false && v !== null) n.setAttribute(k, v === true ? "" : v);
    }
    n.append(...enfants.flat().filter((x) => x !== null && x !== undefined));
    return n;
  }
  const champ = (libelle, controle) => el("label", { class: "dv-champ" }, el("span", {}, libelle), controle);
  const saisie = (valeur, surSaisie, attrs = {}) => { const i = el("input", { type: "text", value: valeur ?? "", autocomplete: "off", ...attrs }); i.addEventListener("input", () => surSaisie(i.value)); return i; };
  function liste(options, valeur, surChoix, attrs = {}) {
    const s = el("select", attrs);
    for (const [k, l] of options) s.append(el("option", { value: k, ...(k === valeur ? { selected: true } : {}) }, l));
    s.addEventListener("change", () => surChoix(s.value));
    return s;
  }
  function construirePanneau() {
    if (enEdition) return;
    panneauProps.innerHTML = "";
    const cells = selection();
    if (cells.length === 0) { panneauProps.append(vueGlobale()); return; }
    if (cells.length > 1) { panneauProps.append(vueMultiple(cells)); return; }
    const c = cells[0];
    panneauProps.append(c.isEdge() ? vueRelation(c) : vueElement(c));
  }
  function vueGlobale() {
    const nbE = elements().length, nbR = relations().length;
    return el("div", { class: "dv-props-vide" },
      el("h3", {}, "Propriétés"),
      el("p", { class: "muted small" }, `${nbE} élément${nbE > 1 ? "s" : ""} · ${nbR} relation${nbR > 1 ? "s" : ""}`),
      el("ul", { class: "dv-aide" },
        el("li", {}, "Glissez une forme depuis la bibliothèque (ou cliquez dessus)."),
        el("li", {}, "Survolez un élément puis tirez un des points bleus vers un autre élément pour créer une relation."),
        el("li", {}, "Double-clic : renommer. Suppr : supprimer."),
        el("li", {}, "Molette : zoom · Espace + glisser : déplacer la vue."),
        el("li", {}, "Ctrl+C / V / D : copier, coller, dupliquer · Ctrl+Z / Y : annuler, rétablir.")));
  }
  function vueMultiple(cells) {
    return el("div", { class: "dv-props-vide" }, el("h3", {}, `${cells.length} éléments sélectionnés`),
      el("div", { class: "dv-actions" },
        el("button", { type: "button", class: "btn btn-sm", onclick: dupliquer }, "Dupliquer"),
        el("button", { type: "button", class: "btn btn-sm btn-danger", onclick: supprimerSelection }, "Supprimer")),
      el("p", { class: "muted small" }, "Déplacez-les ensemble en glissant l'un d'eux."));
  }
  function lignesMembres(c, cle, vide, modeleLigne, colonnes) {
    const conteneur = el("div", { class: "dv-membres" });
    const rendre = () => {
      conteneur.innerHTML = "";
      (c.value[cle] || []).forEach((m, i) => {
        const maj = (patch) => { const liste_ = copie(c.value[cle]); liste_[i] = { ...liste_[i], ...patch }; changerValeur(c, { [cle]: liste_ }); };
        const ligne = el("div", { class: "dv-membre" },
          liste(VISIBILITES.map((v) => [v, v]), m.v, (v) => maj({ v }), { "aria-label": "Visibilité", title: "Visibilité : + public, - privé, # protégé, ~ paquet" }),
          ...colonnes.map(([prop, ph, aria]) => saisie(m[prop], (val) => maj({ [prop]: val }), { placeholder: ph, "aria-label": aria })),
          el("button", { type: "button", class: "dv-mini", "aria-label": "Supprimer cette ligne", title: "Supprimer", onclick: () => {
            const l = copie(c.value[cle]); l.splice(i, 1); changerValeur(c, { [cle]: l }); rendre(); } }, "×"));
        conteneur.append(ligne);
      });
      conteneur.append(el("button", { type: "button", class: "btn btn-sm dv-ajout", onclick: () => {
        changerValeur(c, { [cle]: [...(c.value[cle] || []), copie(modeleLigne)] }); rendre();
        conteneur.querySelectorAll(".dv-membre input")[(c.value[cle].length - 1) * colonnes.length]?.focus();
      } }, `+ ${vide}`));
    };
    rendre();
    return conteneur;
  }
  function vueElement(c) {
    const v = c.value;
    const kinds = type === "classe" ? ["class", "interface", "abstract", "enum", "note"] : ["actor", "usecase", "boundary", "note"];
    const f = el("div", { class: "dv-fiche" }, el("h3", {}, FR_KINDS[v.kind]));
    if (v.kind === "note") {
      const t = el("textarea", { rows: 4, "aria-label": "Texte de la note" }); t.value = v.texte || "";
      t.addEventListener("input", () => changerValeur(c, { texte: t.value }, { redimensionner: false }));
      f.append(champ("Texte", t));
    } else {
      f.append(champ("Nom", saisie(v.nom, (val) => changerValeur(c, { nom: val.trim() }, { redimensionner: true }), { "data-premier": "1" })));
    }
    if (["class", "interface", "abstract", "enum"].includes(v.kind)) {
      f.append(champ("Nature", liste(kinds.filter((k) => k !== "note").map((k) => [k, FR_KINDS[k]]), v.kind, (k) => {
        modele.beginUpdate();
        try { modele.setValue(c, { ...copie(c.value), kind: k }); modele.setStyle(c, styleVertex(k)); } finally { modele.endUpdate(); }
        graph.refresh(c); construirePanneau();
      })));
      if (v.kind === "enum") {
        const zoneVal = el("textarea", { rows: 4, "aria-label": "Valeurs de l'énumération" }); zoneVal.value = (v.valeurs || []).join("\n");
        zoneVal.addEventListener("input", () => changerValeur(c, { valeurs: zoneVal.value.split("\n").map((s) => s.replace(/[^\w]/g, "")).filter(Boolean) }));
        f.append(champ("Valeurs (une par ligne)", zoneVal));
      } else {
        f.append(el("h4", {}, "Attributs"), lignesMembres(c, "attributs", "Ajouter un attribut", { v: "-", nom: "", type: "" }, [["nom", "nom", "Nom de l'attribut"], ["type", "type", "Type de l'attribut"]]));
        f.append(el("h4", {}, "Méthodes"), lignesMembres(c, "methodes", "Ajouter une méthode", { v: "+", nom: "", params: "", retour: "" },
          [["nom", "nom", "Nom de la méthode"], ["params", "paramètres", "Paramètres"], ["retour", "retour", "Type de retour"]]));
      }
    }
    if (v.kind === "usecase") f.append(sectionBesoins(c));
    f.append(el("div", { class: "dv-actions" },
      el("button", { type: "button", class: "btn btn-sm", onclick: dupliquer }, "Dupliquer"),
      el("button", { type: "button", class: "btn btn-sm btn-danger", onclick: supprimerSelection }, "Supprimer")));
    return f;
  }
  /* Traçabilité : lier / délier ce cas d'utilisation à un ou plusieurs besoins fonctionnels */
  function sectionBesoins(c) {
    const zoneB = el("div", { class: "dv-trace" });
    const compte = el("span", { class: "dv-trace-compte" });
    const maj = () => { const n = (c.value.besoins || []).length; compte.textContent = n ? `${n} lié${n > 1 ? "s" : ""}` : "aucun"; };
    zoneB.append(el("h4", {}, "Besoins couverts ", compte));
    if (!besoins.length) {
      zoneB.append(el("p", { class: "muted small" }, "Ce projet n'a pas encore de besoin fonctionnel à lier."));
      maj(); return zoneB;
    }
    const liste = el("div", { class: "dv-besoins", role: "group", "aria-label": "Besoins fonctionnels couverts par ce cas" });
    if (besoins.length > 6) {
      const filtre = saisie("", (val) => {
        const q = val.trim().toLowerCase();
        [...liste.querySelectorAll(".dv-besoin")].forEach((l) => { l.hidden = !!q && !l.textContent.toLowerCase().includes(q); });
      }, { placeholder: "Filtrer les besoins…", "aria-label": "Filtrer les besoins", type: "search" });
      zoneB.append(filtre);
    }
    const choisis = new Set(c.value.besoins || []);
    for (const b of besoins) {
      const cb = el("input", { type: "checkbox" });
      cb.checked = choisis.has(b.id);
      cb.addEventListener("change", () => {
        const s = new Set(c.value.besoins || []);
        if (cb.checked) s.add(b.id); else s.delete(b.id);
        changerValeur(c, { besoins: [...s] }, { redimensionner: false });
        maj();
      });
      liste.append(el("label", { class: "dv-besoin", title: b.titre }, cb, el("span", { class: "tag tag-f" }, b.code), el("span", { class: "dv-besoin-titre" }, b.titre)));
    }
    zoneB.append(liste);
    maj();
    return zoneB;
  }
  function vueRelation(e) {
    const r = e.value;
    const nomDe = e.source?.value?.nom || "Note", nomVers = e.target?.value?.nom || "Note";
    const f = el("div", { class: "dv-fiche" }, el("h3", {}, "Relation"));
    f.append(el("p", { class: "dv-sens" }, el("strong", {}, nomDe), " → ", el("strong", {}, nomVers)));
    f.append(champ("Type", liste(RELATIONS_PAR_TYPE[type].map((t) => [t, FR_RELATIONS[t][0]]), r.type, (t) => { changerRelation(e, { type: t }); construirePanneau(); })));
    f.append(el("p", { class: "muted small" }, FR_RELATIONS[r.type][1].replace("A", nomDe).replace("B", nomVers)));
    if (!["include", "extend", "note"].includes(r.type)) f.append(champ("Libellé", saisie(r.label, (val) => changerRelation(e, { label: val.trim() }))));
    if (type === "classe" && !["heritage", "realisation", "note"].includes(r.type)) {
      f.append(el("div", { class: "dv-deux" },
        champ(`Multiplicité ${nomDe}`, saisie(r.mult_de, (val) => changerRelation(e, { mult_de: val.trim() }), { placeholder: "1, 0..*, 1..*" })),
        champ(`Multiplicité ${nomVers}`, saisie(r.mult_vers, (val) => changerRelation(e, { mult_vers: val.trim() }), { placeholder: "1, 0..*, 1..*" }))));
    }
    if (r.type === "association") {
      const cb = el("input", { type: "checkbox" }); cb.checked = !!r.oriente;
      cb.addEventListener("change", () => changerRelation(e, { oriente: cb.checked }));
      f.append(el("label", { class: "dv-case" }, cb, " Flèche (association orientée)"));
    }
    f.append(el("div", { class: "dv-actions" },
      el("button", { type: "button", class: "btn btn-sm", onclick: () => inverser(e) }, "Inverser le sens"),
      el("button", { type: "button", class: "btn btn-sm btn-danger", onclick: supprimerSelection }, "Supprimer")));
    return f;
  }
  function inverser(e) {
    modele.beginUpdate();
    try {
      const a = e.source, b = e.target;
      modele.setTerminal(e, b, true); modele.setTerminal(e, a, false);
      const r = e.value;
      modele.setValue(e, { ...copie(r), mult_de: r.mult_vers, mult_vers: r.mult_de });
    } finally { modele.endUpdate(); }
    graph.refresh(e); construirePanneau();
  }

  /* ---------------- palette (glisser-déposer ou clic) */
  $$("[data-ajout]").forEach((b) => {
    b.addEventListener("click", () => {
      const c = centreVisible();
      const decal = (elements().length % 8) * 36;
      ajouterElement(b.dataset.ajout, c.x + decal, c.y + decal);
      setTimeout(() => panneauProps.querySelector("[data-premier], textarea")?.select?.(), 30);
    });
    b.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/x-sp-element", b.dataset.ajout); e.dataTransfer.effectAllowed = "copy"; });
  });
  canvas.addEventListener("dragover", (e) => { if ([...e.dataTransfer.types].includes("text/x-sp-element")) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } });
  canvas.addEventListener("drop", (e) => {
    const kind = e.dataTransfer.getData("text/x-sp-element");
    if (!kind) return;
    e.preventDefault();
    const p = pointGraphe(e);
    ajouterElement(kind, p.x, p.y);
    canvas.focus();
  });

  /* ---------------- clavier */
  const dansChamp = (e) => /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;
  zone.addEventListener("keydown", (e) => {
    if (dansChamp(e)) return;
    const ctrl = e.ctrlKey || e.metaKey;
    const touche = e.key.toLowerCase();
    if (e.code === "Space" && !e.repeat) { surEspace(true); e.preventDefault(); return; }
    if (e.key === "Delete" || e.key === "Backspace") { supprimerSelection(); e.preventDefault(); }
    else if (ctrl && touche === "z" && !e.shiftKey) { annuler(); e.preventDefault(); }
    else if (ctrl && (touche === "y" || (touche === "z" && e.shiftKey))) { retablir(); e.preventDefault(); }
    else if (ctrl && touche === "c") { copier(); e.preventDefault(); }
    else if (ctrl && touche === "v") { coller(); e.preventDefault(); }
    else if (ctrl && touche === "x") { if (copier()) supprimerSelection(); e.preventDefault(); }
    else if (ctrl && touche === "d") { dupliquer(); e.preventDefault(); }
    else if (ctrl && touche === "a") { graph.setSelectionCells(elements()); e.preventDefault(); }
    else if (e.key === "Escape") { fermerMenu(); selectionner([]); }
    else if (e.key === "Enter" && selection().length === 1) { renommer(selection()[0]); e.preventDefault(); }
    else if (e.key.startsWith("Arrow") && selection().length) {
      const pas = e.shiftKey ? GRILLE : 1;
      const dx = { ArrowLeft: -pas, ArrowRight: pas }[e.key] || 0, dy = { ArrowUp: -pas, ArrowDown: pas }[e.key] || 0;
      graph.moveCells(selection().filter((c) => c.isVertex()), dx, dy);
      e.preventDefault();
    } else if (e.key === "+" || e.key === "=") zoomer(1.2);
    else if (e.key === "-") zoomer(1 / 1.2);
    else if (e.key === "0") ajuster();
  });
  canvas.tabIndex = 0;

  /* ---------------- notifications de changement */
  let minuterieChangement;
  modele.addListener(InternalEvent.CHANGE, () => {
    if (chargement) return;
    clearTimeout(minuterieChangement);
    minuterieChangement = setTimeout(() => { surChangement?.(); if (minimap && !$("#dv-minimap").hidden) { try { minimap.update(true); } catch { /* ignore */ } } }, 50);
    requestAnimationFrame(majPoignees);
  });

  /* ---------------- thème */
  new MutationObserver(() => { definirStyles(graph); graph.refresh(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

  const annuler = () => { fermerMenu(); historique.undo(); construirePanneau(); };
  const retablir = () => { fermerMenu(); historique.redo(); construirePanneau(); };

  return {
    graph, charger, lireModele, annuler, retablir, zoomer, ajuster, organiser, basculerGrille, basculerMinimap,
    supprimer: supprimerSelection, dupliquer, copier, coller, selectionner, selection,
    focus: () => canvas.focus(),
    redimensionner() { graph.refresh(); majGrille(); majPoignees(); },
    changerType(t) { type = t; },
    peutAnnuler: () => historique.canUndo(), peutRetablir: () => historique.canRedo(),
    nombreElements: () => elements().length,
    nombreRelations: () => relations().length,
    /* Barre de menus façon draw.io */
    echelle: () => vue.scale,
    zoomA(niveau) { zoomer(niveau / vue.scale); },
    toutSelectionner() { graph.setSelectionCells(elements()); },
    surSelection(fn) { graph.getSelectionModel().addListener(InternalEvent.CHANGE, () => fn(selection())); },
    basculerPan: surEspace,
    /* Rectangle écran d'un élément (tests et accessibilité) */
    boite(id) {
      const c = modele.getCell(id), e = c && vue.getState(c), r = canvas.getBoundingClientRect();
      return e ? { x: r.left + e.x, y: r.top + e.y, w: e.width, h: e.height } : null;
    },
    ids: () => elements().map((c) => c.id),
  };
}
