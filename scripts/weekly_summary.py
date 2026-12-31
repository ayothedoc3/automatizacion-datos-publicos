#!/usr/bin/env python3
"""
Resumen semanal de licitaciones públicas (PLACSP) / Weekly summary of public tenders (PLACSP).

Proyecto demo de Ayokunle Ademola-John – no es un contrato con un cliente.
Demo project by Ayokunle Ademola-John – not a client contract.

Descarga el feed Atom de sindicación de la Plataforma de Contratación del Sector Público
(licitaciones publicadas en los perfiles del contratante alojados en PLACSP), limpia los datos
y genera un resumen semanal en Markdown y HTML, más un CSV con los registros limpios.

Uso / usage:
  python scripts/weekly_summary.py                 # últimos 7 días / last 7 days
  python scripts/weekly_summary.py --days 7 --max-pages 80
  python scripts/weekly_summary.py --from-dir data/raw   # reprocesar ficheros locales
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import os
import re
import sys
from zoneinfo import ZoneInfo
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from urllib.parse import urlparse

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED = "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom"
# El servidor rechaza clientes sin un User-Agent de navegador.
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
    "cbc-place-ext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2",
    "cac-place-ext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2",
}

STATUS = {
    "PRE": ("Anuncio previo", "Prior notice"),
    "PUB": ("En plazo", "Open for tenders"),
    "EV": ("Pendiente de adjudicación", "Pending award"),
    "ADJ": ("Adjudicada", "Awarded"),
    "RES": ("Resuelta", "Concluded"),
    "ANUL": ("Anulada", "Cancelled"),
}
TYPES = {
    "1": ("Suministros", "Goods"),
    "2": ("Servicios", "Services"),
    "3": ("Obras", "Works"),
    "21": ("Gestión de servicios públicos", "Public services management"),
    "22": ("Concesión de servicios", "Services concession"),
    "31": ("Concesión de obras públicas", "Public works concession"),
    "32": ("Concesión de obras", "Works concession"),
    "40": ("Colaboración público-privada", "Public-private partnership"),
    "7": ("Administrativo especial", "Special administrative"),
    "8": ("Privado", "Private"),
    "50": ("Patrimonial", "Patrimonial"),
}
PROCEDURES = {
    "1": ("Abierto", "Open"),
    "2": ("Restringido", "Restricted"),
    "3": ("Negociado sin publicidad", "Negotiated without publicity"),
    "4": ("Negociado con publicidad", "Negotiated with publicity"),
    "5": ("Diálogo competitivo", "Competitive dialogue"),
    "6": ("Contrato menor", "Minor contract"),
    "7": ("Derivado de acuerdo marco", "Based on a framework agreement"),
    "8": ("Concurso de proyectos", "Design contest"),
    "9": ("Abierto simplificado", "Simplified open"),
    "10": ("Asociación para la innovación", "Innovation partnership"),
    "11": ("Derivado de asociación para la innovación", "Based on an innovation partnership"),
    "12": ("Basado en un sistema dinámico de adquisición", "Based on a dynamic purchasing system"),
    "13": ("Licitación con negociación", "Competitive procedure with negotiation"),
    "14": ("Abierto simplificado abreviado", "Abbreviated simplified open"),
    "100": ("Normas internas", "Internal rules"),
    "999": ("Otros", "Other"),
}


def clean_text(s: str | None) -> str:
    if not s:
        return ""
    return re.sub(r"\s+", " ", s).strip()


def to_float(s: str | None):
    try:
        return float(s) if s not in (None, "") else None
    except ValueError:
        return None


def rewrite_host(url: str) -> str:
    # Los enlaces "next" apuntan a contrataciondelestado.es, que rechaza estas peticiones.
    return url.replace("https://contrataciondelestado.es/sindicacion/", "https://contrataciondelsectorpublico.gob.es/sindicacion/")


def fetch(session: requests.Session, url: str, retries: int = 3) -> bytes:
    last = None
    for attempt in range(retries):
        try:
            r = session.get(url, timeout=120)
            if r.status_code == 200 and b"<feed" in r.content[:2000]:
                return r.content
            last = f"HTTP {r.status_code}, {len(r.content)} bytes"
        except requests.RequestException as e:  # red / network
            last = str(e)
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"No se pudo descargar {url}: {last}")


def download_pages(since: dt.datetime, max_pages: int, raw_dir: str | None) -> list[bytes]:
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept": "application/atom+xml, application/xml;q=0.9, */*;q=0.8"})
    url = FEED
    pages: list[bytes] = []
    seen = set()
    while url and len(pages) < max_pages and url not in seen:
        seen.add(url)
        content = fetch(session, url)
        pages.append(content)
        if raw_dir:
            os.makedirs(raw_dir, exist_ok=True)
            with open(os.path.join(raw_dir, f"page_{len(pages):03d}.atom"), "wb") as f:
                f.write(content)
        root = ET.fromstring(content)
        updated = [e.findtext("atom:updated", default="", namespaces=NS) for e in root.findall("atom:entry", NS)]
        oldest = min((parse_dt(u) for u in updated if u), default=None)
        print(f"página {len(pages)}: {len(updated)} entradas, la más antigua {oldest}", file=sys.stderr)
        nxt = None
        for link in root.findall("atom:link", NS):
            if link.get("rel") == "next":
                nxt = rewrite_host(link.get("href"))
        if oldest is not None and oldest < since:
            break
        url = nxt
        time.sleep(1.5)
    return pages


def parse_dt(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.strip())


def first_text(el, path):
    x = el.find(path, NS)
    return clean_text(x.text) if x is not None else ""


def parse_entry(entry) -> dict:
    cfs = entry.find("cac-place-ext:ContractFolderStatus", NS)
    rec = {
        "id": clean_text(entry.findtext("atom:id", default="", namespaces=NS)),
        "expediente": "",
        "titulo": clean_text(entry.findtext("atom:title", default="", namespaces=NS)),
        "actualizado": clean_text(entry.findtext("atom:updated", default="", namespaces=NS)),
        "enlace": "",
        "estado": "",
        "organo": "",
        "tipo_organo": "",
        "tipo_contrato": "",
        "procedimiento": "",
        "cpv": "",
        "importe_sin_iva": None,
        "valor_estimado": None,
        "provincia": "",
        "nuts": "",
        "fecha_limite": "",
        "hora_limite": "",
        "adjudicatario": "",
        "importe_adjudicacion": None,
    }
    link = entry.find("atom:link", NS)
    if link is not None:
        rec["enlace"] = link.get("href", "")
    if cfs is None:
        return rec
    rec["expediente"] = first_text(cfs, "cbc:ContractFolderID")
    rec["estado"] = first_text(cfs, "cbc-place-ext:ContractFolderStatusCode")
    party = cfs.find("cac-place-ext:LocatedContractingParty", NS)
    if party is not None:
        rec["tipo_organo"] = first_text(party, "cbc:ContractingPartyTypeCode")
        rec["organo"] = first_text(party, "cac:Party/cac:PartyName/cbc:Name")
    proj = cfs.find("cac:ProcurementProject", NS)
    if proj is not None:
        rec["tipo_contrato"] = first_text(proj, "cbc:TypeCode")
        rec["importe_sin_iva"] = to_float(first_text(proj, "cac:BudgetAmount/cbc:TaxExclusiveAmount"))
        rec["valor_estimado"] = to_float(first_text(proj, "cac:BudgetAmount/cbc:EstimatedOverallContractAmount"))
        cpv = proj.find("cac:RequiredCommodityClassification/cbc:ItemClassificationCode", NS)
        rec["cpv"] = clean_text(cpv.text) if cpv is not None else ""
        rec["provincia"] = first_text(proj, "cac:RealizedLocation/cbc:CountrySubentity")
        rec["nuts"] = first_text(proj, "cac:RealizedLocation/cbc:CountrySubentityCode")
    proc = cfs.find("cac:TenderingProcess", NS)
    if proc is not None:
        rec["procedimiento"] = first_text(proc, "cbc:ProcedureCode")
        rec["fecha_limite"] = first_text(proc, "cac:TenderSubmissionDeadlinePeriod/cbc:EndDate")
        rec["hora_limite"] = first_text(proc, "cac:TenderSubmissionDeadlinePeriod/cbc:EndTime")
    res = cfs.find("cac:TenderResult", NS)
    if res is not None:
        rec["adjudicatario"] = first_text(res, "cac:WinningParty/cac:PartyName/cbc:Name")
        rec["importe_adjudicacion"] = to_float(first_text(res, "cac:AwardedTenderedProject/cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount"))
    return rec


def parse_pages(pages: list[bytes]) -> tuple[list[dict], dict]:
    rows = []
    bad = 0
    for content in pages:
        root = ET.fromstring(content)
        for e in root.findall("atom:entry", NS):
            try:
                rows.append(parse_entry(e))
            except Exception:
                bad += 1
    stats = {"entradas_leidas": len(rows) + bad, "entradas_con_error": bad}
    # limpieza: descartar registros sin identificador o sin título; deduplicar por id quedándose con la versión más reciente
    rows = [r for r in rows if r["id"] and r["titulo"]]
    stats["descartadas_sin_id_o_titulo"] = stats["entradas_leidas"] - bad - len(rows)
    latest: dict[str, dict] = {}
    for r in rows:
        prev = latest.get(r["id"])
        if prev is None or r["actualizado"] > prev["actualizado"]:
            latest[r["id"]] = r
    stats["duplicados_eliminados"] = len(rows) - len(latest)
    return list(latest.values()), stats


# ---------------- formato / formatting ----------------
def fmt_int(n, lang):
    s = f"{int(round(n)):,}"
    return s.replace(",", ".") if lang == "es" else s


def fmt_eur(n, lang):
    if n is None:
        return "–"
    if abs(n) >= 1e6:
        v = f"{n / 1e6:,.1f}"
        return (v.replace(",", "X").replace(".", ",").replace("X", ".") if lang == "es" else v) + (" M€" if lang == "es" else " € million")
    return fmt_int(n, lang) + " €"


def fmt_date(d: dt.date, lang):
    if lang == "es":
        meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
        return f"{d.day} de {meses[d.month - 1]} de {d.year}"
    return d.strftime("%-d %B %Y")


def label(mapping, code, lang):
    if code in mapping:
        return mapping[code][0 if lang == "es" else 1]
    return ("Sin dato" if lang == "es" else "Not stated") if not code else code


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "/") for c in r) + " |")
    return "\n".join(out)


def short(s, n=110):
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def build_summary(rows, stats, start: dt.datetime, end: dt.datetime, pages: int, lang: str) -> str:
    es = lang == "es"
    in_window = [r for r in rows if r["actualizado"] and start <= parse_dt(r["actualizado"]) <= end]
    today = end.date()
    horizon = today + dt.timedelta(days=14)
    open_ = [r for r in in_window if r["estado"] == "PUB"]
    closing = []
    for r in open_:
        if r["fecha_limite"]:
            try:
                d = dt.date.fromisoformat(r["fecha_limite"])
            except ValueError:
                continue
            if today <= d <= horizon:
                closing.append((d, r))
    closing.sort(key=lambda x: (x[0], x[1]["hora_limite"]))
    total_open = sum(r["importe_sin_iva"] or 0 for r in open_)
    amounts = sorted(r["importe_sin_iva"] for r in open_ if r["importe_sin_iva"])
    median = amounts[len(amounts) // 2] if amounts else None

    L = []
    if es:
        L.append(f"# Resumen semanal de licitaciones públicas (PLACSP)\n")
        L.append(f"**Periodo:** actualizaciones del {fmt_date(start.date(), 'es')} al {fmt_date(end.date(), 'es')} · **Generado:** {end.strftime('%d/%m/%Y %H:%M')} (hora de Madrid)\n")
        L.append("> Proyecto demo de Ayokunle Ademola-John – no es un contrato con un cliente.\n")
        L.append("## Cifras principales\n")
        L.append(md_table(["Indicador", "Valor"], [
            ["Expedientes actualizados en el periodo", fmt_int(len(in_window), "es")],
            ["En plazo de presentación", fmt_int(len(open_), "es")],
            ["Importe total sin IVA de los expedientes en plazo", fmt_eur(total_open, "es")],
            ["Importe mediano sin IVA de los expedientes en plazo", fmt_eur(median, "es")],
            ["Expedientes en plazo que cierran en los próximos 14 días", fmt_int(len(closing), "es")],
        ]))
    else:
        L.append(f"# Weekly summary of public tenders (PLACSP)\n")
        L.append(f"**Period:** updates from {fmt_date(start.date(), 'en')} to {fmt_date(end.date(), 'en')} · **Generated:** {end.strftime('%d/%m/%Y %H:%M')} (Madrid time)\n")
        L.append("> Demo project by Ayokunle Ademola-John – not a client contract.\n")
        L.append("## Key figures\n")
        L.append(md_table(["Indicator", "Value"], [
            ["Tender files updated in the period", fmt_int(len(in_window), "en")],
            ["Open for tenders", fmt_int(len(open_), "en")],
            ["Total amount excl. VAT of files open for tenders", fmt_eur(total_open, "en")],
            ["Median amount excl. VAT of files open for tenders", fmt_eur(median, "en")],
            ["Open files closing in the next 14 days", fmt_int(len(closing), "en")],
        ]))
    L.append("")

    def breakdown(title_es, title_en, key, mapping, h_es, h_en):
        c = Counter(r[key] for r in in_window)
        amt = defaultdict(float)
        for r in in_window:
            amt[r[key]] += r["importe_sin_iva"] or 0
        rows_ = [[label(mapping, k, lang), fmt_int(v, lang), f"{(100 * v / max(1, len(in_window))):.1f}".replace(".", "," if es else ".") + " %", fmt_eur(amt[k], lang)] for k, v in c.most_common()]
        L.append(f"## {title_es if es else title_en}\n")
        L.append(md_table([h_es if es else h_en, "Expedientes" if es else "Files", "%", "Importe sin IVA" if es else "Amount excl. VAT"], rows_))
        L.append("")

    breakdown("Por estado", "By status", "estado", STATUS, "Estado", "Status")
    breakdown("Por tipo de contrato", "By contract type", "tipo_contrato", TYPES, "Tipo", "Type")
    breakdown("Por procedimiento", "By procedure", "procedimiento", PROCEDURES, "Procedimiento", "Procedure")

    L.append("## Órganos de contratación con más expedientes\n" if es else "## Contracting authorities with the most files\n")
    buyers = Counter(r["organo"] for r in in_window if r["organo"])
    L.append(md_table(["Órgano de contratación" if es else "Contracting authority", "Expedientes" if es else "Files"], [[short(k, 90), fmt_int(v, lang)] for k, v in buyers.most_common(10)]))
    L.append("")

    L.append("## Provincias con más expedientes (lugar de ejecución)\n" if es else "## Provinces with the most files (place of performance)\n")
    prov = Counter(r["provincia"] for r in in_window if r["provincia"])
    L.append(md_table(["Provincia" if es else "Province", "Expedientes" if es else "Files"], [[k, fmt_int(v, lang)] for k, v in prov.most_common(10)]))
    L.append("")

    L.append("## Próximos cierres de plazo (14 días)\n" if es else "## Upcoming deadlines (14 days)\n")
    if closing:
        trows = []
        for d, r in closing[:25]:
            title = f"[{short(r['titulo'], 100)}]({r['enlace']})" if r["enlace"] else short(r["titulo"], 100)
            trows.append([d.strftime("%d/%m/%Y") + (" " + r["hora_limite"][:5] if r["hora_limite"] else ""), title, short(r["organo"], 60), label(TYPES, r["tipo_contrato"], lang), fmt_eur(r["importe_sin_iva"], lang)])
        L.append(md_table(["Fecha límite" if es else "Deadline", "Objeto" if es else "Subject", "Órgano" if es else "Authority", "Tipo" if es else "Type", "Importe sin IVA" if es else "Amount excl. VAT"], trows))
        if len(closing) > 25:
            L.append(f"\n_Se muestran 25 de {fmt_int(len(closing), 'es')} expedientes; la lista completa está en el CSV._" if es else f"\n_Showing 25 of {fmt_int(len(closing), 'en')} files; the full list is in the CSV._")
    else:
        L.append("_No hay expedientes en plazo que cierren en los próximos 14 días en este periodo._" if es else "_No open files close in the next 14 days in this period._")
    L.append("")

    L.append("## Mayores expedientes en plazo por importe\n" if es else "## Largest open files by amount\n")
    big = sorted(open_, key=lambda r: r["importe_sin_iva"] or 0, reverse=True)[:10]
    L.append(md_table(["Objeto" if es else "Subject", "Órgano" if es else "Authority", "Importe sin IVA" if es else "Amount excl. VAT"],
                      [[(f"[{short(r['titulo'], 100)}]({r['enlace']})" if r["enlace"] else short(r["titulo"], 100)), short(r["organo"], 60), fmt_eur(r["importe_sin_iva"], lang)] for r in big]))
    L.append("")

    L.append("## Datos y limpieza\n" if es else "## Data and cleaning\n")
    if es:
        L.append(f"- Fuente: Plataforma de Contratación del Sector Público (PLACSP), feed Atom de sindicación «Licitaciones publicadas en los perfiles del contratante alojados en PLACSP»: {FEED}")
        L.append("- Reutilización según las condiciones de datos abiertos de la PLACSP (cite la fuente). Los cálculos son propios de esta demo; la PLACSP no es responsable de ellos.")
        L.append(f"- Páginas del feed descargadas: {pages}. Entradas leídas: {fmt_int(stats['entradas_leidas'], 'es')}. Duplicados eliminados (se conserva la actualización más reciente de cada expediente): {fmt_int(stats['duplicados_eliminados'], 'es')}. Descartadas sin identificador o título: {stats['descartadas_sin_id_o_titulo']}. Errores de lectura: {stats['entradas_con_error']}.")
        L.append("- El feed recoge los perfiles del contratante alojados en la propia PLACSP; no incluye los perfiles alojados en plataformas autonómicas agregadas.")
        L.append("- Cada expediente aparece con su estado más reciente dentro del periodo. Los importes son sin IVA.")
    else:
        L.append(f"- Source: Spanish Public Sector Procurement Platform (PLACSP), Atom syndication feed \"Tenders published on contracting profiles hosted on PLACSP\": {FEED}")
        L.append("- Reuse under PLACSP open-data terms (cite the source). Calculations are this demo's own; PLACSP is not responsible for them.")
        L.append(f"- Feed pages downloaded: {pages}. Entries read: {fmt_int(stats['entradas_leidas'], 'en')}. Duplicates removed (latest update of each file kept): {fmt_int(stats['duplicados_eliminados'], 'en')}. Dropped for missing id or title: {stats['descartadas_sin_id_o_titulo']}. Parse errors: {stats['entradas_con_error']}.")
        L.append("- The feed covers contracting profiles hosted on PLACSP itself; it does not include profiles hosted on aggregated regional platforms.")
        L.append("- Each file appears with its latest status within the period. Amounts exclude VAT.")
    L.append("")
    return "\n".join(L)


HTML_CSS = """
body{font-family:Carlito,'Segoe UI',Arial,sans-serif;max-width:1050px;margin:0 auto;padding:0 18px 40px;color:#14213D;line-height:1.5}
.banner{background:#0F766E;color:#fff;text-align:center;font-weight:700;padding:8px;margin:0 -18px 18px}
h1{color:#1B3A5B;font-family:Lora,Georgia,serif} h2{color:#1B3A5B;border-bottom:2px solid #D6D3CB;padding-bottom:4px;margin-top:28px}
table{border-collapse:collapse;width:100%;font-size:14px;margin:8px 0} th{background:#1B3A5B;color:#fff;text-align:left}
th,td{border:1px solid #D6D3CB;padding:5px 8px;vertical-align:top} tr:nth-child(even) td{background:#F6F3EC}
a{color:#0F766E} .nav a{margin-right:12px} footer{margin-top:36px;font-size:13px;color:#5B6472}
"""


def to_html(md_es: str, md_en: str, title: str) -> str:
    import markdown
    body_es = markdown.markdown(md_es, extensions=["tables"])
    body_en = markdown.markdown(md_en, extensions=["tables"])
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{HTML_CSS}</style>
</head>
<body>
<div class="banner">Proyecto demo de Ayokunle Ademola-John – no es un contrato con un cliente · Demo project by Ayokunle Ademola-John – not a client contract</div>
<p class="nav"><a href="#es">Español</a><a href="#en">English</a></p>
<section id="es" lang="es">
{body_es}
</section>
<hr>
<section id="en" lang="en">
{body_en}
</section>
<footer>Proyecto demo de Ayokunle Ademola-John – no es un contrato con un cliente · Demo project by Ayokunle Ademola-John – not a client contract</footer>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--max-pages", type=int, default=80)
    ap.add_argument("--from-dir", default=None, help="carpeta con páginas .atom ya descargadas")
    ap.add_argument("--keep-raw", action="store_true")
    ap.add_argument("--end", default=None, help="fin del periodo ISO (por defecto: ahora)")
    args = ap.parse_args()

    tz = ZoneInfo("Europe/Madrid")
    end = dt.datetime.fromisoformat(args.end) if args.end else dt.datetime.now(tz)
    end = end.astimezone(tz)
    if end.tzinfo is None:
        end = end.replace(tzinfo=tz)
    start = end - dt.timedelta(days=args.days)

    if args.from_dir:
        files = sorted(f for f in os.listdir(args.from_dir) if f.endswith(".atom"))
        pages = [open(os.path.join(args.from_dir, f), "rb").read() for f in files]
    else:
        raw_dir = os.path.join(ROOT, "data", "raw") if args.keep_raw else None
        pages = download_pages(start, args.max_pages, raw_dir)
    rows, stats = parse_pages(pages)
    print(stats, file=sys.stderr)

    year, week, _ = end.isocalendar()
    tag = f"{year}-W{week:02d}"
    out_dir = os.path.join(ROOT, "summaries")
    data_dir = os.path.join(ROOT, "data", "processed")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(data_dir, exist_ok=True)

    in_window = [r for r in rows if r["actualizado"] and start <= parse_dt(r["actualizado"]) <= end]
    in_window.sort(key=lambda r: r["actualizado"], reverse=True)
    cols = ["id", "expediente", "titulo", "actualizado", "estado", "organo", "tipo_contrato", "procedimiento", "cpv", "importe_sin_iva", "valor_estimado", "provincia", "nuts", "fecha_limite", "hora_limite", "adjudicatario", "importe_adjudicacion", "enlace"]
    csv_path = os.path.join(data_dir, f"licitaciones_{tag}.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in in_window:
            row = dict(r)
            row["estado_es"] = label(STATUS, r["estado"], "es")
            w.writerow(row)
    # add labels column separately for readability
    with open(csv_path, newline="", encoding="utf-8") as f:
        data = list(csv.DictReader(f))
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        fields = cols[:5] + ["estado_es"] + cols[5:]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(data)

    md_es = build_summary(rows, stats, start, end, len(pages), "es")
    md_en = build_summary(rows, stats, start, end, len(pages), "en")
    md = md_es + "\n---\n\n" + md_en
    html_doc = to_html(md_es, md_en, f"Resumen semanal de licitaciones {tag} · Weekly tender summary {tag}")
    for name, content in [(f"resumen_{tag}.md", md), (f"resumen_{tag}.html", html_doc), ("latest.md", md), ("latest.html", html_doc)]:
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            f.write(content)

    # índice de resúmenes / index of summaries
    items = sorted((f for f in os.listdir(out_dir) if re.match(r"resumen_\d{4}-W\d{2}\.html$", f)), reverse=True)
    idx = ["<!DOCTYPE html>", '<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Resúmenes semanales de licitaciones · Weekly tender summaries</title>', f"<style>{HTML_CSS}</style></head><body>",
           '<div class="banner">Proyecto demo de Ayokunle Ademola-John – no es un contrato con un cliente · Demo project by Ayokunle Ademola-John – not a client contract</div>',
           "<h1>Resúmenes semanales de licitaciones públicas</h1><p lang=\"en\">Weekly summaries of public tenders</p><ul>"]
    idx += [f'<li><a href="{f}">{f[8:-5]}</a></li>' for f in items]
    idx += ["</ul></body></html>"]
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(idx))
    print(f"OK {tag}: {len(in_window)} expedientes en el periodo", file=sys.stderr)


if __name__ == "__main__":
    main()
