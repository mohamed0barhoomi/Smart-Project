/* Pages de recommandations : filtres envoyés au changement. Sans JavaScript, le bouton « Appliquer » reste visible. */
(function () {
    document.querySelectorAll("form[data-envoi-auto]").forEach(function (form) {
        form.querySelector("button[type=submit]").hidden = true;
        form.addEventListener("change", function () {
            // Une adresse courte : les critères vides ne sont pas envoyés
            form.querySelectorAll("select").forEach(function (s) { s.disabled = !s.value; });
            form.submit();
        });
    });
})();
