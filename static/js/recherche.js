/* SmartProjects — recherche instantanée (projets, besoins, recherche globale).
   <form data-instantane data-cible="#resultats"> : frappe (anti-rebond 300 ms) ou changement d'un filtre
   -> fetch de la même URL avec l'en-tête « X-Fragment: 1 » -> le serveur ne renvoie que le HTML des résultats.
   - AbortController : une requête plus récente annule la précédente       - history.replaceState : l'URL reste partageable
   - indicateur discret dans le champ                                         - sans JavaScript, le formulaire GET classique marche
   - liens [data-frag] (onglets, pagination, pastilles, « Tout effacer ») : synchronisent le formulaire puis rechargent */
(function () {
    'use strict';
    var DELAI = 300;

    function init(form) {
        var cible = document.querySelector(form.getAttribute('data-cible') || '#resultats');
        if (!cible || !window.fetch || !window.AbortController) return;     // repli : formulaire classique
        var controleur = null, minuterie = 0;
        var champTexte = form.querySelector('input[name="q"]');
        var action = form.getAttribute('action') || location.pathname;

        function parametres(extra) {
            var p = new URLSearchParams();
            new FormData(form).forEach(function (v, k) { if (String(v).trim() !== '') p.append(k, String(v).trim()); });
            if (extra) Object.keys(extra).forEach(function (k) { if (extra[k] === '') p.delete(k); else p.set(k, extra[k]); });
            return p;
        }
        function charger(params) {
            clearTimeout(minuterie);
            if (controleur) controleur.abort();
            controleur = new AbortController();
            var mien = controleur;
            var qs = params.toString();
            form.classList.add('rech-en-cours');
            cible.setAttribute('aria-busy', 'true');
            fetch(action + (qs ? '?' + qs : ''), {
                headers: { 'X-Fragment': '1', 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'text/html' },
                credentials: 'same-origin', signal: mien.signal
            }).then(function (r) {
                if (r.redirected && /connexion|login/.test(r.url)) { location.href = r.url; return null; }
                if (!r.ok) throw new Error('HTTP ' + r.status);
                return r.text();
            }).then(function (html) {
                if (html === null || mien !== controleur) return;
                cible.innerHTML = html;
                history.replaceState(null, '', location.pathname + (qs ? '?' + qs : ''));
                cible.dispatchEvent(new CustomEvent('sp:fragment', { bubbles: true }));
                finir();
            }).catch(function (e) {
                if (e && e.name === 'AbortError') return;                    // annulée par une requête plus récente
                finir();
                if (window.notifier) window.notifier('Recherche impossible pour le moment. Réessayez.', 'error');
            });
            function finir() {
                if (mien !== controleur) return;
                form.classList.remove('rech-en-cours'); cible.setAttribute('aria-busy', 'false');
            }
        }
        function planifier() { clearTimeout(minuterie); minuterie = setTimeout(function () { charger(parametres({ page: '' })); }, DELAI); }
        function immediat() { charger(parametres({ page: '' })); }

        form.addEventListener('input', function (e) {
            var t = e.target;
            if (t.matches('input[type="search"], input[type="text"]')) planifier();
            else if (t.matches('input[type="date"]')) { if (t.value === '' || /^\d{4}-\d{2}-\d{2}$/.test(t.value)) immediat(); }
        });
        form.addEventListener('change', function (e) {
            if (e.target.matches('select, input[type="date"]')) immediat();
        });
        form.addEventListener('submit', function (e) { e.preventDefault(); immediat(); });

        /* Liens du fragment : synchroniser le formulaire avec l'URL du lien, puis recharger */
        document.addEventListener('click', function (e) {
            var a = e.target.closest && e.target.closest('a[data-frag]');
            if (!a || !cible.contains(a) || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
            e.preventDefault();
            var url = new URL(a.getAttribute('href'), location.href);
            var p = url.searchParams;
            Array.prototype.forEach.call(form.elements, function (el) {
                if (!el.name || el.type === 'submit') return;
                var v = p.get(el.name);
                if (el.type === 'hidden') { if (v === null) el.disabled = true; else { el.disabled = false; el.value = v; } }
                else el.value = v === null ? '' : v;
            });
            majDependances();
            charger(new URLSearchParams(p));
            if (a.hasAttribute('data-effacer') && champTexte) champTexte.focus();
        });

        /* Surbrillance des mots à la frappe (pas besoin d'attendre le serveur) : effacer = tout retirer */
        form.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && champTexte && e.target === champTexte && champTexte.value) { champTexte.value = ''; immediat(); }
        });
        window.addEventListener('popstate', function () { location.reload(); });

        /* Champs qui n'ont de sens que pour certains onglets : data-sauf-type="F" masque le champ quand l'onglet « type » vaut F */
        function majDependances() {
            var t = form.querySelector('input[name="type"]');
            var type = t && !t.disabled ? t.value : '';
            Array.prototype.forEach.call(form.querySelectorAll('[data-sauf-type]'), function (el) {
                var masque = el.getAttribute('data-sauf-type') === type;
                el.hidden = masque;
                Array.prototype.forEach.call(el.querySelectorAll('select, input'), function (c) { c.disabled = masque; });
            });
        }
        majDependances();
    }

    function demarrer() { Array.prototype.forEach.call(document.querySelectorAll('form[data-instantane]'), init); }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer); else demarrer();
})();
