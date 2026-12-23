/* ==========================================================================
   Dictée vocale du chat (speech to text), comme dans les assistants IA.

   1. Pendant que l'utilisateur parle, le texte apparaît EN DIRECT dans la zone de saisie
      (reconnaissance vocale du navigateur : Web Speech API, Chrome / Edge / Safari).
   2. En parallèle, le son est enregistré (MediaRecorder, Opus 32 kbit/s : fichier léger, envoi rapide).
   3. À la fin, l'enregistrement est envoyé au serveur -> Whisper (Groq) renvoie une transcription
      plus précise et ponctuée, qui remplace le texte provisoire. L'utilisateur relit puis envoie.
   Repli : si Whisper échoue, le texte du navigateur est gardé ; si le navigateur n'a pas de
   reconnaissance en direct (Firefox), seule la transcription Whisper est utilisée.
   Raccourcis : Ctrl + Maj + Espace (démarrer / terminer), Échap (annuler).
   ========================================================================== */
(function () {
    "use strict";
    var bouton = document.getElementById("dictee-bouton");
    var champ = document.getElementById("chat-input");
    var formulaire = document.getElementById("chat-form");
    if (!bouton || !champ || !formulaire) return;

    var micro = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
    var Reconnaissance = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!micro && !Reconnaissance) return;            // aucune dictée possible : le bouton reste caché
    bouton.hidden = false;

    var barre = document.getElementById("dictee-etat");
    var libelle = document.getElementById("dictee-texte");
    var duree = document.getElementById("dictee-duree");
    var niveau = document.getElementById("dictee-niveau");
    var barres = niveau ? niveau.querySelectorAll("i") : [];
    var aide = document.getElementById("chat-hint");
    var envoyer = document.getElementById("chat-send");
    var champDicte = document.getElementById("chat-dicte");
    var DUREE_MAX = 180;          // secondes
    var DUREE_MIN_WHISPER = 0.7;  // en dessous : inutile d'appeler Whisper

    var etat = "repos";           // repos | ecoute | transcription
    var flux = null, enregistreur = null, morceaux = [], debut = 0, minuteur = null;
    var reco = null, recoActive = false, texteFinal = "", textePartiel = "";
    var pisteMicro = "";          // nom du micro réellement utilisé (diagnostic)
    var avant = "";               // texte déjà présent dans le champ avant la dictée
    var audioCtx = null, analyseur = null, animation = null, annule = false;

    function csrf() {
        var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
        if (m) return decodeURIComponent(m[1]);
        var i = formulaire.querySelector("input[name=csrfmiddlewaretoken]");
        return i ? i.value : "";
    }
    function notifier(texte, niveauMsg) { if (window.notifier) window.notifier(texte, niveauMsg || "info"); }
    function ajuster() { champ.dispatchEvent(new Event("input", { bubbles: true })); }
    function afficher(texte) {
        champ.value = (avant ? avant.replace(/\s+$/, "") + (texte ? " " : "") : "") + texte;
        ajuster();
        champ.scrollTop = champ.scrollHeight;
    }
    function majInterface() {
        var actif = etat !== "repos";
        bouton.classList.toggle("est-actif", etat === "ecoute");
        bouton.setAttribute("aria-pressed", etat === "ecoute" ? "true" : "false");
        bouton.querySelector(".dictee-icone-micro").hidden = etat === "ecoute";
        bouton.querySelector(".dictee-icone-stop").hidden = etat !== "ecoute";
        bouton.disabled = etat === "transcription";
        barre.hidden = !actif;
        barre.classList.toggle("est-transcription", etat === "transcription");
        if (aide) aide.hidden = actif;
        envoyer.disabled = actif;
        champ.readOnly = actif;
        champ.classList.toggle("est-dictee", actif);
    }
    function formatDuree(s) { s = Math.floor(s); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }

    /* ---------- Reconnaissance en direct (navigateur) ---------- */
    function demarrerReconnaissance() {
        if (!Reconnaissance) return;
        reco = new Reconnaissance();
        var langue = (document.documentElement.lang || "fr").toLowerCase();
        reco.lang = langue.indexOf("-") > -1 ? langue : langue + "-" + langue.toUpperCase();   // fr -> fr-FR
        reco.continuous = true;
        reco.interimResults = true;
        reco.maxAlternatives = 1;
        reco.onresult = function (e) {
            textePartiel = "";
            for (var i = e.resultIndex; i < e.results.length; i++) {
                var morceau = e.results[i][0].transcript;
                if (e.results[i].isFinal) texteFinal += (texteFinal && !/\s$/.test(texteFinal) ? " " : "") + morceau.trim();
                else textePartiel += morceau;
            }
            afficher((texteFinal + (textePartiel ? " " + textePartiel.trim() : "")).trim());
        };
        reco.onerror = function (e) {
            if (e.error === "not-allowed" || e.error === "service-not-allowed") { recoActive = false; }
        };
        // Chrome arrête la reconnaissance après un silence : on la relance tant que l'utilisateur dicte
        reco.onend = function () { if (recoActive && etat === "ecoute") { try { reco.start(); } catch (err) { /* déjà relancée */ } } };
        recoActive = true;
        try { reco.start(); } catch (err) { recoActive = false; }
    }
    function arreterReconnaissance() {
        recoActive = false;
        if (reco) { try { reco.stop(); } catch (err) { /* déjà arrêtée */ } }
    }

    /* ---------- Niveau du micro (petites barres animées) ---------- */
    function demarrerNiveau(stream) {
        try {
            audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            analyseur = audioCtx.createAnalyser();
            analyseur.fftSize = 256;
            audioCtx.createMediaStreamSource(stream).connect(analyseur);
            var donnees = new Uint8Array(analyseur.frequencyBinCount);
            (function boucle() {
                analyseur.getByteFrequencyData(donnees);
                for (var b = 0; b < barres.length; b++) {
                    var debutBande = Math.floor((b / barres.length) * 48), somme = 0;
                    for (var k = debutBande; k < debutBande + 6; k++) somme += donnees[k];
                    var v = Math.min(1, somme / 6 / 160);
                    barres[b].style.transform = "scaleY(" + (0.18 + v * 0.82).toFixed(2) + ")";
                }
                animation = requestAnimationFrame(boucle);
            })();
        } catch (err) { /* pas d'AudioContext : pas d'animation */ }
    }
    function arreterNiveau() {
        if (animation) cancelAnimationFrame(animation);
        animation = null;
        if (audioCtx) { audioCtx.close().catch(function () {}); audioCtx = null; }
    }

    /* ---------- Démarrer / terminer / annuler ---------- */
    function choisirFormat() {
        var formats = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/webm", "audio/mp4"];
        for (var i = 0; i < formats.length; i++) if (MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(formats[i])) return formats[i];
        return "";
    }

    // Entrées qui n'enregistrent pas la voix (copie du son des haut-parleurs) : on ne les utilise jamais
    var PAS_UN_MICRO = /mixage st[ée]r[ée]o|stereo mix|what u hear|wave out|loopback/i;
    var OPTIONS_AUDIO = { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 };

    function copier(objet, ajout) { var r = {}, k; for (k in objet) r[k] = objet[k]; for (k in ajout) r[k] = ajout[k]; return r; }

    // Ouvre le micro choisi par le navigateur ; si c'est « Mixage stéréo » (silence quand rien ne joue),
    // on bascule sur le premier vrai micro de l'ordinateur.
    async function ouvrirMicro() {
        var f = await navigator.mediaDevices.getUserMedia({ audio: OPTIONS_AUDIO });
        var piste = f.getAudioTracks()[0];
        if (!piste || !PAS_UN_MICRO.test(piste.label || "")) return f;
        var entrees = (await navigator.mediaDevices.enumerateDevices()).filter(function (d) {
            return d.kind === "audioinput" && d.deviceId && d.deviceId !== "default" && d.deviceId !== "communications"
                && !PAS_UN_MICRO.test(d.label || "");
        });
        if (!entrees.length) return f;
        f.getTracks().forEach(function (p) { p.stop(); });
        return navigator.mediaDevices.getUserMedia({ audio: copier(OPTIONS_AUDIO, { deviceId: { exact: entrees[0].deviceId } }) });
    }

    async function demarrer() {
        if (etat !== "repos") return;
        avant = champ.value;
        texteFinal = ""; textePartiel = ""; morceaux = []; annule = false;
        if (micro) {
            try {
                flux = await ouvrirMicro();
            } catch (err) {
                notifier(window.isSecureContext === false
                    ? "Le micro n'est disponible qu'en HTTPS ou sur http://127.0.0.1."
                    : "Accès au micro refusé : autorisez-le dans la barre d'adresse du navigateur.", "error");
                return;
            }
            pisteMicro = (flux.getAudioTracks()[0] || {}).label || "";
            var format = choisirFormat();
            enregistreur = new MediaRecorder(flux, format ? { mimeType: format, audioBitsPerSecond: 32000 } : undefined);
            enregistreur.ondataavailable = function (e) { if (e.data && e.data.size) morceaux.push(e.data); };
            enregistreur.onstop = finEnregistrement;
            enregistreur.start(1000);
            demarrerNiveau(flux);
        }
        demarrerReconnaissance();
        etat = "ecoute";
        debut = Date.now();
        libelle.textContent = Reconnaissance ? "Écoute… parlez naturellement" : "Enregistrement… parlez naturellement";
        duree.textContent = "0:00";
        minuteur = setInterval(function () {
            var s = (Date.now() - debut) / 1000;
            duree.textContent = formatDuree(s);
            if (s >= DUREE_MAX) terminer();
        }, 250);
        majInterface();
    }

    function couperMicro() {
        clearInterval(minuteur);
        arreterReconnaissance();
        arreterNiveau();
        if (flux) { flux.getTracks().forEach(function (p) { p.stop(); }); flux = null; }
    }

    function terminer() {
        if (etat !== "ecoute") return;
        var secondes = (Date.now() - debut) / 1000;
        couperMicro();
        if (enregistreur && enregistreur.state !== "inactive" && secondes >= DUREE_MIN_WHISPER) {
            etat = "transcription";
            libelle.textContent = "Transcription précise…";
            majInterface();
            enregistreur.stop();                       // -> finEnregistrement()
        } else {
            if (enregistreur && enregistreur.state !== "inactive") { annule = true; enregistreur.stop(); }
            terminerDictee();
        }
    }

    function annuler() {
        if (etat === "repos") return;
        annule = true;
        couperMicro();
        if (enregistreur && enregistreur.state !== "inactive") enregistreur.stop();
        champ.value = avant;
        ajuster();
        etat = "repos";
        majInterface();
        champ.focus();
    }

    async function finEnregistrement() {
        if (annule) return;
        var blob = new Blob(morceaux, { type: (enregistreur && enregistreur.mimeType) || "audio/webm" });
        var extension = /ogg/.test(blob.type) ? "ogg" : /mp4/.test(blob.type) ? "m4a" : "webm";
        var donnees = new FormData();
        donnees.append("audio", blob, "dictee." + extension);
        if (pisteMicro) donnees.append("micro", pisteMicro);
        try {
            var rep = await fetch(bouton.dataset.url, {
                method: "POST", body: donnees, credentials: "same-origin",
                headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" }
            });
            var json = await rep.json();
            if (!rep.ok) throw new Error(json.erreur || "Transcription impossible");
            if (json.texte) afficher(json.texte);
            else if (!texteFinal) notifier("Aucune parole détectée. Réessayez en parlant plus près du micro.", "warning");
        } catch (err) {
            if (texteFinal || textePartiel) notifier("Transcription précise indisponible : le texte reconnu par le navigateur est conservé.", "warning");
            else notifier("La transcription a échoué : " + err.message, "error");
        }
        terminerDictee();
    }

    function terminerDictee() {
        etat = "repos";
        if (champ.value.trim() !== avant.trim()) champDicte.value = "1";   // le message envoyé sera marqué « dicté »
        majInterface();
        champ.focus();
        champ.setSelectionRange(champ.value.length, champ.value.length);
    }

    bouton.addEventListener("click", function () { if (etat === "ecoute") terminer(); else demarrer(); });
    document.getElementById("dictee-terminer").addEventListener("click", terminer);
    document.getElementById("dictee-annuler").addEventListener("click", annuler);
    document.addEventListener("keydown", function (e) {
        if (e.ctrlKey && e.shiftKey && (e.code === "Space" || e.key === " ")) {
            e.preventDefault();
            if (etat === "ecoute") terminer(); else demarrer();
        } else if (e.key === "Escape" && etat === "ecoute") {
            e.preventDefault();
            annuler();
        }
    });
    // Le message tapé entièrement au clavier n'est pas marqué « dicté »
    champ.addEventListener("input", function (e) { if (e.isTrusted && !champ.value.trim()) champDicte.value = "0"; });
    formulaire.addEventListener("submit", function (e) { if (etat !== "repos") e.preventDefault(); });
    window.addEventListener("beforeunload", couperMicro);
})();
