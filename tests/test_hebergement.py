"""Demenagement de Render vers le VPS OVH."""
from unittest.mock import patch

import pytest
from sqlalchemy.exc import OperationalError

from test_stripe_billing import app_module, client  # noqa: F401


@pytest.mark.parametrize("render, nom", [("true", "Render Services, Inc."), (None, "OVH SAS")])
def test_la_mention_d_hebergeur_suit_le_serveur(client, monkeypatch, render, nom):  # noqa: F811
    monkeypatch.delenv("RENDER", raising=False)
    if render:
        monkeypatch.setenv("RENDER", render)
    for page in ("/mentions-legales", "/confidentialite"):
        assert nom in client.get(page).get_data(as_text=True)


def test_deux_processus_qui_creent_les_tables_en_meme_temps(app_module):  # noqa: F811
    erreur = OperationalError("CREATE TABLE", {}, Exception("already exists"))
    with app_module.app.app_context(), patch.object(app_module.time, "sleep"):
        with patch.object(app_module.db, "create_all", side_effect=[erreur, None]) as creer:
            app_module.creer_tables()
            assert creer.call_count == 2
        with patch.object(app_module.db, "create_all", side_effect=erreur):
            with pytest.raises(OperationalError):
                app_module.creer_tables()
