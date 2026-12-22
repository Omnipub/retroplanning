# frise.py
# Dessin de la frise. Une seule mise en page (composer), quatre sorties : apercu
# filigrane, PNG, PDF vectoriel et PowerPoint modifiable. Ce que le client voit
# avant de payer est donc exactement ce qu'il telecharge.

import base64
import functools
import io
import os
import re

from PIL import Image, ImageDraw, ImageFont

L, H = 1600, 900  # format 16:9, celui d'une diapositive
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "fonts")
ENCRE, GRIS = "#1E293B", "#64748B"
MAX_ETAPES = 12
LOGO_MAX = 900_000  # caracteres base64


# --- Outils ----------------------------------------------------------------

_fonts = {}


def police(taille, gras=False):
    cle = (round(taille), gras)
    if cle not in _fonts:
        _fonts[cle] = ImageFont.truetype(os.path.join(FONTS, "Inter-Bold.ttf" if gras else "Inter-Regular.ttf"), cle[0])
    return _fonts[cle]


def largeur(texte, taille, gras=False):
    return police(taille, gras).getlength(texte)


def rgb(couleur):
    return tuple(int(couleur[i:i + 2], 16) for i in (1, 3, 5))


def contraste(couleur):
    """Texte blanc ou fonce, selon ce qui se lit le mieux sur la couleur choisie."""
    def canal(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(v) for v in rgb(couleur))
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#FFFFFF" if 1.05 / (luminance + 0.05) >= 3 else ENCRE


def eclaircir(couleur, part):
    return "#%02X%02X%02X" % tuple(round(v + (255 - v) * part) for v in rgb(couleur))


def ajuster(texte, taille, maxi, gras=False, mini=14):
    """Reduit la police puis coupe : un texte ne deborde jamais."""
    while taille > mini and largeur(texte, taille, gras) > maxi:
        taille -= 1
    if largeur(texte, taille, gras) > maxi:
        while texte and largeur(texte + "…", taille, gras) > maxi:
            texte = texte[:-1]
        texte = texte.rstrip() + "…"
    return texte, taille


def couper(texte, taille, maxi, lignes_max, gras=False):
    lignes, ligne = [], ""
    for mot in texte.split():
        while largeur(mot, taille, gras) > maxi:  # mot plus large que la carte
            n = len(mot)
            while n > 1 and largeur(mot[:n] + "-", taille, gras) > maxi:
                n -= 1
            if ligne:
                lignes.append(ligne)
                ligne = ""
            lignes.append(mot[:n] + "-")
            mot = mot[n:]
        essai = (ligne + " " + mot).strip()
        if largeur(essai, taille, gras) <= maxi:
            ligne = essai
        else:
            lignes.append(ligne)
            ligne = mot
    if ligne:
        lignes.append(ligne)
    if len(lignes) > lignes_max:
        lignes = lignes[:lignes_max]
        derniere = lignes[-1]
        while derniere and largeur(derniere + "…", taille, gras) > maxi:
            derniere = derniere[:-1]
        lignes[-1] = derniere.rstrip() + "…"
    return lignes


def espacer(souhaits, ecart, mini, maxi):
    """Positions les plus proches des positions souhaitees, dans l'ordre, espacees
    d'au moins `ecart` et contenues dans [mini, maxi] : regression isotone. C'est
    ce qui garantit que deux textes ne se chevauchent jamais."""
    blocs = []
    for i, souhait in enumerate(souhaits):
        blocs.append([souhait - i * ecart, 1])
        while len(blocs) > 1 and blocs[-2][0] > blocs[-1][0]:
            valeur, poids = blocs.pop()
            avant = blocs[-1]
            avant[0] = (avant[0] * avant[1] + valeur * poids) / (avant[1] + poids)
            avant[1] += poids
    base = [valeur for valeur, poids in blocs for _ in range(poids)]
    plafond = maxi - (len(souhaits) - 1) * ecart
    return [min(max(valeur, mini), plafond) + i * ecart for i, valeur in enumerate(base)]


def lire_logo(donnees):
    """Image envoyee par le navigateur (data URL PNG/JPEG), ou None si invalide."""
    m = re.match(r"^data:image/(?:png|jpeg);base64,([A-Za-z0-9+/=]+)$", donnees or "")
    if not m or len(donnees) > LOGO_MAX:
        return None
    try:
        image = Image.open(io.BytesIO(base64.b64decode(m.group(1))), formats=("PNG", "JPEG"))
        if image.width * image.height > 4_000_000:
            return None
        return image.convert("RGBA")
    except Exception:  # noqa: BLE001 -- fichier corrompu : on fait sans logo
        return None


# --- Mise en page ----------------------------------------------------------

def composer(planning):
    """planning : titre, sous_titre, etapes [{label, date}] triees (la derniere est
    la date finale), pied, c_main, c_alt, logo, compte_a_rebours."""
    c1, c2 = planning["c_main"], planning["c_alt"]
    formes = []

    def rect(x, y, w, h, couleur, rayon=0, trait=None):
        formes.append({"t": "rect", "x": x, "y": y, "w": w, "h": h, "c": couleur, "r": rayon, "trait": trait})

    def texte(x, y, valeur, taille, couleur, gras=False):
        formes.append({"t": "texte", "x": x, "y": y, "v": valeur, "s": taille, "c": couleur, "g": gras})

    # En-tete
    rect(0, 0, L, 160, c1)
    sur_c1 = contraste(c1)
    place = L - 120
    logo = lire_logo(planning.get("logo"))
    if logo:
        echelle = min(220 / logo.width, 96 / logo.height)
        lw, lh = logo.width * echelle, logo.height * echelle
        rect(40, 80 - (lh + 20) / 2, lw + 28, lh + 20, "#FFFFFF", 10)
        formes.append({"t": "image", "x": 54, "y": 80 - lh / 2, "w": lw, "h": lh, "img": logo})
        place = L - 2 * (lw + 100)
    valeur, taille = ajuster(planning["titre"], 42, place, True)
    texte(L / 2, 62, valeur, taille, sur_c1, True)
    valeur, taille = ajuster(planning["sous_titre"], 26, place)
    texte(L / 2, 114, valeur, taille, sur_c1)

    # Barre
    etapes = planning["etapes"]
    debut, fin = etapes[0]["date"], etapes[-1]["date"]
    total = max((fin - debut).days, 1)
    xs = [120 + (L - 240) * (e["date"] - debut).days / total for e in etapes]
    if len(etapes) > 1 and debut == fin:
        xs = [120 + (L - 240) * i / (len(etapes) - 1) for i in range(len(etapes))]
    axe = 495
    sous_la_barre = len(formes)  # les traits de liaison passent sous la barre
    rect(100, axe - 22, L - 200, 44, eclaircir(c1, 0.8), 22)
    for i in range(len(etapes) - 1):
        if xs[i + 1] > xs[i]:
            rect(xs[i], axe - 12, xs[i + 1] - xs[i], 24, c1 if i % 2 == 0 else c2)

    # Cartes, en alternance au-dessus et au-dessous ; la date finale est en haut.
    n = len(etapes)
    for haut in (True, False):
        indices = [i for i in range(n) if ((n - 1 - i) % 2 == 0) == haut]
        if not indices:
            continue
        w = min(250, (L - 60 - 14 * (len(indices) - 1)) / len(indices))
        centres = espacer([xs[i] for i in indices], w + 14, 30 + w / 2, L - 30 - w / 2)
        for i, cx in zip(indices, centres):
            etape, finale = etapes[i], i == n - 1
            lignes = couper(etape["label"], 21, w - 20, 4, True)
            jours = (fin - etape["date"]).days
            rebours = planning.get("compte_a_rebours", True) and jours > 0
            h = 12 + 36 + 8 + 27 * len(lignes) + (25 if rebours else 0) + 10
            y = axe - 95 - h if haut else axe + 95
            formes.insert(sous_la_barre, {"t": "ligne", "x1": xs[i], "y1": axe, "x2": cx, "y2": axe - 95 if haut else axe + 95, "c": eclaircir(c1, 0.35)})
            rect(cx - w / 2, y, w, h, eclaircir(c1, 0.86) if finale else "#FFFFFF", 12, c1 if finale else "#CBD5E1")
            rect(cx - 68, y + 12, 136, 36, c1, 8)
            texte(cx, y + 30, etape["date"].strftime("%d/%m/%Y"), 20, sur_c1, True)
            for k, ligne in enumerate(lignes):
                texte(cx, y + 56 + 27 * k + 14, ligne, 21, ENCRE, True)
            if rebours:
                texte(cx, y + 56 + 27 * len(lignes) + 13, f"J-{jours}", 17, GRIS)
    for i, x in enumerate(xs):
        r = 17 if i == n - 1 else 13
        formes.append({"t": "rond", "x": x, "y": axe, "r": r, "c": "#FFFFFF", "trait": c1, "e": 6})

    # Pied de page
    if planning.get("pied"):
        rect(100, 836, L - 200, 2, "#E2E8F0")
        valeur, taille = ajuster(planning["pied"], 21, L - 200, True)
        texte(L / 2, 866, valeur, taille, ENCRE, True)
    return formes


# --- Sorties ---------------------------------------------------------------

def _image(planning, k):
    image = Image.new("RGB", (round(L * k), round(H * k)), "white")
    d = ImageDraw.Draw(image)
    for f in composer(planning):
        if f["t"] == "rect":
            boite = [f["x"] * k, f["y"] * k, (f["x"] + f["w"]) * k - 1, (f["y"] + f["h"]) * k - 1]
            if boite[2] <= boite[0]:
                continue
            d.rounded_rectangle(boite, radius=f["r"] * k, fill=f["c"], outline=f["trait"], width=round(2 * k) if f["trait"] else 0)
        elif f["t"] == "rond":
            d.ellipse([(f["x"] - f["r"]) * k, (f["y"] - f["r"]) * k, (f["x"] + f["r"]) * k, (f["y"] + f["r"]) * k],
                      fill=f["c"], outline=f["trait"], width=round(f["e"] * k))
        elif f["t"] == "ligne":
            d.line([f["x1"] * k, f["y1"] * k, f["x2"] * k, f["y2"] * k], fill=f["c"], width=round(2.5 * k))
        elif f["t"] == "image":
            logo = f["img"].resize((max(1, round(f["w"] * k)), max(1, round(f["h"] * k))), Image.LANCZOS)
            image.paste(logo, (round(f["x"] * k), round(f["y"] * k)), logo)
        else:
            d.text((f["x"] * k, f["y"] * k), f["v"], font=police(f["s"] * k, f["g"]), fill=f["c"], anchor="mm")
    return image


def _octets(image, **options):
    sortie = io.BytesIO()
    image.save(sortie, **options)
    return sortie.getvalue()


def png(planning):
    """PNG 3200 x 1800, dessine plus grand puis reduit pour lisser les contours."""
    return _octets(_image(planning, 3).resize((3200, 1800), Image.LANCZOS), format="PNG", dpi=(240, 240))


def ecran(planning):
    """Image pour une page web : sans filigrane, plus legere que le PNG final."""
    return _octets(_image(planning, 2).resize((1600, 900), Image.LANCZOS), format="PNG")


@functools.lru_cache(maxsize=1)
def _filigrane():
    """Toujours identique : dessine une seule fois. Le recalculer a chaque apercu
    prenait les trois quarts du temps (3 s sur un petit serveur)."""
    marque = Image.new("RGBA", (2000, 2000), (0, 0, 0, 0))
    d = ImageDraw.Draw(marque)
    for ligne, y in enumerate(range(0, 2000, 150)):
        for x in range(-300 + 210 * (ligne % 2), 2000, 420):
            d.text((x, y), "APERÇU", font=police(52, True), fill=(100, 116, 139, 62))
    return marque.rotate(24, resample=Image.BICUBIC).crop((400, 660, 1600, 1335))


def apercu(planning):
    """Apercu gratuit : petite taille et filigrane, impropre a l'usage final."""
    image = _image(planning, 1).resize((1200, 675), Image.LANCZOS).convert("RGBA")
    return _octets(Image.alpha_composite(image, _filigrane()).convert("RGB"), format="PNG")


def pdf(planning):
    """PDF vectoriel, A4 paysage, pret a imprimer."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    for nom in ("Inter-Regular", "Inter-Bold"):
        if nom not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(nom, os.path.join(FONTS, nom + ".ttf")))
    pw, ph = landscape(A4)
    k = pw / L
    # La feuille A4 est plus haute que la frise (16:9) : bandeau en haut de page,
    # pied en bas, et la frise centree entre les deux.
    reste = ph - H * k
    sortie = io.BytesIO()
    c = canvas.Canvas(sortie, pagesize=(pw, ph))
    c.setTitle(planning["titre"])

    def y(v):
        decalage = 0 if v <= 160 else reste if v >= 836 else reste / 2
        return ph - decalage - v * k

    for f in composer(planning):
        if f["t"] in ("rect", "rond"):
            c.setFillColor(f["c"])
            if f["trait"]:
                c.setStrokeColor(f["trait"])
                c.setLineWidth((f.get("e") or 2) * k)
            trait = 1 if f["trait"] else 0
        if f["t"] == "rect":
            if f["w"] > 0:
                rayon = min(f["r"], f["w"] / 2, f["h"] / 2) * k
                if rayon:
                    c.roundRect(f["x"] * k, y(f["y"] + f["h"]), f["w"] * k, f["h"] * k, rayon, stroke=trait, fill=1)
                else:
                    c.rect(f["x"] * k, y(f["y"] + f["h"]), f["w"] * k, f["h"] * k, stroke=trait, fill=1)
        elif f["t"] == "rond":
            c.circle(f["x"] * k, y(f["y"]), (f["r"] - f["e"] / 2) * k, stroke=1, fill=1)
        elif f["t"] == "ligne":
            c.setStrokeColor(f["c"])
            c.setLineWidth(2.5 * k)
            c.line(f["x1"] * k, y(f["y1"]), f["x2"] * k, y(f["y2"]))
        elif f["t"] == "image":
            c.drawImage(ImageReader(f["img"]), f["x"] * k, y(f["y"] + f["h"]), f["w"] * k, f["h"] * k, mask="auto")
        else:
            c.setFillColor(f["c"])
            c.setFont("Inter-Bold" if f["g"] else "Inter-Regular", f["s"] * k)
            c.drawCentredString(f["x"] * k, y(f["y"] + f["s"] * 0.36), f["v"])
    c.save()
    return sortie.getvalue()


def pptx(planning):
    """Diapositive 16:9 dont chaque texte et chaque forme reste modifiable."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Emu, Pt

    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = Emu(12192000), Emu(6858000)
    k = 12192000 / L
    formes = presentation.slides.add_slide(presentation.slide_layouts[6]).shapes

    def e(v):
        return Emu(round(v * k))

    def couleur(v):
        return RGBColor(*rgb(v))

    def sans_style(forme):
        """Retire le style par defaut d'Office (ombre portee)."""
        for style in forme._element.findall("{http://schemas.openxmlformats.org/presentationml/2006/main}style"):
            forme._element.remove(style)

    for f in composer(planning):
        if f["t"] in ("rect", "rond"):
            if f["t"] == "rect":
                if f["w"] <= 0:
                    continue
                forme = formes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if f["r"] else MSO_SHAPE.RECTANGLE,
                                         e(f["x"]), e(f["y"]), e(f["w"]), e(f["h"]))
                if f["r"]:
                    forme.adjustments[0] = min(0.5, f["r"] / min(f["w"], f["h"]))
            else:
                r = f["r"] - f["e"] / 2
                forme = formes.add_shape(MSO_SHAPE.OVAL, e(f["x"] - r), e(f["y"] - r), e(2 * r), e(2 * r))
            sans_style(forme)
            forme.fill.solid()
            forme.fill.fore_color.rgb = couleur(f["c"])
            if f["trait"]:
                forme.line.color.rgb = couleur(f["trait"])
                forme.line.width = e(f.get("e") or 2)
            else:
                forme.line.fill.background()
        elif f["t"] == "ligne":
            trait = formes.add_connector(MSO_CONNECTOR.STRAIGHT, e(f["x1"]), e(f["y1"]), e(f["x2"]), e(f["y2"]))
            sans_style(trait)
            trait.line.color.rgb = couleur(f["c"])
            trait.line.width = e(2.5)
        elif f["t"] == "image":
            formes.add_picture(io.BytesIO(_octets(f["img"], format="PNG")), e(f["x"]), e(f["y"]), e(f["w"]), e(f["h"]))
        else:
            w = largeur(f["v"], f["s"], f["g"]) + 30
            h = f["s"] * 1.5
            zone = formes.add_textbox(e(f["x"] - w / 2), e(f["y"] - h / 2), e(w), e(h)).text_frame
            zone.margin_left = zone.margin_right = zone.margin_top = zone.margin_bottom = 0
            zone.word_wrap = False
            zone.vertical_anchor = MSO_ANCHOR.MIDDLE
            paragraphe = zone.paragraphs[0]
            paragraphe.alignment = PP_ALIGN.CENTER
            run = paragraphe.add_run()
            run.text = f["v"]
            run.font.name = "Arial"
            run.font.size = Pt(round(f["s"] * 0.6 * 2) / 2)
            run.font.bold = f["g"]
            run.font.color.rgb = couleur(f["c"])
    sortie = io.BytesIO()
    presentation.save(sortie)
    return sortie.getvalue()


FORMATS = {
    "png": (png, "image/png"),
    "pdf": (pdf, "application/pdf"),
    "pptx": (pptx, "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
}
