/* Éditeur de diagrammes façon draw.io : barre de menus, menu de zoom, bascules des panneaux,
   onglets du panneau Format, barre de pied et raccourcis. Ne fait que piloter les fonctions existantes
   (éditeur visuel maxGraph, éditeur de code, enregistrement, export, historique, IA). */

export function installerMenus({ racine, visuel, editeur, notifier = () => {} }) {
  const $ = (sel, ctx = racine) => ctx.querySelector(sel);
  const $$ = (sel, ctx = racine) => [...ctx.querySelectorAll(sel)];
  const enVisuel = () => !!visuel && racine.dataset.vue === "visuel";
  const cliquer = (sel) => { const b = $(sel); if (b && !b.disabled) b.click(); };
  const dansChamp = (e) => /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;

  /* ---------------------------------------------------------------- panneaux (formes, format) */
  function redimensionner() { if (visuel) requestAnimationFrame(() => visuel.redimensionner()); }
  function panneau(nom, afficher) {
    const classe = `dio-sans-${nom}`;
    const visible = afficher ?? racine.classList.contains(classe);
    racine.classList.toggle(classe, !visible);
    const bouton = $(`#dio-bascule-${nom}`);
    if (bouton) bouton.setAttribute("aria-pressed", String(visible));
    if (nom === "formes") { const c = $("#dio-opt-formes"); if (c) c.checked = visible; }
    try { localStorage.setItem(`sp-dio-${nom}`, visible ? "1" : "0"); } catch { /* stockage indisponible */ }
    redimensionner();
    return visible;
  }
  ["formes", "format"].forEach((nom) => {
    let memo = null;
    try { memo = localStorage.getItem(`sp-dio-${nom}`); } catch { /* stockage indisponible */ }
    if (memo === "0") panneau(nom, false);
    $(`#dio-bascule-${nom}`)?.addEventListener("click", () => panneau(nom));
  });

  const etatBouton = (sel) => $(sel)?.getAttribute("aria-pressed") === "true";
  function basculerOption(sel, valeur) { if (valeur === undefined || etatBouton(sel) !== valeur) cliquer(sel); synchroniser(); }

  /* ---------------------------------------------------------------- plein écran */
  function pleinEcran() {
    if (document.fullscreenElement) document.exitFullscreen?.();
    else racine.requestFullscreen?.().catch(() => notifier("Le plein écran n'est pas disponible dans ce navigateur.", "warning"));
  }
  document.addEventListener("fullscreenchange", () => {
    const actif = document.fullscreenElement === racine;
    $("#dio-plein-ecran")?.setAttribute("aria-pressed", String(actif));
    redimensionner();
  });
  $("#dio-plein-ecran")?.addEventListener("click", pleinEcran);

  /* ---------------------------------------------------------------- commandes */
  const zoomCode = { "zoom-plus": "#ed-zoom-in", "zoom-moins": "#ed-zoom-out", ajuster: "#ed-zoom-fit", "zoom-100": "#ed-zoom-100" };
  const commandes = {
    enregistrer: () => cliquer("#ed-enregistrer"),
    historique: () => cliquer("#ed-btn-versions"),
    ia: () => cliquer("#ed-btn-ia"),
    annuler: () => (enVisuel() ? (visuel.annuler(), visuel.focus()) : editeur()?.annuler()),
    retablir: () => (enVisuel() ? (visuel.retablir(), visuel.focus()) : editeur()?.retablir()),
    couper: () => { if (visuel.copier()) visuel.supprimer(); },
    copier: () => { if (visuel.copier()) notifier("Sélection copiée.", "info", 1500); },
    coller: () => visuel.coller(),
    dupliquer: () => visuel.dupliquer(),
    supprimer: () => visuel.supprimer(),
    tout: () => { visuel.toutSelectionner(); visuel.focus(); },
    rien: () => visuel.selectionner([]),
    formes: () => panneau("formes"),
    format: () => panneau("format"),
    grille: () => basculerOption("#dv-grille"),
    minimap: () => basculerOption("#dv-minimap-bouton"),
    "zoom-plus": () => (enVisuel() ? visuel.zoomer(1.25) : cliquer(zoomCode["zoom-plus"])),
    "zoom-moins": () => (enVisuel() ? visuel.zoomer(1 / 1.25) : cliquer(zoomCode["zoom-moins"])),
    "zoom-100": () => (enVisuel() ? visuel.zoomA(1) : cliquer(zoomCode["zoom-100"])),
    ajuster: () => (enVisuel() ? visuel.ajuster() : cliquer(zoomCode.ajuster)),
    "plein-ecran": pleinEcran,
    "vue-code": () => cliquer("#ed-onglet-code"),
    "vue-visuel": () => cliquer("#ed-onglet-visuel"),
    organiser: () => cliquer("#dv-organiser"),
    raccourcis: () => $("#dio-raccourcis")?.showModal?.(),
  };
  const besoinSelection = new Set(["couper", "copier", "dupliquer", "supprimer", "rien"]);
  function executer(nom) {
    const f = commandes[nom];
    if (!f) return;
    try { f(); } catch (erreur) { console.warn("Commande impossible :", nom, erreur); }
    synchroniser();
  }

  /* ---------------------------------------------------------------- état des entrées de menu */
  function synchroniser() {
    const v = enVisuel();
    const nbSel = v ? visuel.selection().length : 0;
    $$("[data-cmd]").forEach((b) => {
      const nom = b.dataset.cmd;
      let actif = true;
      if (b.hasAttribute("data-visuel") && !v) actif = false;
      if (besoinSelection.has(nom) && !nbSel) actif = false;
      if (nom === "vue-code") actif = racine.dataset.vue !== "code";
      if (nom === "vue-visuel") actif = !!visuel && racine.dataset.vue !== "visuel";
      if (nom === "annuler" && v) actif = visuel.peutAnnuler();
      if (nom === "retablir" && v) actif = visuel.peutRetablir();
      b.disabled = !actif;
      b.setAttribute("aria-disabled", String(!actif));
    });
    const coche = { formes: !racine.classList.contains("dio-sans-formes"), format: !racine.classList.contains("dio-sans-format"),
      grille: etatBouton("#dv-grille"), minimap: etatBouton("#dv-minimap-bouton") };
    $$("[role=menuitemcheckbox][data-cmd]").forEach((b) => b.setAttribute("aria-checked", String(!!coche[b.dataset.cmd])));
    const g = $("#dio-opt-grille"); if (g) g.checked = coche.grille;
    const m = $("#dio-opt-minimap"); if (m) m.checked = coche.minimap;
    const sup = $("#dio-supprimer"), dup = $("#dio-dupliquer");
    if (sup) sup.disabled = !nbSel;
    if (dup) dup.disabled = !nbSel;
    majInfos();
  }

  /* ---------------------------------------------------------------- barre de menus */
  const menus = $$(".dio-menu");
  const titres = menus.map((m) => $(".dio-menu-titre", m));
  let ouvert = null;
  const entrees = (liste) => $$("[role^=menuitem]", liste).filter((b) => !b.disabled && !b.hidden);
  function fermerMenus(rendreFocus = false) {
    if (!ouvert) return;
    const t = $(".dio-menu-titre", ouvert);
    $(".dio-menu-liste", ouvert).hidden = true;
    t.setAttribute("aria-expanded", "false");
    ouvert.classList.remove("est-ouvert");
    ouvert = null;
    if (rendreFocus) t.focus();
  }
  function ouvrirMenu(menu, focusPremier = false) {
    if (ouvert && ouvert !== menu) fermerMenus();
    fermerZoom();
    synchroniser();
    const liste = $(".dio-menu-liste", menu);
    liste.hidden = false;
    menu.classList.add("est-ouvert");
    $(".dio-menu-titre", menu).setAttribute("aria-expanded", "true");
    ouvert = menu;
    if (focusPremier) entrees(liste)[0]?.focus();
  }
  menus.forEach((menu, i) => {
    const titre = titres[i];
    const liste = $(".dio-menu-liste", menu);
    titre.addEventListener("click", (e) => { e.stopPropagation(); if (ouvert === menu) fermerMenus(); else ouvrirMenu(menu); });
    titre.addEventListener("pointerenter", () => { if (ouvert && ouvert !== menu) ouvrirMenu(menu); });
    titre.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") { e.preventDefault(); ouvrirMenu(menu, true); }
      else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        const j = (i + (e.key === "ArrowRight" ? 1 : -1) + menus.length) % menus.length;
        titres[j].focus(); if (ouvert) ouvrirMenu(menus[j]);
      } else if (e.key === "Escape") fermerMenus();
    });
    liste.addEventListener("click", (e) => {
      e.stopPropagation();
      const b = e.target.closest("[role^=menuitem]");
      if (!b || b.disabled) return;
      if (b.tagName === "A") return;               // lien « Fermer » : navigation normale
      fermerMenus();
      if (b.dataset.cmd) executer(b.dataset.cmd);  // les entrées data-export sont gérées par editeur.js
    });
    liste.addEventListener("keydown", (e) => {
      const items = entrees(liste);
      const k = items.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); items[(k + 1) % items.length]?.focus(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); items[(k - 1 + items.length) % items.length]?.focus(); }
      else if (e.key === "Home") { e.preventDefault(); items[0]?.focus(); }
      else if (e.key === "End") { e.preventDefault(); items[items.length - 1]?.focus(); }
      else if (e.key === "Escape") { e.preventDefault(); fermerMenus(true); }
      else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        const j = (i + (e.key === "ArrowRight" ? 1 : -1) + menus.length) % menus.length;
        ouvrirMenu(menus[j], true);
      } else if (e.key === "Tab") fermerMenus();
    });
  });

  /* ---------------------------------------------------------------- menu de zoom de la barre d'outils */
  const boutonZoom = $("#dio-zoom-menu"), listeZoom = $("#dio-zoom-liste");
  function fermerZoom() { if (listeZoom && !listeZoom.hidden) { listeZoom.hidden = true; boutonZoom.setAttribute("aria-expanded", "false"); } }
  boutonZoom?.addEventListener("click", (e) => {
    e.stopPropagation();
    fermerMenus();
    const afficher = listeZoom.hidden;
    listeZoom.hidden = !afficher;
    boutonZoom.setAttribute("aria-expanded", String(afficher));
    if (afficher) $("button", listeZoom)?.focus();
  });
  listeZoom?.addEventListener("click", (e) => {
    e.stopPropagation();
    const b = e.target.closest("[data-zoom]");
    if (!b || !visuel) return;
    fermerZoom();
    if (b.dataset.zoom === "ajuster") visuel.ajuster(); else visuel.zoomA(parseFloat(b.dataset.zoom));
    visuel.focus();
  });
  listeZoom?.addEventListener("keydown", (e) => {
    const items = $$("button", listeZoom), k = items.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); items[(k + 1) % items.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); items[(k - 1 + items.length) % items.length].focus(); }
    else if (e.key === "Escape") { e.preventDefault(); fermerZoom(); boutonZoom.focus(); }
  });

  document.addEventListener("click", () => { fermerMenus(); fermerZoom(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { fermerMenus(); fermerZoom(); } });

  /* ---------------------------------------------------------------- boutons [data-cmd] hors menus (panneau Diagramme) */
  $$("[data-cmd]").filter((b) => !b.closest(".dio-menu-liste")).forEach((b) => b.addEventListener("click", () => executer(b.dataset.cmd)));
  $("#dio-supprimer")?.addEventListener("click", () => { executer("supprimer"); visuel?.focus(); });
  $("#dio-dupliquer")?.addEventListener("click", () => { executer("dupliquer"); visuel?.focus(); });
  $("#dio-opt-grille")?.addEventListener("change", (e) => basculerOption("#dv-grille", e.target.checked));
  $("#dio-opt-minimap")?.addEventListener("change", (e) => basculerOption("#dv-minimap-bouton", e.target.checked));
  $("#dio-opt-formes")?.addEventListener("change", (e) => panneau("formes", e.target.checked));
  ["#dv-grille", "#dv-minimap-bouton", "#dv-annuler", "#dv-retablir"].forEach((sel) => $(sel)?.addEventListener("click", () => setTimeout(synchroniser, 0)));

  /* ---------------------------------------------------------------- panneau Format : onglets Format / Diagramme */
  const ongletFormat = $("#dio-onglet-format"), ongletDiagramme = $("#dio-onglet-diagramme");
  const panProps = $("#dv-props"), panDiagramme = $("#dio-diagramme");
  function ongletPanneau(diagramme) {
    if (!ongletFormat) return;
    ongletFormat.setAttribute("aria-selected", String(!diagramme)); ongletDiagramme.setAttribute("aria-selected", String(diagramme));
    ongletFormat.tabIndex = diagramme ? -1 : 0; ongletDiagramme.tabIndex = diagramme ? 0 : -1;
    panProps.hidden = diagramme; panDiagramme.hidden = !diagramme;
    if (diagramme) majInfos();
  }
  ongletFormat?.addEventListener("click", () => ongletPanneau(false));
  ongletDiagramme?.addEventListener("click", () => ongletPanneau(true));
  [ongletFormat, ongletDiagramme].forEach((o) => o?.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); const autre = o === ongletFormat ? ongletDiagramme : ongletFormat; autre.click(); autre.focus(); }
  }));

  /* ---------------------------------------------------------------- bibliothèque de formes : recherche */
  const recherche = $("#dio-recherche-formes");
  recherche?.addEventListener("input", () => {
    const q = recherche.value.trim().toLowerCase();
    let total = 0;
    $$(".dio-cat").forEach((cat) => {
      if (cat.hidden) return;
      let n = 0;
      $$(".dio-forme", cat).forEach((f) => {
        const ok = !q || (f.title + " " + f.textContent).toLowerCase().includes(q);
        f.classList.toggle("dio-masque", !ok); if (ok) n++;
      });
      cat.classList.toggle("dio-masque", !n);
      if (q && n) cat.open = true;
      total += n;
    });
    $("#dio-formes-vide").hidden = total > 0;
  });
  recherche?.addEventListener("keydown", (e) => { if (e.key === "Escape" && recherche.value) { e.stopPropagation(); recherche.value = ""; recherche.dispatchEvent(new Event("input")); } });

  /* ---------------------------------------------------------------- barre de pied : nombre d'éléments, sélection */
  function majInfos() {
    if (!visuel) return;
    const nE = visuel.nombreElements(), nR = visuel.nombreRelations(), nS = visuel.selection().length;
    const pl = (n, mot) => `${n} ${mot}${n > 1 ? "s" : ""}`;
    const base = `${pl(nE, "élément")} · ${pl(nR, "relation")}`;
    const info = $("#dio-pied-info"); if (info) info.textContent = nS ? `${base} · ${nS} sélectionné${nS > 1 ? "s" : ""}` : base;
    const stats = $("#dio-stats"); if (stats) stats.textContent = base;
  }

  if (visuel) {
    visuel.surSelection((sel) => { if (sel.length) ongletPanneau(false); synchroniser(); });
    let derniere = "";
    setInterval(() => {
      if (document.hidden || !enVisuel()) return;
      const sig = `${visuel.nombreElements()}/${visuel.nombreRelations()}/${visuel.peutAnnuler()}/${visuel.peutRetablir()}`;
      if (sig !== derniere) { derniere = sig; synchroniser(); }
    }, 500);
  }

  /* ---------------------------------------------------------------- raccourcis globaux */
  document.addEventListener("keydown", (e) => {
    if (e.defaultPrevented) return;
    const ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && e.shiftKey && e.key.toLowerCase() === "f") { e.preventDefault(); pleinEcran(); return; }
    if (!dansChamp(e) && !ctrl && e.key === "?") { e.preventDefault(); executer("raccourcis"); }
  });

  synchroniser();
  return { executer, synchroniser, panneau };
}
