"""Render three invented Romanian employment documents with independent labels."""
import json
from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parents[1] / "tests/extraction/fixtures_ro"
COLUMNS = (
    ("employee", "Salariat", "Numele complet al salariatului", "text"),
    ("national_id", "CNP", "Codul numeric personal al salariatului", "text"),
    ("position", "Funcția", "Funcția sau postul ocupat, fără codul COR", "text"),
    ("cor", "Cod COR", "Codul COR al funcției", "text"),
    ("start", "Data începerii", "Data de la care salariatul începe activitatea; la un act "
     "adițional, data de la care se aplică modificarea", "date"),
    ("salary", "Salariu brut", "Salariul de bază lunar brut în vigoare după acest document",
     "decimal"),
    ("hours", "Ore pe săptămână", "Numărul de ore de lucru pe săptămână", "integer"),
    ("leave", "Zile concediu", "Zile de concediu de odihnă anual", "integer"),
    ("notice", "Zile preaviz concediere", "Zile de preaviz în cazul concedierii, nu al demisiei",
     "integer"),
)
# Invented people and companies. County code 99 does not exist, so no CNP can be real.
CASES = (
    ("contract-ionescu", (
        "CONTRACT INDIVIDUAL DE MUNCĂ nr. 112 din 20.02.2026",
        "Părțile contractului: Angajatorul EXEMPLU LOGISTIC SRL, cod fiscal RO00000112, "
        "reprezentată de Radu Test, în calitate de administrator, și salariatul Ionescu "
        "Ștefan-Țepeș, CNP 1800101990014, domiciliat în Ploiești.",
        "Durata contractului: nedeterminată, salariatul urmând să înceapă activitatea la data "
        "de 1 martie 2026.",
        "Felul muncii: funcția de Operator depozit, cod COR 432111.",
        "Durata muncii: o normă întreagă, durata timpului de lucru fiind de 8 ore/zi, "
        "40 ore/săptămână.",
        "Concediul anual de odihnă este de 21 zile lucrătoare.",
        "Salariul de bază lunar brut: 7.850 lei. Data la care se plătește salariul este 10 a lunii.",
        "Perioada de probă este de 90 zile calendaristice. Perioada de preaviz în cazul demisiei "
        "este de 15 zile lucrătoare; perioada de preaviz în cazul concedierii este de 20 zile "
        "lucrătoare."),
     ("Ionescu Ștefan-Țepeș", "1800101990014", "Operator depozit", "432111", "2026-03-01",
      "7850", 40, 21, 20)),
    ("contract-marin", (
        "CONTRACT INDIVIDUAL DE MUNCĂ PE DURATĂ DETERMINATĂ nr. 118/02.03.2026",
        "Încheiat între MODEL CONSULT S.R.L., CUI RO00000118, denumită angajator, și "
        "Marin Ăstrid-Ioana, CNP 2900515990021, în calitate de salariată.",
        "Contractul se încheie pe durată determinată, de la 16.03.2026 până la 15.03.2027.",
        "Salariata va ocupa postul de Specialist resurse umane (COR 242314), cu program de "
        "40 ore pe săptămână.",
        "Salariul brut lunar este de 9.432,50 RON, la care se adaugă tichete de masă de "
        "40 lei/zi lucrată.",
        "Concediul de odihnă anual: 24 de zile lucrătoare. Perioada de probă: 30 zile lucrătoare.",
        "Preavizul la concediere este de 20 zile lucrătoare, iar la demisie de 10 zile lucrătoare."),
     ("Marin Ăstrid-Ioana", "2900515990021", "Specialist resurse umane", "242314", "2026-03-16",
      "9432.50", 40, 24, 20)),
    ("amendment-ionescu", (
        "ACT ADIȚIONAL nr. 1 din 25.08.2026 la contractul individual de muncă nr. 112 din 20.02.2026",
        "Părțile: EXEMPLU LOGISTIC SRL, în calitate de angajator, și Ionescu Ștefan-Țepeș, "
        "CNP 1800101990014, în calitate de salariat.",
        "Începând cu data de 1 septembrie 2026, salariul de bază lunar brut se modifică de la "
        "7.850 lei la 8.900 lei.",
        "Celelalte clauze ale contractului individual de muncă rămân neschimbate."),
     ("Ionescu Ștefan-Țepeș", "1800101990014", None, None, "2026-09-01", "8900", None, None, None)),
)


def build(root: Path = ROOT) -> None:
    """Write the documents, their labels and a manifest for scripts/evaluate_extraction.py."""
    (root / "labels").mkdir(parents=True, exist_ok=True)
    columns = [{"id": key, "label": label, "description": description, "kind": kind,
                "thousands_separator": ".", "decimal_separator": ",",
                **({"date_order": "DMY"} if kind == "date" else {})}
               for key, label, description, kind in COLUMNS]
    cases = []
    for name, paragraphs, values in CASES:
        doc = Document()
        for paragraph in paragraphs:
            doc.add_paragraph(paragraph)
        doc.save(root / f"{name}.docx")
        labels = dict(zip((column["id"] for column in columns), values))
        (root / "labels" / f"{name}.json").write_text(
            json.dumps(labels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        cases.append({"id": name, "file": f"{name}.docx", "columns": columns,
                      "labels": f"labels/{name}.json"})
    (root / "manifest.json").write_text(
        json.dumps({"cases": cases}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Created three Romanian fixtures.")


if __name__ == "__main__":
    build()
