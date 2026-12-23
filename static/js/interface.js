/* SmartProjects — interactions d'interface (JavaScript natif, aucune dépendance)
   - menus « ⋯ » (actions secondaires)           - tiroir (création / modification rapide sans quitter la page)
   - suppression avec « Annuler » (toast)        - palette de commandes Ctrl+K, raccourci « / » vers la recherche
   - lignes de tableau cliquables                 Sans JavaScript, tous les liens restent de vrais liens (pages classiques). */
(function () {
    'use strict';
    var $ = function (s, r) { return (r || document).querySelector(s); };
    var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
    var csrf = function () { return window.spCsrf ? window.spCsrf() : ''; };
    var ICONES = {
        search: '<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>',
        nav: '<path d="m9 18 6-6-6-6"/>',
        plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
        sparkles: '<path d="M9.94 14.25 8 19l-1.94-4.75L1.5 12.5l4.56-1.75L8 6l1.94 4.75 4.56 1.75z"/><path d="M19 3v4"/><path d="M21 5h-4"/>',
        moon: '<path d="M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6 0 0 0 8.268 8.268c.344-.215.825-.004.803.401"/>'
    };
    function svg(nom) {
        return '<svg class="icone" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (ICONES[nom] || ICONES.nav) + '</svg>';
    }
    function saisie(el) { return !!el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable); }

    /* ---------------------------------------------------------------- menus « ⋯ » */
    function fermerMenus(sauf) {
        $$('[data-menu].ouvert').forEach(function (m) {
            if (m === sauf) return;
            m.classList.remove('ouvert');
            var l = $('.menu-liste', m); if (l) l.hidden = true;
            var b = $('[data-menu-bouton]', m); if (b) b.setAttribute('aria-expanded', 'false');
        });
    }
    function initMenus() {
        document.addEventListener('click', function (e) {
            var b = e.target.closest('[data-menu-bouton]');
            if (!b) { if (!e.target.closest('.menu-liste')) fermerMenus(); else fermerMenus(e.target.closest('[data-menu]')); return; }
            e.preventDefault();
            var m = b.closest('[data-menu]'), l = $('.menu-liste', m), ouvrir = l.hidden;
            fermerMenus(ouvrir ? m : null);
            l.hidden = !ouvrir; m.classList.toggle('ouvert', ouvrir); b.setAttribute('aria-expanded', String(ouvrir));
            if (ouvrir) { var p = $('a, button', l); if (p) p.focus(); }
        });
        document.addEventListener('keydown', function (e) {
            var m = e.target.closest && e.target.closest('[data-menu]');
            if (e.key === 'Escape') { var ouvert = $('[data-menu].ouvert'); if (ouvert) { var bt = $('[data-menu-bouton]', ouvert); fermerMenus(); if (bt) bt.focus(); } return; }
            if (!m || !m.classList.contains('ouvert')) return;
            var items = $$('.menu-liste a, .menu-liste button', m), i = items.indexOf(document.activeElement);
            if (e.key === 'ArrowDown') { items[(i + 1) % items.length].focus(); e.preventDefault(); }
            else if (e.key === 'ArrowUp') { items[(i - 1 + items.length) % items.length].focus(); e.preventDefault(); }
        });
    }

    /* ---------------------------------------------------------------- tiroir (formulaires rapides) */
    var tiroir = null;
    function creerTiroir() {
        if (tiroir) return tiroir;
        tiroir = document.createElement('dialog');
        tiroir.className = 'tiroir'; tiroir.setAttribute('aria-labelledby', 'tiroir-titre');
        tiroir.innerHTML = '<div class="tiroir-contenu" id="tiroir-contenu"></div>';
        document.body.appendChild(tiroir);
        tiroir.addEventListener('click', function (e) { if (e.target === tiroir) fermerTiroir(); });   // clic sur le fond
        tiroir.addEventListener('click', function (e) { if (e.target.closest('[data-tiroir-fermer]')) fermerTiroir(); });
        tiroir.addEventListener('cancel', function (e) { e.preventDefault(); fermerTiroir(); });
        tiroir.addEventListener('submit', function (e) {
            var f = e.target; if (!f.classList.contains('tiroir-form')) return;
            e.preventDefault(); envoyerTiroir(f);
        });
        tiroir.addEventListener('change', function (e) { if (e.target.id === 'id_type_besoin') majCategorie(); });
        return tiroir;
    }
    function fermerTiroir() {
        if (!tiroir || !tiroir.open) return;
        tiroir.classList.add('sortie');
        setTimeout(function () { tiroir.classList.remove('sortie'); tiroir.close(); if (declencheur && declencheur.focus) declencheur.focus(); }, 160);
    }
    function majCategorie() {
        var type = $('#id_type_besoin', tiroir), cat = $('#id_categorie', tiroir);
        if (type && cat) { var bloc = cat.closest('.field'); if (bloc) bloc.style.display = type.value === 'NF' ? '' : 'none'; }
    }
    var declencheur = null;
    function montrer(html) {
        var c = $('#tiroir-contenu', tiroir); c.innerHTML = html;
        majCategorie();
        var premier = $('input:not([type=hidden]), select, textarea', c); if (premier) { premier.focus(); if (premier.select) premier.select(); }
    }
    function ouvrirTiroir(url, lien) {
        creerTiroir(); declencheur = lien;
        $('#tiroir-contenu', tiroir).innerHTML = '<div class="tiroir-chargement" role="status">Chargement…</div>';
        if (!tiroir.open) tiroir.showModal();
        fetch(url, { headers: { 'X-Fragment': '1', 'X-Requested-With': 'XMLHttpRequest' }, credentials: 'same-origin' })
            .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
            .then(montrer)
            .catch(function () { tiroir.close(); window.location.href = url; });          // repli : la page classique
    }
    function envoyerTiroir(form) {
        var bouton = $('button[type=submit]', form); if (bouton) bouton.disabled = true;
        fetch(form.getAttribute('action') || location.href, {
            method: 'POST', body: new FormData(form), credentials: 'same-origin',
            headers: { 'X-Fragment': '1', 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': csrf() }
        }).then(function (r) {
            var type = r.headers.get('Content-Type') || '';
            if (type.indexOf('json') > -1) return r.json().then(function (j) { if (j.redirect) { window.location.href = j.redirect; } });
            return r.text().then(montrer);                                                  // erreurs de validation : formulaire ré-affiché
        }).catch(function () { if (bouton) bouton.disabled = false; window.notifier && window.notifier('Enregistrement impossible. Réessayez.', 'error'); });
    }
    function initTiroir() {
        document.addEventListener('click', function (e) {
            var a = e.target.closest('a[data-tiroir]');
            if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button || !window.fetch || typeof HTMLDialogElement === 'undefined') return;
            e.preventDefault(); fermerMenus(); ouvrirTiroir(a.getAttribute('href'), a);
        });
    }
    window.spOuvrirTiroir = function (url) { ouvrirTiroir(url, document.activeElement); };

    /* ---------------------------------------------------------------- suppression avec « Annuler » */
    var DELAI_ANNULER = 7000;
    var enAttente = [];
    function envoyerSuppression(url, garder) {
        return fetch(url, { method: 'POST', credentials: 'same-origin', keepalive: !!garder,
            headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' } })
            .then(function (r) { return r.json().then(function (j) { return r.ok && j.ok; }); });
    }
    function supprimerAnnulable(lien) {
        var url = lien.getAttribute('data-supprimer'), nom = lien.getAttribute('data-nom') || 'Élément';
        var lignes = $$('[data-supprimer="' + url + '"]').map(function (a) { return a.closest(a.getAttribute('data-ligne') || 'tr, article') || a; });
        lignes = lignes.filter(function (l, i) { return lignes.indexOf(l) === i; });
        lignes.forEach(function (l) { l.classList.add('ligne-supprimee'); l.hidden = true; });
        var tache = { url: url, fait: false };
        function valider() {
            if (tache.fait) return; tache.fait = true;
            enAttente = enAttente.filter(function (t) { return t !== tache; });
            envoyerSuppression(url).then(function (ok) {
                if (!ok) throw new Error('refus');
                lignes.forEach(function (l) { l.remove(); });
                document.dispatchEvent(new CustomEvent('sp:supprime', { detail: { url: url } }));
            }).catch(function () {
                lignes.forEach(function (l) { l.hidden = false; l.classList.remove('ligne-supprimee'); });
                window.notifier('La suppression a échoué : l\'élément a été rétabli.', 'error');
            });
        }
        tache.valider = valider;
        enAttente.push(tache);
        var timer = setTimeout(valider, DELAI_ANNULER);
        window.notifier(nom + ' supprimé.', 'success', DELAI_ANNULER, {
            libelle: 'Annuler',
            action: function () {
                if (tache.fait) return; tache.fait = true; clearTimeout(timer);
                enAttente = enAttente.filter(function (t) { return t !== tache; });
                lignes.forEach(function (l) { l.hidden = false; l.classList.remove('ligne-supprimee'); });
            }
        });
    }
    function initSuppressionAnnulable() {
        // phase de capture : passe avant la fenêtre de confirmation de app.js
        document.addEventListener('click', function (e) {
            var a = e.target.closest('[data-supprimer][data-annulable]');
            if (!a || e.ctrlKey || e.metaKey || e.button || !window.fetch) return;
            e.preventDefault(); e.stopImmediatePropagation(); fermerMenus();
            supprimerAnnulable(a);
        }, true);
        // si l'utilisateur quitte la page pendant le délai, la suppression demandée est tout de même envoyée
        window.addEventListener('pagehide', function () { enAttente.slice().forEach(function (t) { if (!t.fait) { t.fait = true; envoyerSuppression(t.url, true); } }); });
    }

    /* ---------------------------------------------------------------- lignes cliquables */
    function initLignes() {
        document.addEventListener('click', function (e) {
            var tr = e.target.closest('tr[data-href]');
            if (!tr || e.target.closest('a, button, input, select, textarea, label, .inline-edit, summary')) return;
            if (window.getSelection && String(window.getSelection())) return;      // l'utilisateur sélectionne du texte
            if (e.ctrlKey || e.metaKey) window.open(tr.dataset.href, '_blank'); else window.location.href = tr.dataset.href;
        });
    }

    /* ---------------------------------------------------------------- palette de commandes */
    var palette = null, commandes = [], resultatsServeur = [], actifs = [], indice = 0, minuterie = 0, controleur = null;
    function normaliser(t) { return String(t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); }
    function chargerCommandes() {
        var d = $('#palette-donnees');
        try { commandes = d ? JSON.parse(d.textContent) : []; } catch (e) { commandes = []; }
    }
    function creerPalette() {
        if (palette) return palette;
        palette = document.createElement('dialog');
        palette.className = 'palette'; palette.setAttribute('aria-label', 'Palette de commandes');
        palette.innerHTML = '<div class="palette-champ">' + svg('search') +
            '<input type="text" id="palette-saisie" placeholder="Rechercher ou taper une commande…" autocomplete="off" spellcheck="false" role="combobox" aria-expanded="true" aria-controls="palette-liste" aria-autocomplete="list">' +
            '<kbd>Échap</kbd></div><div class="palette-liste" id="palette-liste" role="listbox" aria-label="Résultats"></div>' +
            '<div class="palette-pied"><span><kbd>↑</kbd><kbd>↓</kbd> naviguer</span><span><kbd>↵</kbd> ouvrir</span></div>';
        document.body.appendChild(palette);
        var saisieP = $('#palette-saisie', palette);
        saisieP.addEventListener('input', function () { indice = 0; dessiner(); rechercherServeur(saisieP.value); });
        saisieP.addEventListener('keydown', function (e) {
            if (e.key === 'ArrowDown') { indice = Math.min(indice + 1, actifs.length - 1); majIndice(); e.preventDefault(); }
            else if (e.key === 'ArrowUp') { indice = Math.max(indice - 1, 0); majIndice(); e.preventDefault(); }
            else if (e.key === 'Enter') { if (actifs[indice]) lancer(actifs[indice]); e.preventDefault(); }
        });
        palette.addEventListener('click', function (e) {
            if (e.target === palette) palette.close();
            var li = e.target.closest('[data-i]'); if (li) lancer(actifs[Number(li.dataset.i)]);
        });
        return palette;
    }
    function filtrer() {
        var q = normaliser($('#palette-saisie', palette).value).split(/\s+/).filter(Boolean);
        var liste = commandes.filter(function (c) { var t = normaliser(c.titre + ' ' + (c.mots || '')); return q.every(function (m) { return t.indexOf(m) > -1; }); });
        return liste.concat(resultatsServeur);
    }
    function dessiner() {
        var conteneur = $('#palette-liste', palette); actifs = filtrer(); conteneur.innerHTML = '';
        if (!actifs.length) { conteneur.innerHTML = '<div class="palette-vide">Aucun résultat</div>'; return; }
        var groupe = null;
        actifs.forEach(function (c, i) {
            if (c.groupe !== groupe) { groupe = c.groupe; var h = document.createElement('div'); h.className = 'palette-groupe'; h.textContent = groupe; h.setAttribute('role', 'presentation'); conteneur.appendChild(h); }
            var el = document.createElement('div');
            el.className = 'palette-item'; el.setAttribute('role', 'option'); el.dataset.i = i; el.id = 'palette-opt-' + i;
            el.innerHTML = svg(c.icone || 'nav') + '<span class="palette-titre"></span><span class="palette-sous"></span>';
            $('.palette-titre', el).textContent = c.titre; $('.palette-sous', el).textContent = c.sous_titre || '';
            conteneur.appendChild(el);
        });
        majIndice();
    }
    function majIndice() {
        $$('.palette-item', palette).forEach(function (el, i) {
            var actif = i === indice; el.classList.toggle('actif', actif); el.setAttribute('aria-selected', String(actif));
            if (actif) { el.scrollIntoView({ block: 'nearest' }); $('#palette-saisie', palette).setAttribute('aria-activedescendant', el.id); }
        });
    }
    function rechercherServeur(q) {
        clearTimeout(minuterie);
        q = q.trim();
        if (controleur) controleur.abort();
        if (q.length < 2) { if (resultatsServeur.length) { resultatsServeur = []; dessiner(); } return; }
        minuterie = setTimeout(function () {
            controleur = new AbortController();
            fetch(document.body.getAttribute('data-url-palette') + '?q=' + encodeURIComponent(q), { credentials: 'same-origin', signal: controleur.signal, headers: { 'Accept': 'application/json' } })
                .then(function (r) { return r.json(); })
                .then(function (j) { resultatsServeur = (j.resultats || []).map(function (x) { x.icone = x.groupe === 'Projets' ? 'nav' : 'search'; return x; }); dessiner(); })
                .catch(function () { /* annulée ou hors ligne : les commandes locales restent disponibles */ });
        }, 200);
    }
    function lancer(c) {
        palette.close();
        if (c.action === 'theme') { var b = $('#btn-theme'); if (b) b.click(); }
        else if (c.action === 'tiroir') window.spOuvrirTiroir(c.url);
        else if (c.url) window.location.href = c.url;
    }
    function ouvrirPalette() {
        creerPalette(); if (palette.open) { palette.close(); return; }
        fermerTiroir(); resultatsServeur = []; indice = 0;
        $('#palette-saisie', palette).value = '';
        palette.showModal(); dessiner(); $('#palette-saisie', palette).focus();
    }
    function initPalette() {
        chargerCommandes();
        document.addEventListener('keydown', function (e) {
            if (document.body.hasAttribute('data-sans-palette')) return;      // page Chat : aucun raccourci global ne gêne la saisie
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); ouvrirPalette(); return; }
            if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && !saisie(e.target)) { e.preventDefault(); ouvrirPalette(); }
        });
        document.addEventListener('click', function (e) { if (e.target.closest('button[data-palette], a[data-palette]')) { e.preventDefault(); ouvrirPalette(); } });
    }

    function init() { initMenus(); initTiroir(); initSuppressionAnnulable(); initLignes(); initPalette(); }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
