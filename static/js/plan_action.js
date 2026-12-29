/* Plan d'action : l'IA n'est appelée qu'après un clic. Rien n'est enregistré ni envoyé aux organisations. */
(function () {
    const ouvrir = document.getElementById("plan-ouvrir"), zone = document.getElementById("plan"), fenetre = document.getElementById("plan-fenetre");
    if (!ouvrir || !zone) return;
    const reduction = document.getElementById("plan-reduire"), refaire = document.getElementById("plan-refaire");
    let enCours = false;
    const jeton = zone.querySelector("[name=csrfmiddlewaretoken]").value;
    const DELAI = 120000;
    ouvrir.hidden = false;

    async function demander(url, champs) {
        const arret = new AbortController(), minuteur = setTimeout(function () { arret.abort(); }, DELAI);
        try {
            const reponse = await fetch(url, { method: "POST", headers: { "X-CSRFToken": jeton }, body: new URLSearchParams(champs || {}), signal: arret.signal });
            const donnees = await reponse.json();
            if (!reponse.ok) throw { texte: donnees.erreur };
            return donnees;
        } catch (e) {
            throw new Error(e.texte || "L'IA ne répond pas. Réessayez dans un instant.");
        } finally {
            clearTimeout(minuteur);
        }
    }
    function erreur(parent, texte, avant) {
        effacer(parent);
        const p = document.createElement("p");
        p.className = "alert alert-error plan-erreur";
        p.setAttribute("role", "alert");
        p.textContent = texte;
        parent.insertBefore(p, avant || null);
    }
    function effacer(parent) { parent.querySelectorAll(".plan-erreur").forEach(function (p) { p.remove(); }); }
    function occuper(bouton, texte) {
        const avant = Array.from(bouton.childNodes);
        bouton.disabled = true;
        bouton.replaceChildren(texte);
        return function () { bouton.disabled = false; bouton.replaceChildren(...avant); };
    }

    // Réduire garde une barre en bas à droite ; fermer retire la fenêtre. Dans les deux cas le plan et les brouillons restent en mémoire.
    function reduire(oui) {
        fenetre.classList.toggle("est-reduite", oui);
        const texte = oui ? "Agrandir" : "Réduire";
        reduction.setAttribute("aria-expanded", !oui);
        reduction.setAttribute("aria-label", texte + " le plan d'action");
        reduction.title = texte;
    }
    function fermer() { fenetre.hidden = true; ouvrir.focus(); }
    function afficher() {
        fenetre.hidden = false;
        reduire(false);
        document.getElementById("plan-titre").focus({ preventScroll: true });
        if (!enCours && !zone.querySelector(".plan-etapes")) plan();
    }

    async function plan() {
        if (enCours || zone.querySelector("[data-modifie]") && !confirm("Refaire le plan efface vos brouillons. Continuer ?")) return;
        enCours = true;
        refaire.hidden = true;
        const ancien = Array.from(zone.childNodes).filter(function (n) { return !(n.classList && n.classList.contains("plan-erreur")); });
        const attente = document.createElement("p");
        attente.className = "plan-attente";
        attente.textContent = "Analyse en cours…";
        zone.replaceChildren(attente);
        try {
            zone.innerHTML = (await demander(ouvrir.dataset.url)).html;
        } catch (e) {
            zone.replaceChildren(...ancien);          // le plan précédent, s'il existe, reste disponible
            erreur(zone, e.message, zone.firstChild);
        } finally {
            enCours = false;
            refaire.hidden = false;
        }
    }

    async function rediger(etape, bouton, autre) {
        const declencheur = etape.querySelector("[data-message]"), cadre = etape.querySelector(".plan-message");
        const objet = cadre.querySelector("[data-objet]"), texte = cadre.querySelector("[data-texte]");
        const liberer = occuper(bouton, "Rédaction…");
        effacer(etape);
        texte.readOnly = objet.readOnly = true;
        try {
            const r = await demander(declencheur.dataset.message, autre ? { relation: declencheur.dataset.relation, autre: 1 } : { relation: declencheur.dataset.relation });
            objet.value = r.objet;
            texte.value = r.message;
            delete cadre.dataset.modifie;
            montrer(etape, true);
            texte.setSelectionRange(0, 0);          // le message se lit depuis le début
            texte.focus();
        } catch (e) {
            erreur(etape, e.message);
            etape.querySelector(".plan-erreur").style.gridColumn = "1 / -1";
        } finally {
            texte.readOnly = objet.readOnly = false;
            liberer();
        }
    }
    function montrer(etape, visible) {
        etape.querySelector(".plan-message").hidden = !visible;
        etape.querySelector("[data-message]").setAttribute("aria-expanded", visible);
    }
    async function copier(etape, bouton) {
        const objet = etape.querySelector("[data-objet]"), texte = etape.querySelector("[data-texte]");
        try {
            await navigator.clipboard.writeText("Objet : " + objet.value + "\n\n" + texte.value);
            const liberer = occuper(bouton, "Copié");
            setTimeout(liberer, 1500);
        } catch (e) {
            texte.select();          // presse-papiers refusé : le texte est sélectionné, Ctrl+C suffit
        }
    }

    ouvrir.addEventListener("click", afficher);
    refaire.addEventListener("click", plan);
    reduction.addEventListener("click", function () { reduire(!fenetre.classList.contains("est-reduite")); });
    document.getElementById("plan-fermer").addEventListener("click", fermer);
    fenetre.addEventListener("keydown", function (e) { if (e.key === "Escape") fermer(); });
    zone.addEventListener("input", function (e) { const c = e.target.closest(".plan-message"); if (c) c.dataset.modifie = ""; });
    zone.addEventListener("click", function (e) {
        const b = e.target.closest("button"), etape = e.target.closest("li");
        if (!b || b.disabled) return;
        if (!etape) return;
        const cadre = etape.querySelector(".plan-message");
        if ("message" in b.dataset) {
            // Un brouillon déjà écrit se rouvre tel quel : pas de nouvel appel à l'IA
            if (etape.querySelector("[data-texte]").value) montrer(etape, cadre.hidden);
            else rediger(etape, b, false);
        } else if ("fermer" in b.dataset) {
            montrer(etape, false);
            etape.querySelector("[data-message]").focus();
        } else if ("regenerer" in b.dataset) {
            if (!("modifie" in cadre.dataset) || confirm("Régénérer remplace vos modifications. Continuer ?")) rediger(etape, b, true);
        } else if ("copier" in b.dataset) copier(etape, b);
    });
})();
