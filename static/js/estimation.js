/* Module Estimation : suivi de la génération automatique (indicateur de chargement), boutons en attente, « Partager ». */
(function () {
    'use strict';

    // Suivi d'une analyse en cours : interroge l'état toutes les 1,5 s, met à jour la barre ; à la fin, recharge la page
    var suivi = document.querySelector('[data-est-suivi]');
    if (suivi && window.fetch) {
        var barre = suivi.querySelector('.est-suivi-barre'), message = suivi.querySelector('.est-suivi-message');
        var echecs = 0;
        var interroger = function () {
            fetch(suivi.getAttribute('data-est-suivi'), { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
                .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
                .then(function (d) {
                    echecs = 0;
                    if (barre) barre.style.width = d.pourcentage + '%';
                    if (message && d.message) message.textContent = d.message;
                    if (d.etat === 'en_cours') { setTimeout(interroger, 1500); } else { window.location.reload(); }
                })
                .catch(function () { if (++echecs < 5) setTimeout(interroger, 3000); });
        };
        setTimeout(interroger, 1500);
    }

    // Formulaires « Réessayer » : bouton en attente, pas de double envoi
    document.querySelectorAll('form[data-est-calcul]').forEach(function (form) {
        form.addEventListener('submit', function () {
            var bouton = form.querySelector('button[type=submit]');
            if (bouton) setTimeout(function () { bouton.classList.add('charge'); bouton.setAttribute('aria-busy', 'true'); }, 0);
        });
    });

    // « Partager » : copie un résumé texte + le lien de la page dans le presse-papiers
    var bouton = document.querySelector('[data-est-partager]');
    var source = document.getElementById('est-texte-partage');
    if (bouton && source) {
        bouton.addEventListener('click', function () {
            var texte = JSON.parse(source.textContent) + '\n' + window.location.href;
            var ok = function () { window.notifier ? window.notifier('Résumé de l\'estimation copié dans le presse-papiers.', 'success') : alert('Copié.'); };
            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(texte).then(ok, function () { window.prompt('Copiez ce texte :', texte); });
            } else {
                window.prompt('Copiez ce texte :', texte);
            }
        });
    }
})();
