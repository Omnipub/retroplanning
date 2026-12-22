/* Formulaire de creation : calcul des dates a rebours et apercu en direct. */
(function () {
  'use strict';
  var form = document.getElementById('formulaire');
  var liste = document.getElementById('etapes');
  var finale = form.elements.date_event;
  var ouvres = document.getElementById('jours-ouvres');
  var eviter = document.getElementById('eviter-feries');
  var MAX = Number(liste.dataset.max);
  var JOUR = 86400000;

  // --- Dates (en UTC : aucun decalage lie au changement d'heure) ---
  function lire(v) { var d = /^\d{4}-\d{2}-\d{2}$/.test(v) ? new Date(v + 'T00:00:00Z') : null; return d && !isNaN(d) ? d : null; }
  function ecrire(d) { return d.toISOString().slice(0, 10); }
  function plus(d, n) { return new Date(d.getTime() + n * JOUR); }

  var feries = {};
  function joursFeries(annee) {
    if (feries[annee]) return feries[annee];
    var a = annee % 19, b = Math.floor(annee / 100), c = annee % 100, d = Math.floor(b / 4), e = b % 4;
    var g = Math.floor((8 * b + 13) / 25), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
    var l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 19 * l) / 433);
    var mois = Math.floor((h + l - 7 * m + 90) / 25), jour = (h + l - 7 * m + 33 * mois + 19) % 32;
    var paques = new Date(Date.UTC(annee, mois - 1, jour));
    return feries[annee] = ['01-01', '05-01', '05-08', '07-14', '08-15', '11-01', '11-11', '12-25']
      .map(function (x) { return annee + '-' + x; })
      .concat([1, 39, 50].map(function (n) { return ecrire(plus(paques, n)); }));
  }
  function travaille(d) {
    var j = d.getUTCDay();
    return j !== 0 && j !== 6 && joursFeries(d.getUTCFullYear()).indexOf(ecrire(d)) < 0;
  }
  function remonter(fin, n) {
    var d = fin;
    if (ouvres.checked) { while (n > 0) { d = plus(d, -1); if (travaille(d)) n--; } return d; }
    d = plus(d, -n);
    if (eviter.checked && n > 0) while (!travaille(d)) d = plus(d, -1);
    return d;
  }
  function ecart(d, fin) {
    if (!ouvres.checked) return Math.round((fin - d) / JOUR);
    var n = 0; while (d < fin) { if (travaille(d)) n++; d = plus(d, 1); } return n;
  }

  // --- Etapes ---
  function lignes() { return [].slice.call(liste.querySelectorAll('[data-etape]')); }
  function champ(ligne, nom) { return ligne.querySelector('[data-' + nom + ']'); }
  function calculer(ligne) {
    var fin = lire(finale.value), v = champ(ligne, 'jours').value;
    if (fin && v !== '' && Number(v) >= 0) champ(ligne, 'date').value = ecrire(remonter(fin, Math.min(Number(v), 3650)));
  }
  function deduire(ligne) {
    var fin = lire(finale.value), d = lire(champ(ligne, 'date').value);
    champ(ligne, 'jours').value = fin && d && d <= fin ? ecart(d, fin) : '';
  }
  function verifier() {
    var fin = lire(finale.value), auj = lire(ecrire(new Date())), l = lignes();
    l.forEach(function (ligne, i) {
      var d = lire(champ(ligne, 'date').value), m = '';
      if (d && fin && d > fin) m = 'Après la date finale';
      else if (d && fin && ecrire(d) === ecrire(fin)) m = 'Même jour que la date finale : à avancer ?';
      else if (d && d < auj && champ(ligne, 'label').value.trim()) m = 'Date déjà passée : délai à raccourcir ?';
      champ(ligne, 'alerte').textContent = m;
      champ(ligne, 'numero').textContent = 'Étape ' + (i + 1);
    });
    document.getElementById('ajouter').hidden = l.length >= MAX;
  }
  function ajouter() {
    if (lignes().length >= MAX) return;
    var ligne = document.getElementById('modele-etape').content.firstElementChild.cloneNode(true);
    liste.appendChild(ligne); champ(ligne, 'label').focus(); verifier();
  }

  liste.addEventListener('input', function (e) {
    var ligne = e.target.closest('[data-etape]');
    if (e.target.hasAttribute('data-jours')) calculer(ligne);
    if (e.target.hasAttribute('data-date')) deduire(ligne);
    verifier();
  });
  liste.addEventListener('click', function (e) {
    var b = e.target.closest('[data-supprimer]');
    if (b) { b.closest('[data-etape]').remove(); verifier(); actualiser(); }
  });
  document.getElementById('ajouter').addEventListener('click', ajouter);
  finale.addEventListener('input', function () {
    lignes().forEach(function (l) { if (champ(l, 'jours').value !== '') calculer(l); else deduire(l); });
    verifier();
  });
  [ouvres, eviter].forEach(function (c) {
    c.addEventListener('change', function () {
      eviter.disabled = ouvres.checked;
      lignes().forEach(calculer); verifier();
    });
  });

  // --- Couleurs ---
  ['c_main', 'c_alt'].forEach(function (nom) {
    var texte = form.elements[nom], nuancier = document.getElementById(nom + '-nuancier');
    nuancier.addEventListener('input', function () { texte.value = nuancier.value.toUpperCase(); });
    texte.addEventListener('input', function () { if (/^#[0-9a-f]{6}$/i.test(texte.value)) nuancier.value = texte.value; });
  });

  // --- Logo : reduit dans le navigateur avant envoi ---
  var fichier = document.getElementById('logo-fichier'), retirer = document.getElementById('logo-retirer');
  var messageLogo = document.getElementById('logo-message');
  fichier.addEventListener('change', function () {
    var f = fichier.files[0]; if (!f) return;
    var image = new Image(), url = URL.createObjectURL(f);
    image.onload = function () {
      var k = Math.min(1, 600 / image.width, 260 / image.height), c = document.createElement('canvas');
      c.width = Math.max(1, Math.round(image.width * k)); c.height = Math.max(1, Math.round(image.height * k));
      c.getContext('2d').drawImage(image, 0, 0, c.width, c.height);
      form.elements.logo.value = c.toDataURL('image/png'); URL.revokeObjectURL(url);
      retirer.hidden = false; messageLogo.textContent = 'Logo ajouté.'; actualiser();
    };
    image.onerror = function () { messageLogo.textContent = 'Image illisible : choisissez un fichier PNG ou JPG.'; };
    image.src = url;
  });
  retirer.addEventListener('click', function () {
    form.elements.logo.value = ''; fichier.value = ''; retirer.hidden = true; messageLogo.textContent = ''; actualiser();
  });

  // --- Apercu ---
  var image = document.getElementById('apercu-image'), etat = document.getElementById('apercu-etat');
  var minuterie, demande = 0, adresse;
  function actualiser() { clearTimeout(minuterie); minuterie = setTimeout(charger, 600); }
  function charger() {
    var n = ++demande;
    if (finale.value) etat.textContent = 'Mise à jour de l\'aperçu…';
    fetch('/apercu', { method: 'POST', body: new FormData(form) }).then(function (r) {
      return r.ok ? r.blob() : r.text().then(function (t) { throw new Error(r.status === 422 || r.status === 429 ? t : ''); });
    }).then(function (b) {
      if (n !== demande) return;
      if (adresse) URL.revokeObjectURL(adresse);
      adresse = URL.createObjectURL(b); image.src = adresse; image.hidden = false; image.style.opacity = 1;
      etat.textContent = 'Aperçu gratuit. Le filigrane disparaît du fichier final.';
    }).catch(function (e) {
      if (n !== demande) return;
      image.style.opacity = 0.35;
      etat.textContent = e.message && e.message.indexOf('fetch') < 0 ? e.message : "L'aperçu est momentanément indisponible. Votre saisie est conservée.";
    });
  }
  form.addEventListener('input', actualiser);
  form.addEventListener('change', actualiser);

  retirer.hidden = !form.elements.logo.value;
  if (finale.value) lignes().forEach(function (l) { if (!champ(l, 'date').value) calculer(l); else deduire(l); });
  verifier(); charger();
})();
