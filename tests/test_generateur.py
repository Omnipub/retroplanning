# Nouveau generateur : mise en page, exports, apercu, saisie.
import io
import itertools
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from PIL import Image

import frise
from templates_secteurs import TEMPLATES_SECTEURS
from test_fiabilite import _commander, _revenir_de_stripe
from test_stripe_billing import app_module, client  # noqa: F401

FIN = datetime(2027, 3, 16)


def _planning(ecarts, **champs):
    etapes = [{"label": f"Validation du bon à tirer et des objets n° {i}", "date": FIN - timedelta(days=e)}
              for i, e in enumerate(sorted(ecarts, reverse=True))]
    return {"titre": "RÉTROPLANNING", "sous_titre": "Salon | Client", "etapes": etapes + [{"label": "Jour J", "date": FIN}],
            "pied": "Agence", "c_main": "#3F8078", "c_alt": "#75A097", **champs}


@pytest.mark.parametrize("ecarts", [
    [1], [0], [0, 0, 0], [90, 15, 12, 8, 6, 4], list(range(1, 13)), [365] + list(range(1, 12)), [300, 299, 298, 2, 1],
])
def test_aucune_carte_ne_se_chevauche_ni_ne_deborde(ecarts):
    cartes = [f for f in frise.composer(_planning(ecarts)) if f["t"] == "rect" and f["r"] == 12]
    assert len(cartes) == len(ecarts) + 1
    for c in cartes:
        assert c["x"] >= 0 and c["x"] + c["w"] <= frise.L and c["y"] >= 160 and c["y"] + c["h"] <= 836
    for a, b in itertools.combinations(cartes, 2):
        assert (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"]
                or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"])


@pytest.mark.parametrize("texte", ["Anticonstitutionnellement" * 4, "un deux trois " * 20, "é"])
def test_texte_long_reste_dans_la_carte(texte):
    lignes = frise.couper(texte, 21, 190, 4, True)
    assert 1 <= len(lignes) <= 4 and all(frise.largeur(l, 21, True) <= 190 for l in lignes)


def test_texte_lisible_sur_couleur_claire():
    assert frise.contraste("#FACC15") == frise.ENCRE and frise.contraste("#3F8078") == "#FFFFFF"


def test_powerpoint_modifiable():
    from pptx import Presentation

    diapo = Presentation(io.BytesIO(frise.pptx(_planning([30, 10])))).slides[0]
    textes = [s.text_frame.text for s in diapo.shapes if s.has_text_frame]
    assert "RÉTROPLANNING" in textes and "16/03/2027" in textes and "Jour J" in textes


def test_apercu_filigrane_plus_petit_que_le_fichier_final():
    planning = _planning([30, 10])
    assert Image.open(io.BytesIO(frise.apercu(planning))).size == (1200, 675)
    assert Image.open(io.BytesIO(frise.png(planning))).size == (3200, 1800)


@pytest.mark.parametrize("logo", ["", "n'importe quoi", "data:image/png;base64,AAAA", "data:image/svg+xml;base64,AAAA"])
def test_logo_invalide_ignore(logo):
    assert frise.lire_logo(logo) is None
    frise.png(_planning([10], logo=logo))


def test_trois_formats_apres_paiement(client):  # noqa: F811
    _, token = _commander(client)
    assert client.get(f"/download/pptx/{token}").status_code == 403
    page = _revenir_de_stripe(client, token).get_data(as_text=True)
    for fmt, signature in (("png", b"\x89PNG"), ("pdf", b"%PDF"), ("pptx", b"PK")):
        assert f"/download/{fmt}/{token}" in page
        assert client.get(f"/download/{fmt}/{token}").data.startswith(signature)


def test_apercu_gratuit_et_message_si_incomplet(client):  # noqa: F811
    saisie = {"evenement": "Salon", "client": "X", "date_event": "2027-03-16", "etape_label": ["BAT", ""], "etape_date": ["2027-03-01", ""]}
    assert client.post("/apercu", data=saisie).mimetype == "image/png"
    assert client.post("/apercu", data={}).status_code == 422
    assert [client.post("/apercu", data=saisie).status_code for _ in range(45)][-1] == 429


def test_etape_apres_la_date_finale_refusee_sans_perdre_la_saisie(client):  # noqa: F811
    response, token = _commander(client, date1="2026-09-01")
    page = response.get_data(as_text=True)
    assert response.status_code == 400 and token is None
    assert "après la date finale" in page and 'value="Evenement Test"' in page and 'value="2026-09-01"' in page


def test_paiement_annule_la_saisie_se_reprend(client):  # noqa: F811
    _, token = _commander(client)
    assert f"reprendre={token}" in client.get(f"/cancel?token={token}").get_data(as_text=True)
    assert 'value="Evenement Test"' in client.get(f"/formulaire?reprendre={token}").get_data(as_text=True)
    _revenir_de_stripe(client, token)
    assert "Evenement Test" not in client.get(f"/formulaire?reprendre={token}").get_data(as_text=True)


@pytest.mark.parametrize("slug", list(TEMPLATES_SECTEURS))
def test_modeles_avec_delais(client, slug):  # noqa: F811
    modele = TEMPLATES_SECTEURS[slug]
    assert len(modele["jours"]) == len(modele["etapes"]) - 1 <= frise.MAX_ETAPES
    assert modele["jours"] == sorted(modele["jours"], reverse=True)
    page = client.get(f"/formulaire?modele={slug}").get_data(as_text=True)
    assert f'value="{modele["jours"][0]}"' in page


def test_admin_genere_sans_paiement(client):  # noqa: F811
    saisie = {"evenement": "Salon", "client": "X", "date_event": "2027-03-16", "etape_label": "BAT", "etape_date": "2027-03-01", "format": "pdf"}
    assert client.post("/admin/generate", data=saisie).status_code == 302
    with client.session_transaction() as session:
        session["admin"] = True
    assert client.post("/admin/generate", data=saisie).data.startswith(b"%PDF")


def test_ancienne_commande_toujours_telechargeable(app_module, client):  # noqa: F811
    ancienne = {"token": "abc", "paid": True, "nom_client": "X", "nom_evenement": "Y", "phone": "", "email": "a@b.fr", "web": "",
                "footer_societe": "", "c_main": "#3F8078", "c_alt": "#75A097", "steps_raw": [["BAT", "2026-08-01"]], "date_event": "2026-08-15"}
    with app_module.app.app_context():
        app_module.save_order("abc", ancienne)
        assert app_module.planning_visuel(ancienne)["pied"] == "a@b.fr"
    assert client.get("/download/png/abc").status_code == 200


@pytest.mark.parametrize("page", ["/", "/formulaire", "/cgv", "/blog", "/admin"])
def test_feuille_de_style_versionnee(app_module, client, page):  # noqa: F811
    assert f"tailwind.css?v={app_module.VERSION_STATIQUE}" in client.get(page).get_data(as_text=True)


def test_filigrane_dessine_une_seule_fois_et_toujours_present():
    planning = _planning([30, 10])
    premier = frise.apercu(planning)
    assert frise._filigrane() is frise._filigrane()
    assert frise.apercu(planning) == premier
    nu = frise._image(planning, 1).resize((1200, 675), Image.LANCZOS)
    assert Image.open(io.BytesIO(premier)).tobytes() != nu.tobytes()
