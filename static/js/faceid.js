// Face ID par webcam (US-30) avec face-api.js (fichiers dans static/faceapi/).
// Le visage est analysé dans le navigateur ; on envoie seulement 128 nombres au serveur.
(function () {
    const racine = document.querySelector("[data-faceid]");
    if (!racine) return;

    const video = racine.querySelector("video");
    const statut = racine.querySelector(".faceid-statut");
    const bouton = racine.querySelector(".faceid-action");
    const zoneCamera = racine.querySelector(".faceid-camera");
    const mode = racine.dataset.faceid;            // "connexion" ou "enregistrement"
    let modelesCharges = false;

    function afficher(texte, erreur) {
        statut.textContent = texte;
        statut.classList.toggle("is-error", !!erreur);
    }
    function csrf() {
        const champ = document.querySelector("[name=csrfmiddlewaretoken]");
        return champ ? champ.value : "";
    }

    async function chargerModeles() {
        if (modelesCharges) return;
        afficher("Chargement de la reconnaissance faciale...");
        const url = racine.dataset.modeles;
        await faceapi.nets.tinyFaceDetector.loadFromUri(url);
        await faceapi.nets.faceLandmark68Net.loadFromUri(url);
        await faceapi.nets.faceRecognitionNet.loadFromUri(url);
        modelesCharges = true;
    }

    async function demarrerCamera() {
        zoneCamera.hidden = false;
        video.srcObject = await navigator.mediaDevices.getUserMedia({video: {facingMode: "user"}, audio: false});
        await video.play();
    }

    function arreterCamera() {
        if (video.srcObject) video.srcObject.getTracks().forEach(t => t.stop());
        video.srcObject = null;
        zoneCamera.hidden = true;
    }

    // Prend plusieurs mesures du visage et renvoie leur moyenne (plus fiable qu'une seule image)
    async function lireVisage(nbMesures) {
        const options = new faceapi.TinyFaceDetectorOptions({inputSize: 320, scoreThreshold: 0.5});
        const mesures = [];
        const limite = Date.now() + 15000;
        while (mesures.length < nbMesures && Date.now() < limite) {
            const resultat = await faceapi.detectSingleFace(video, options).withFaceLandmarks().withFaceDescriptor();
            if (resultat) {
                mesures.push(resultat.descriptor);
                afficher(`Visage détecté... ${mesures.length}/${nbMesures}`);
            } else {
                afficher("Placez votre visage face à la caméra, bien éclairé.");
            }
            await new Promise(r => setTimeout(r, 200));
        }
        if (mesures.length < nbMesures) throw new Error("Aucun visage détecté. Rapprochez-vous de la caméra et réessayez.");
        const moyenne = new Array(128).fill(0);
        mesures.forEach(m => m.forEach((v, i) => moyenne[i] += v / mesures.length));
        return moyenne;
    }

    async function envoyer(descripteur) {
        const reponse = await fetch(racine.dataset.url, {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-CSRFToken": csrf()},
            body: JSON.stringify({descripteur: descripteur}),
        });
        const donnees = await reponse.json();
        if (!donnees.ok) throw new Error(donnees.erreur);
        return donnees;
    }

    bouton.addEventListener("click", async function () {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            afficher("Caméra indisponible : ouvrez le site avec http://localhost:8000", true);
            return;
        }
        bouton.disabled = true;
        try {
            await chargerModeles();
            await demarrerCamera();
            const descripteur = await lireVisage(mode === "enregistrement" ? 5 : 3);
            afficher("Vérification...");
            const resultat = await envoyer(descripteur);
            arreterCamera();
            if (mode === "connexion") {
                afficher("Visage reconnu, connexion...");
                window.location.href = resultat.redirection;
            } else {
                window.location.reload();
            }
        } catch (e) {
            arreterCamera();
            const message = e.name === "NotAllowedError" ? "Autorisez l'accès à la caméra pour utiliser Face ID."
                          : e.name === "NotFoundError" ? "Aucune caméra trouvée sur cet appareil." : e.message;
            afficher(message, true);
            bouton.disabled = false;
        }
    });
})();
