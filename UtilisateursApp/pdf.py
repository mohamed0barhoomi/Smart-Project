"""
Génération des PDF avec reportlab :
- pdf_liste            : export d'une liste (utilisateurs, plans, abonnements, paiements)
- pdf_facture          : facture d'un paiement (côté client)
- pdf_fiche_utilisateur: fiche complète d'un utilisateur (côté admin)
"""
from decimal import Decimal
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# Mêmes couleurs que le site (static/css/style.css)
VERT = colors.HexColor("#166534")
VERT_CLAIR = colors.HexColor("#e8f1ea")
ENCRE = colors.HexColor("#22251f")
GRIS = colors.HexColor("#8b8f84")
LIGNE = colors.HexColor("#e4e0d5")
FOND = colors.HexColor("#f7f5f0")

_styles = getSampleStyleSheet()
TITRE = ParagraphStyle("titre", parent=_styles["Title"], fontSize=18, textColor=ENCRE, alignment=0, spaceAfter=4)
SOUS_TITRE = ParagraphStyle("sous", parent=_styles["Normal"], fontSize=9, textColor=GRIS, leading=12)
NORMAL = ParagraphStyle("normal", parent=_styles["Normal"], fontSize=9, textColor=ENCRE, leading=12)
CELLULE = ParagraphStyle("cellule", parent=NORMAL, fontSize=8.5, leading=11)
CELLULE_DROITE = ParagraphStyle("cellule_d", parent=CELLULE, alignment=TA_RIGHT)
SECTION = ParagraphStyle("section", parent=_styles["Heading2"], fontSize=12, textColor=VERT, spaceBefore=10, spaceAfter=6)


def _echapper(texte):
    return str(texte).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _pied_de_page(canvas, doc):
    canvas.saveState()
    largeur = doc.pagesize[0]
    canvas.setFont("Helvetica-Bold", 9)
    canvas.setFillColor(VERT)
    canvas.drawString(doc.leftMargin, doc.pagesize[1] - 1.2 * cm, "SmartProjects")
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(GRIS)
    canvas.drawRightString(largeur - doc.rightMargin, doc.pagesize[1] - 1.2 * cm,
                           timezone.localtime().strftime("Généré le %d/%m/%Y à %H:%M"))
    canvas.setStrokeColor(LIGNE)
    canvas.line(doc.leftMargin, 1.4 * cm, largeur - doc.rightMargin, 1.4 * cm)
    canvas.drawRightString(largeur - doc.rightMargin, 0.9 * cm, f"Page {doc.page}")
    canvas.restoreState()


def _tableau(entetes, lignes, largeurs=None, colonnes_droite=()):
    """Tableau avec en-tête vert et lignes alternées. Les cellules sont des Paragraph (retour à la ligne)."""
    donnees = [[Paragraph(f"<b>{_echapper(e)}</b>", CELLULE_DROITE if i in colonnes_droite else CELLULE)
                for i, e in enumerate(entetes)]]
    for ligne in lignes:
        donnees.append([Paragraph(_echapper(v), CELLULE_DROITE if i in colonnes_droite else CELLULE)
                        for i, v in enumerate(ligne)])
    tableau = Table(donnees, colWidths=largeurs, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), VERT_CLAIR),
        ("LINEBELOW", (0, 0), (-1, 0), 1, VERT),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, LIGNE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for i in range(2, len(donnees), 2):
        style.append(("BACKGROUND", (0, i), (-1, i), FOND))
    tableau.setStyle(TableStyle(style))
    return tableau


def _reponse(nom_fichier, elements, paysage=False):
    tampon = BytesIO()
    doc = SimpleDocTemplate(tampon, pagesize=landscape(A4) if paysage else A4,
                            leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=2 * cm, bottomMargin=2 * cm,
                            title=nom_fichier, author="SmartProjects")
    doc.build(elements, onFirstPage=_pied_de_page, onLaterPages=_pied_de_page)
    reponse = HttpResponse(tampon.getvalue(), content_type="application/pdf")
    reponse["Content-Disposition"] = f'attachment; filename="{nom_fichier}.pdf"'
    return reponse


def pdf_liste(titre, entetes, lignes, nom_fichier, filtres=(), resume=None, largeurs=None, colonnes_droite=()):
    """Export d'une liste filtrée et triée, exactement comme à l'écran (sans pagination)."""
    elements = [Paragraph(_echapper(titre), TITRE)]
    infos = f"{len(lignes)} élément{'s' if len(lignes) > 1 else ''}"
    if filtres:
        infos += " · Filtres : " + " · ".join(_echapper(f) for f in filtres)
    elements += [Paragraph(infos, SOUS_TITRE), Spacer(1, 10)]
    if lignes:
        elements.append(_tableau(entetes, lignes, largeurs, colonnes_droite))
    else:
        elements.append(Paragraph("Aucun résultat pour ces critères.", NORMAL))
    if resume:
        elements += [Spacer(1, 10), Paragraph(f"<b>{_echapper(resume)}</b>", NORMAL)]
    return _reponse(nom_fichier, elements, paysage=True)


def _bloc_infos(paires, largeur_libelle=4.5 * cm):
    """Tableau à deux colonnes « libellé / valeur »."""
    donnees = [[Paragraph(f"<font color='#8b8f84'>{_echapper(k)}</font>", NORMAL),
                Paragraph(_echapper(v), NORMAL)] for k, v in paires]
    tableau = Table(donnees, colWidths=[largeur_libelle, None])
    tableau.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, LIGNE),
                                 ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return tableau


def numero_facture(paiement):
    return f"FAC-{paiement.date:%Y}-{paiement.pk:05d}"


def pdf_facture(paiement):
    abonnement = paiement.subscription
    client = abonnement.user
    numero = numero_facture(paiement)
    elements = [
        Paragraph(f"Facture {numero}", TITRE),
        Paragraph(f"Date : {timezone.localtime(paiement.date):%d/%m/%Y %H:%M} · Statut : "
                  f"{paiement.get_status_display()}", SOUS_TITRE),
        Spacer(1, 14),
        Paragraph("Client", SECTION),
        _bloc_infos([("Nom", client.get_full_name() or client.username),
                     ("Nom d'utilisateur", client.username), ("E-mail", client.email)]),
        Paragraph("Détail", SECTION),
        _tableau(["Désignation", "Période", "Méthode", "Montant"],
                 [[f"Abonnement {abonnement.plan.name} ({abonnement.plan.duration_days} jours)",
                   f"{abonnement.start_date:%d/%m/%Y} au {abonnement.end_date:%d/%m/%Y}" if abonnement.end_date else "—",
                   paiement.get_method_display(), f"{paiement.amount} DT"]],
                 largeurs=[7 * cm, 4.5 * cm, 3 * cm, 3.5 * cm], colonnes_droite=(3,)),
        Spacer(1, 10),
        _bloc_infos([("Total payé", f"{paiement.amount} DT")], largeur_libelle=14.5 * cm),
    ]
    if paiement.status == "REFUNDED":
        elements += [Spacer(1, 12), Paragraph("<b>Ce paiement a été remboursé.</b>", NORMAL)]
    elements += [Spacer(1, 30), Paragraph("Merci pour votre confiance. — L'équipe SmartProjects", SOUS_TITRE)]
    return _reponse(numero, elements)


def pdf_fiche_utilisateur(utilisateur, abonnement, paiements, nb_projets=None):
    infos = [
        ("Nom d'utilisateur", utilisateur.username),
        ("Nom complet", utilisateur.get_full_name() or "—"),
        ("E-mail", utilisateur.email),
        ("Téléphone", utilisateur.telephone or "—"),
        ("Rôle", utilisateur.get_role_display()),
        ("Statut", "Actif" if utilisateur.is_active else "Désactivé"),
        ("Inscrit le", f"{timezone.localtime(utilisateur.date_joined):%d/%m/%Y}"),
        ("Dernière connexion", f"{timezone.localtime(utilisateur.last_login):%d/%m/%Y %H:%M}"
                               if utilisateur.last_login else "Jamais"),
    ]
    if nb_projets is not None:
        infos.append(("Projets", str(nb_projets)))
    elements = [Paragraph(f"Fiche utilisateur : {_echapper(utilisateur.username)}", TITRE),
                Spacer(1, 8), Paragraph("Informations", SECTION), _bloc_infos(infos),
                Paragraph("Abonnement en cours", SECTION)]
    if abonnement:
        elements.append(_bloc_infos([
            ("Plan", f"{abonnement.plan.name} ({abonnement.plan.price} DT / {abonnement.plan.duration_days} j)"),
            ("Période", f"{abonnement.start_date:%d/%m/%Y} au "
                        + (f"{abonnement.end_date:%d/%m/%Y}" if abonnement.end_date else "—")),
            ("Statut", f"{abonnement.get_status_display()} · paiement {abonnement.get_payment_status_display().lower()}"),
        ]))
    else:
        elements.append(Paragraph("Aucun abonnement en cours.", NORMAL))

    elements.append(Paragraph("Historique des paiements", SECTION))
    if paiements:
        total = sum((p.amount for p in paiements if p.status == "PAID"), Decimal("0")).quantize(Decimal("0.01"))
        elements += [
            _tableau(["Date", "Plan", "Méthode", "Statut", "Montant"],
                     [[f"{timezone.localtime(p.date):%d/%m/%Y %H:%M}", p.subscription.plan.name,
                       p.get_method_display(), p.get_status_display(), f"{p.amount} DT"] for p in paiements],
                     largeurs=[3.5 * cm, 4.5 * cm, 3.2 * cm, 3 * cm, 3.8 * cm], colonnes_droite=(4,)),
            Spacer(1, 8), Paragraph(f"<b>Total payé (hors remboursements) : {total} DT</b>", NORMAL),
        ]
    else:
        elements.append(Paragraph("Aucun paiement.", NORMAL))
    return _reponse(f"fiche-{utilisateur.username}", elements)
