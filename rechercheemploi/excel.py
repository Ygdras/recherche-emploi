"""Export Excel des offres et des candidatures."""
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.formatting.rule import ColorScaleRule

ENTETES = ["Score", "Titre", "Entreprise", "Lieu", "Trajet (min)", "Contrat", "Salaire", "Salaire min (€ brut/mois)",
           "Source", "Publiée le", "Toujours en ligne", "Vérifiée le", "Statut candidature", "Candidature le",
           "Relance le", "Contact", "Mots communs avec le CV", "Notes", "Lien"]
LARGEURS = [8, 45, 28, 26, 12, 11, 30, 14, 14, 12, 12, 12, 16, 14, 12, 28, 35, 30, 50]


def exporter(lignes: list[dict], chemin: str) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Offres"
    ws.append(ENTETES)
    for d in lignes:
        o = d["offre"]
        trajet = None if o.trajet_min is None else (f"~{int(o.trajet_min)}" if o.trajet_estime else int(o.trajet_min))
        ws.append([o.score, o.titre, o.entreprise, o.lieu, trajet, o.contrat, o.salaire_texte, round(o.salaire_min / 12) if o.salaire_min else None,
                   o.source, o.date_publication, d.get("en_ligne", ""), d.get("verifiee_le", ""), d.get("statut", ""),
                   d.get("candidature_le", ""), d.get("relance_le", ""), o.email_contact, ", ".join(o.mots_communs),
                   d.get("notes", ""), o.url])
    for i, w in enumerate(LARGEURS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E78")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    lien_col = len(ENTETES)
    for r in range(2, ws.max_row + 1):
        c = ws.cell(r, lien_col)
        if c.value:
            c.hyperlink = c.value
            c.value = "Ouvrir l'offre"
            c.font = Font(color="0563C1", underline="single")
        if ws.cell(r, 11).value == "Non":
            for cc in ws[r]:
                cc.font = Font(color="999999", strike=cc.column != lien_col)
    if ws.max_row > 1:
        ref = f"A1:{get_column_letter(len(ENTETES))}{ws.max_row}"
        t = Table(displayName="Offres", ref=ref)
        t.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
        ws.add_table(t)
        ws.conditional_formatting.add(f"A2:A{ws.max_row}", ColorScaleRule(
            start_type="num", start_value=0, start_color="F8696B", mid_type="num", mid_value=50,
            mid_color="FFEB84", end_type="num", end_value=100, end_color="63BE7B"))
    ws.freeze_panes = "C2"
    wb.save(chemin)
