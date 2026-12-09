/* SmartProjects — comportements communs (JavaScript natif, aucune dépendance).
   - thème clair/sombre mémorisé        - sidebar repliable (mémorisée) / tiroir en tablette
   - window.notifier(texte, niveau)     - window.confirmer({titre, texte, bouton}) -> Promise<bool>
   - suppressions avec modale          - messages Django -> toasts
   - vignettes de diagrammes (skeleton + erreur « Réessayer »)
   - bascule tableau/cartes + édition inline des besoins */
(function () {
    'use strict';
    var $ = function (s, r) { return (r || document).querySelector(s); };
    var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
    var store = {
        get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
        set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) { /* stockage indisponible */ } }
    };
    function csrf() {
        var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
        if (m) return decodeURIComponent(m[1]);
        var i = $('input[name=csrfmiddlewaretoken]');
        return i ? i.value : '';
    }
    window.spCsrf = csrf;

    /* ---------- Thème ---------- */
    function appliquerTheme(t) {
        document.documentElement.setAttribute('data-theme', t);
        store.set('sp-theme', t);
        var sombre = t === 'dark';
        $$('.theme-lune').forEach(function (e) { e.hidden = sombre; });
        $$('.theme-soleil').forEach(function (e) { e.hidden = !sombre; });
    }
    function initTheme() {
        appliquerTheme(document.documentElement.getAttribute('data-theme') || 'light');
        $$('#btn-theme, .btn-theme').forEach(function (b) {
            b.addEventListener('click', function () {
                appliquerTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
            });
        });
    }

    /* ---------- Sidebar ---------- */
    function initSidebar() {
        var app = $('#app'); if (!app) return;
        var replier = $('#btn-replier'), menu = $('#btn-menu'), fond = $('#fond-menu');
        function majAria() {
            var ferme = app.getAttribute('data-sidebar') === 'collapsed';
            if (replier) {
                replier.setAttribute('aria-expanded', String(!ferme));
                replier.setAttribute('aria-label', ferme ? 'Déplier le menu' : 'Replier le menu');
            }
        }
        function fermerTiroir() {
            app.removeAttribute('data-menu'); if (fond) fond.hidden = true;
            if (menu) menu.setAttribute('aria-expanded', 'false');
        }
        if (replier) replier.addEventListener('click', function () {
            var v = app.getAttribute('data-sidebar') === 'collapsed' ? 'open' : 'collapsed';
            app.setAttribute('data-sidebar', v); store.set('sp-sidebar', v); majAria();
        });
        if (menu) menu.addEventListener('click', function () {
            var ouvert = app.getAttribute('data-menu') === 'ouvert';
            if (ouvert) { fermerTiroir(); return; }
            app.setAttribute('data-menu', 'ouvert'); if (fond) fond.hidden = false;
            menu.setAttribute('aria-expanded', 'true');
        });
        if (fond) fond.addEventListener('click', fermerTiroir);
        document.addEventListener('keydown', function (e) { if (e.key === 'Escape') fermerTiroir(); });
        majAria();
    }

    /* ---------- Toasts ---------- */
    var ICONES = { success: 'check', error: 'alerte', warning: 'alerte', info: 'info' };
    var SVG = {
        check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
        alerte: '<path d="M12 4 2.8 19.5h18.4Z"/><path d="M12 10v4.5M12 17.2h.01"/>',
        info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
        fermer: '<path d="m6 6 12 12M18 6 6 18"/>'
    };
    function svg(nom, t) {
        return '<svg class="icone" width="' + (t || 18) + '" height="' + (t || 18) + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + SVG[nom] + '</svg>';
    }
    function conteneurToasts() {
        var c = $('#toasts');
        if (!c) { c = document.createElement('div'); c.id = 'toasts'; c.className = 'toasts'; c.setAttribute('aria-live', 'polite'); document.body.appendChild(c); }
        return c;
    }
    window.notifier = function (texte, niveau, duree, action) {
        niveau = ({ success: 1, error: 1, warning: 1, info: 1 })[niveau] ? niveau : (niveau === 'debug' ? 'info' : 'info');
        var t = document.createElement('div');
        t.className = 'toast ' + niveau;
        t.setAttribute('role', niveau === 'error' ? 'alert' : 'status');
        t.innerHTML = svg(ICONES[niveau]) + '<div class="toast-texte"></div>' +
            '<button type="button" class="toast-fermer" aria-label="Fermer la notification">' + svg('fermer', 16) + '</button>';
        t.querySelector('.toast-texte').textContent = texte;
        var timer;
        if (action && action.libelle) {       // bouton d'action (ex. « Annuler » après une suppression)
            var ba = document.createElement('button'); ba.type = 'button'; ba.className = 'toast-action'; ba.textContent = action.libelle;
            ba.addEventListener('click', function () { action.action(); fermer(); });
            t.insertBefore(ba, t.querySelector('.toast-fermer'));
        }
        function fermer() {
            clearTimeout(timer); t.classList.add('sortie');
            setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, 220);
        }
        t.querySelector('.toast-fermer').addEventListener('click', fermer);
        conteneurToasts().appendChild(t);
        var d = duree === undefined ? (niveau === 'error' ? 8000 : 4500) : duree;
        if (d > 0) timer = setTimeout(fermer, d);
        return t;
    };
    function messagesDjango() {
        var liste = $('#flash-messages'); if (!liste) return;
        $$('li', liste).forEach(function (li) {
            var n = (li.getAttribute('data-niveau') || 'info').split(' ').pop();
            window.notifier(li.textContent.trim(), n);
        });
        liste.setAttribute('hidden', ''); // le texte reste dans le HTML (lecteurs d'écran, sans JS, tests)
    }

    /* ---------- Modale de confirmation ---------- */
    window.confirmer = function (opts, extra) {
        // Deux formes acceptées : confirmer({titre, texte, bouton}) ou confirmer("texte", {titre, bouton}) (éditeur)
        if (typeof opts === 'string') opts = Object.assign({ texte: opts }, extra || {});
        opts = opts || {};
        var d = $('#modale-confirmation');
        if (!d || typeof d.showModal !== 'function') return Promise.resolve(window.confirm(opts.texte || 'Confirmer ?'));
        $('#modale-titre', d).textContent = opts.titre || 'Confirmer';
        $('#modale-texte', d).textContent = opts.texte || 'Cette action est irréversible.';
        var ok = $('#modale-ok', d);
        ok.textContent = opts.bouton || 'Supprimer';
        ok.className = 'btn ' + (opts.danger === false ? 'btn-primary' : 'btn-danger');
        return new Promise(function (resolve) {
            function fin() { d.removeEventListener('close', fin); resolve(d.returnValue === 'ok'); }
            d.returnValue = '';
            d.addEventListener('close', fin);
            d.showModal();
            $('#modale-annuler', d).focus();
        });
    };

    /* Suppression : <form data-confirm="Texte"> ou <a data-supprimer="url" data-confirm="Texte">
       Sans JavaScript, le lien mène à la page de confirmation classique (repli conservé). */
    function initSuppressions() {
        document.addEventListener('submit', function (e) {
            var f = e.target;
            if (!f.matches || !f.matches('form[data-confirm]') || f.dataset.confirme === '1') return;
            e.preventDefault();
            window.confirmer({ titre: f.dataset.titre || 'Confirmer', texte: f.dataset.confirm, bouton: f.dataset.bouton || 'Supprimer' }).then(function (oui) {
                if (oui) { f.dataset.confirme = '1'; f.submit(); }
            });
        });
        document.addEventListener('click', function (e) {
            var a = e.target.closest('[data-supprimer]'); if (!a) return;
            e.preventDefault();
            window.confirmer({ titre: a.dataset.titre || 'Supprimer ?', texte: a.dataset.confirm || 'Cette action est irréversible.', bouton: a.dataset.bouton || 'Supprimer' }).then(function (oui) {
                if (!oui) return;
                var f = document.createElement('form');
                f.method = 'post'; f.action = a.dataset.supprimer; f.hidden = true;
                var i = document.createElement('input'); i.type = 'hidden'; i.name = 'csrfmiddlewaretoken'; i.value = csrf();
                f.appendChild(i); document.body.appendChild(f); f.submit();
            });
        });
    }

    /* ---------- Vignettes de diagrammes : skeleton, puis image, ou erreur + « Réessayer » ---------- */
    function initVignettes() {
        $$('.diagram-thumb[data-src]').forEach(function (box) {
            var img = $('img', box), sk = $('.skeleton', box);
            if (!img) return;
            function charge() {
                img.hidden = false; if (sk) sk.hidden = false;
                var er = $('.etat-erreur', box); if (er) er.remove();
                img.src = box.dataset.src + (box.dataset.essai ? (box.dataset.src.indexOf('?') > -1 ? '&' : '?') + 't=' + box.dataset.essai : '');
            }
            img.addEventListener('load', function () { if (sk) sk.hidden = true; img.classList.add('vignette-chargee'); });
            img.addEventListener('error', function () {
                if (box.dataset.fallback && img.src.indexOf(box.dataset.fallback) === -1) { img.src = box.dataset.fallback; return; }
                if (sk) sk.hidden = true; img.hidden = true;
                var er = document.createElement('div'); er.className = 'etat-erreur'; er.setAttribute('role', 'alert');
                er.innerHTML = '<p>Aperçu indisponible.</p><button type="button" class="btn btn-sm">Réessayer</button>';
                er.querySelector('button').addEventListener('click', function () { box.dataset.essai = Date.now(); charge(); });
                box.appendChild(er);
            });
            charge();
        });
    }

    /* ---------- Besoins : bascule tableau / cartes ---------- */
    var vueBesoins = 'tableau';
    function appliquerVueBesoins() {
        var racine = $('[data-vue-besoins]'); if (!racine) return;
        racine.setAttribute('data-vue-besoins', vueBesoins);
        $$('[data-vue]', racine).forEach(function (e) { e.hidden = e.getAttribute('data-vue') !== vueBesoins; });
        $$('.bascule button', document).forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.vue === vueBesoins)); });
    }
    function initBascule() {
        var boutons = $$('.bascule button', document); if (!boutons.length) return;
        boutons.forEach(function (b) { b.addEventListener('click', function () { vueBesoins = b.dataset.vue; store.set('sp-vue-besoins', vueBesoins); appliquerVueBesoins(); }); });
        var pref = store.get('sp-vue-besoins');
        // sans préférence enregistrée : cartes sur mobile étroit (un tableau y défilerait horizontalement)
        if (!pref && window.matchMedia('(max-width: 520px)').matches) pref = 'cartes';
        vueBesoins = pref === 'cartes' ? 'cartes' : 'tableau';
        appliquerVueBesoins();
    }

    /* ---------- Besoins : édition inline (PATCH-like via POST JSON) ----------
       <span class="inline-edit" data-champ="titre" data-url="…" data-type="texte|zone|choix" data-valeur="…" data-choix='[["v","Libellé"],…]'> */
    function initInline() {
        document.addEventListener('click', function (e) {
            var b = e.target.closest('.inline-bouton'); if (!b) return;
            var box = b.closest('.inline-edit'); if (!box || box.dataset.edition === '1') return;
            ouvrir(box, b);
        });
    }
    function ouvrir(box, bouton) {
        box.dataset.edition = '1';
        var type = box.dataset.type || 'texte', champ;
        if (type === 'choix') {
            champ = document.createElement('select');
            JSON.parse(box.dataset.choix || '[]').forEach(function (c) {
                var o = document.createElement('option'); o.value = c[0]; o.textContent = c[1]; champ.appendChild(o);
            });
        } else if (type === 'zone') {
            champ = document.createElement('textarea');
        } else {
            champ = document.createElement('input'); champ.type = 'text';
        }
        champ.className = 'inline-champ'; champ.value = box.dataset.valeur || '';
        champ.setAttribute('aria-label', 'Modifier ' + (box.dataset.libelle || box.dataset.champ));
        var err = document.createElement('div'); err.className = 'inline-erreur'; err.setAttribute('role', 'alert');
        var bloc = document.createElement('div'); bloc.className = 'inline-bloc'; bloc.appendChild(champ); bloc.appendChild(err);
        bouton.hidden = true; box.appendChild(bloc); champ.focus();
        var conteneur = box.closest('.titre-inline'); if (conteneur) conteneur.classList.add('edition');
        var termine = false;
        function fermer() { termine = true; bloc.remove(); bouton.hidden = false; delete box.dataset.edition; if (conteneur) conteneur.classList.remove('edition'); }
        function valider() {
            if (termine) return;
            var val = champ.value;
            if (val === (box.dataset.valeur || '')) { fermer(); return; }
            champ.disabled = true;
            fetch(box.dataset.url, {
                method: 'POST', credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' },
                body: JSON.stringify({ champ: box.dataset.champ, valeur: val })
            }).then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
              .then(function (res) {
                  if (!res.ok || !res.j.ok) {
                      champ.disabled = false; err.textContent = (res.j && res.j.erreur) || "Enregistrement impossible."; champ.focus(); return;
                  }
                  appliquerInline(box, bouton, res.j);
                  fermer(); box.classList.add('enregistre-flash');
                  window.notifier('Besoin mis à jour.', 'success', 2500);
              }).catch(function () {
                  champ.disabled = false; err.textContent = 'Réseau indisponible. Réessayez.'; champ.focus();
              });
        }
        champ.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') { e.preventDefault(); fermer(); }
            else if (e.key === 'Enter' && (type !== 'zone' || e.ctrlKey || e.metaKey)) { e.preventDefault(); valider(); }
        });
        if (type === 'choix') champ.addEventListener('change', valider);   // une liste se valide dès le choix
        champ.addEventListener('blur', function () { setTimeout(function () { if (!termine && !champ.disabled) valider(); }, 120); });
    }
    function majLien(box, j) {
        var lien = box.parentNode && box.parentNode.querySelector('.inline-titre-lien');
        if (lien && j.champ === 'titre') lien.textContent = j.valeur;
    }
    function appliquerInline(box, bouton, j) {
        box.dataset.valeur = j.valeur; majLien(box, j);
        var cible = box.querySelector('.inline-valeur');
        if (j.html !== undefined && cible) { cible.innerHTML = j.html; }
        else if (cible) { cible.textContent = j.affichage || j.valeur || '—'; }
        // le même besoin peut être affiché en tableau ET en cartes : on synchronise l'autre rendu
        $$('.inline-edit[data-url="' + box.dataset.url + '"][data-champ="' + box.dataset.champ + '"]').forEach(function (autre) {
            if (autre === box) return;
            autre.dataset.valeur = j.valeur; majLien(autre, j);
            var c = autre.querySelector('.inline-valeur');
            if (j.html !== undefined && c) c.innerHTML = j.html; else if (c) c.textContent = j.affichage || j.valeur || '—';
        });
    }

    function init() {
        initTheme(); initSidebar(); initSuppressions(); initVignettes(); initBascule(); initInline(); messagesDjango();
        // contenu remplacé par la recherche instantanée : ré-appliquer les comportements qui ne sont pas délégués
        document.addEventListener('sp:fragment', function () { appliquerVueBesoins(); initVignettes(); });
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
