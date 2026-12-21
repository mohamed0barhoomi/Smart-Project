/* Page d'accueil : apparition des sections au défilement + barre de navigation opaque après le hero. */
(function () {
    "use strict";
    var racine = document.documentElement;
    racine.classList.add("js-actif");

    // Barre de navigation : transparente sur le hero, opaque ensuite
    var nav = document.getElementById("lp-nav");
    function majNav() { if (nav) nav.classList.toggle("est-solide", window.scrollY > 40); }
    window.addEventListener("scroll", majNav, { passive: true });
    majNav();

    // Scène 3D : la souris incline la scène ; sinon elle oscille doucement tant qu'elle est visible.
    (function () {
        var stage = document.getElementById("lp-3d-stage");
        var scene = document.getElementById("lp-3d-scene");
        if (!stage || !scene) return;
        if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
        var visible = false, survol = false, cible = { x: -9, y: -8 }, actuel = { x: -9, y: -8 }, t0 = performance.now(), anim = 0;
        scene.style.transition = "none";
        function poser() {
            scene.style.setProperty("--rx", actuel.x.toFixed(2) + "deg");
            scene.style.setProperty("--ry", actuel.y.toFixed(2) + "deg");
        }
        function boucle(t) {
            anim = 0;
            if (!visible) return;
            if (!survol) {
                var s = (t - t0) / 1000;
                cible.x = -9 + Math.sin(s * 0.45) * 3;
                cible.y = -8 + Math.sin(s * 0.3) * 12;
            }
            actuel.x += (cible.x - actuel.x) * 0.06;
            actuel.y += (cible.y - actuel.y) * 0.06;
            poser();
            anim = requestAnimationFrame(boucle);
        }
        function relancer() { if (visible && !anim) anim = requestAnimationFrame(boucle); }
        stage.addEventListener("pointermove", function (e) {
            var r = stage.getBoundingClientRect();
            var px = (e.clientX - r.left) / r.width - 0.5, py = (e.clientY - r.top) / r.height - 0.5;
            survol = true;
            cible.y = px * 34;
            cible.x = -9 - py * 16;
            relancer();
        });
        stage.addEventListener("pointerleave", function () { survol = false; t0 = performance.now() - Math.asin(Math.max(-1, Math.min(1, (actuel.y + 8) / 12))) / 0.3 * 1000; });
        if ("IntersectionObserver" in window) {
            new IntersectionObserver(function (entrees) {
                visible = entrees[0].isIntersecting;
                relancer();
            }).observe(stage);
        } else { visible = true; relancer(); }
        document.addEventListener("visibilitychange", function () { if (document.hidden) { visible = false; } });
    })();

    // Apparition des blocs .lp-revele quand ils entrent à l'écran
    var blocs = document.querySelectorAll(".lp-revele");
    if (!("IntersectionObserver" in window)) {
        blocs.forEach(function (b) { b.classList.add("est-visible"); });
        return;
    }
    var obs = new IntersectionObserver(function (entrees) {
        entrees.forEach(function (e) {
            if (e.isIntersecting) { e.target.classList.add("est-visible"); obs.unobserve(e.target); }
        });
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.12 });
    blocs.forEach(function (b) { obs.observe(b); });
})();
