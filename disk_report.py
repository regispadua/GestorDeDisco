# -*- coding: utf-8 -*-
"""Disk Passport: relatorio PDF/HTML com saude, SMART, partições e recomendacoes."""
import html
import os
import platform
import re
import time
from datetime import datetime

import psutil

from disk_core import (
    APP_NAME, AUTHOR, VERSION, fmt_size, list_partitions_detailed,
    load_history, smartctl_info_json, smartctl_list_drives,
)
from disk_media import list_removable_media


def _first_int(text):
    m = re.search(r"-?\d+", str(text or ""))
    return int(m.group(0)) if m else 0


def assess_disk(info):
    """Nivel de risco e motivos, combinando SMART, temperatura, desgaste e tendencia."""
    score = int(info.get("score") or 100)
    reasons = []
    attrs = {int(a[0]): (a[1], a[2]) for a in (info.get("attributes") or []) if a}
    for aid, label in ((5, "setores realocados"), (197, "setores pendentes"), (198, "setores não corrigiveis")):
        if aid in attrs:
            val = _first_int(attrs[aid][1])
            if val > 0:
                reasons.append(f"{label}: {val}")
                score -= 25 if aid in (197, 198) else 10
    temp = info.get("temp")
    is_nvme = (info.get("type") or "").upper().startswith("SSD NVME")
    if isinstance(temp, (int, float)):
        if (is_nvme and temp >= 70) or (not is_nvme and temp >= 55):
            reasons.append(f"temperatura alta ({temp} C)")
            score -= 15
        elif (is_nvme and temp >= 60) or (not is_nvme and temp >= 48):
            reasons.append(f"temperatura elevada ({temp} C)")
            score -= 5
    wear = (info.get("nvme") or {}).get("percentage_used")
    if isinstance(wear, (int, float)) and wear >= 80:
        reasons.append(f"desgaste NVMe em {int(wear)}%")
        score -= 20
    history = info.get("history") or []
    if len(history) >= 3:
        try:
            first = int(history[0][2] or 100)
            last = int(history[-1][2] or 100)
            if last < first - 5:
                reasons.append(f"score caiu {first - last} pontos no histórico")
                score -= 10
        except Exception:
            pass
    score = max(0, min(100, score))
    if score >= 90:
        level = "Baixo"
    elif score >= 70:
        level = "Medio"
    elif score >= 50:
        level = "Alto"
    else:
        level = "Critico"
    if not reasons:
        reasons.append("Nenhum sinal relevante nos dados disponíveis.")
    return {"score": score, "level": level, "reasons": reasons}


def gather_passport():
    data = {
        "app": APP_NAME, "version": VERSION, "author": AUTHOR,
        "generated": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "host": platform.node(),
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "cpu": platform.processor() or "CPU",
        "cores": psutil.cpu_count(logical=True),
        "ram": fmt_size(psutil.virtual_memory().total),
        "disks": [], "partitions": [], "media": [], "errors": [],
    }
    try:
        data["partitions"] = list_partitions_detailed()
    except Exception as e:
        data["errors"].append(f"Partições: {e}")
    try:
        data["media"] = list_removable_media()
    except Exception as e:
        data["errors"].append(f"Mídias: {e}")
    for dev in smartctl_list_drives():
        try:
            info = smartctl_info_json(dev)
            info["history"] = load_history(dev, 30)
            info["risk"] = assess_disk(info)
            data["disks"].append(info)
        except Exception as e:
            data["errors"].append(f"{dev}: {e}")
    return data


def _recommendations(data):
    out = []
    for d in data.get("disks") or []:
        risk = d.get("risk") or {}
        name = d.get("model") or d.get("device")
        if risk.get("level") in ("Alto", "Critico"):
            out.append(f"{name}: risco {risk['level']} - faca backup imediato e considere substituir o disco.")
        if (d.get("temp") or 0) >= 55 and not (d.get("type") or "").startswith("SSD NVMe"):
            out.append(f"{name}: temperatura de {d['temp']} C - melhore a ventilacao do gabinete.")
        if ((d.get("nvme") or {}).get("percentage_used") or 0) >= 80:
            out.append(f"{name}: desgaste de {d['nvme']['percentage_used']}% - planeje a troca.")
    for p in data.get("partitions") or []:
        if p.get("Free") is not None and p.get("Size"):
            pct = 100 - (p["Free"] / p["Size"] * 100)
            if pct >= 90:
                out.append(f"Volume {p.get('DriveLetter')}: com {pct:.0f}% ocupado - libere espaço.")
    if not out:
        out.append("Nenhuma acao urgente. Mantenha backup atualizado e monitore a temperatura.")
    return out


def write_html(path, data):
    rows = []
    for d in data.get("disks") or []:
        risk = d.get("risk") or {}
        rows.append(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{} C</td><td>{}</td>"
            "<td>{}</td><td class='{}'>{}</td></tr>".format(
                html.escape(str(d.get("model") or d.get("device") or "")),
                html.escape(str(d.get("type") or "")),
                html.escape(str(d.get("capacity") or "")),
                html.escape(str(d.get("health") or "")),
                html.escape(str(d.get("temp") if d.get("temp") is not None else "-")),
                html.escape(str(d.get("hours") if d.get("hours") is not None else "-")),
                html.escape(str(risk.get("score", ""))),
                "risk" if risk.get("level") in ("Alto", "Critico") else "ok",
                html.escape(str(risk.get("level", ""))),
            )
        )
    parts = []
    for p in data.get("partitions") or []:
        parts.append(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                p.get("DiskNumber"), p.get("PartitionNumber"), html.escape(str(p.get("DriveLetter") or "-")),
                html.escape(str(p.get("Label") or "-")), html.escape(str(p.get("FileSystem") or "-")),
                html.escape(fmt_size(p.get("Size"))), html.escape(fmt_size(p.get("Free"))),
            )
        )
    recs = "".join(f"<li>{html.escape(r)}</li>" for r in _recommendations(data))
    doc = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Disk Passport - {html.escape(data.get('host',''))}</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;background:#f5f7fb;color:#17202a;margin:0;padding:32px}}
.wrap{{max-width:1100px;margin:auto;background:#fff;border-radius:14px;padding:32px;box-shadow:0 10px 30px #0002}}
h1{{margin:0;font-size:30px}} h2{{margin-top:30px;border-bottom:2px solid #e5e9f0;padding-bottom:6px}}
.meta{{color:#5b6b7c;margin-top:6px}} table{{border-collapse:collapse;width:100%;margin-top:12px}}
th,td{{padding:8px 10px;border-bottom:1px solid #e5e9f0;text-align:left;font-size:14px}}
th{{background:#eef3f9}} .risk{{color:#b42318;font-weight:700}} .ok{{color:#067647;font-weight:700}}
.badge{{display:inline-block;background:#eef3f9;border-radius:20px;padding:4px 12px;margin:2px}}
ul{{line-height:1.7}} footer{{margin-top:30px;color:#7a8a9a;font-size:12px}}
</style></head><body><div class="wrap">
<h1>Disk Passport</h1>
<div class="meta">{html.escape(data.get('app',''))} v{html.escape(data.get('version',''))} &middot;
{html.escape(data.get('generated',''))} &middot; {html.escape(data.get('host',''))}</div>
<p><span class="badge">{html.escape(data.get('os',''))}</span>
<span class="badge">{html.escape(data.get('cpu',''))} ({data.get('cores')} threads)</span>
<span class="badge">RAM {html.escape(data.get('ram',''))}</span></p>
<h2>Discos e saude</h2><table><tr><th>Modelo</th><th>Tipo</th><th>Capacidade</th><th>SMART</th>
<th>Temp.</th><th>Horas</th><th>Score</th><th>Risco</th></tr>{''.join(rows) or '<tr><td colspan="8">Sem dados SMART.</td></tr>'}</table>
<h2>Partições</h2><table><tr><th>Disco</th><th>Part.</th><th>Letra</th><th>Rotulo</th><th>Sistema</th>
<th>Tamanho</th><th>Livre</th></tr>{''.join(parts) or '<tr><td colspan="7">Sem partições.</td></tr>'}</table>
<h2>Recomendacoes</h2><ul>{recs}</ul>
<footer>Gerado por {html.escape(data.get('app',''))} v{html.escape(data.get('version',''))} - software livre.
Dados SMART dependem do controlador e do fabricante; use como indicativo, não como diagnóstico definitivo.</footer>
</div></body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path


def write_pdf(path, data):
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                        TableStyle, HRFlowable, PageBreak)
    except Exception as e:
        raise RuntimeError(f"ReportLab indisponível: {e}")
    from xml.sax.saxutils import escape

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Small", parent=styles["Normal"], fontSize=8, leading=10))
    styles.add(ParagraphStyle(name="Tiny", parent=styles["Normal"], fontSize=7, leading=9))
    styles.add(ParagraphStyle(name="H1c", parent=styles["Heading1"], fontSize=22, spaceAfter=4))
    styles.add(ParagraphStyle(name="H2c", parent=styles["Heading2"], fontSize=13, spaceBefore=12, spaceAfter=4))

    def p(text, style="Normal"):
        return Paragraph(escape(str(text)), styles[style])

    def table(rows, widths, header=True):
        t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        cmds = [
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d9e1ea")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
        if header:
            cmds += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef3f9")),
                     ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
        t.setStyle(TableStyle(cmds))
        return t

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#7a8a9a"))
        canvas.drawString(18 * mm, 10 * mm, f"{APP_NAME} v{VERSION} - Disk Passport")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Pagina {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=15 * mm, bottomMargin=16 * mm,
                            title="Disk Passport", author=AUTHOR)
    story = [p("Disk Passport", "H1c"),
             p(f"{data.get('app')} v{data.get('version')}  |  {data.get('generated')}  |  {data.get('host')}", "Small"),
             Spacer(1, 4), HRFlowable(width="100%", color=colors.HexColor("#d9e1ea")),
             Spacer(1, 6),
             Paragraph(
                 f"<b>Sistema:</b> {escape(str(data.get('os')))}  |  "
                 f"<b>CPU:</b> {escape(str(data.get('cpu')))} ({data.get('cores')} threads)  |  "
                 f"<b>RAM:</b> {escape(str(data.get('ram')))}", styles["Small"]),
             Spacer(1, 8), p("Discos e saude", "H2c")]
    rows = [["Modelo", "Tipo", "Capacidade", "SMART", "Temp.", "Horas", "Score", "Risco"]]
    for d in data.get("disks") or []:
        risk = d.get("risk") or {}
        rows.append([
            p(d.get("model") or d.get("device") or "", "Tiny"),
            p(d.get("type") or "", "Tiny"),
            p(d.get("capacity") or "", "Tiny"),
            p(d.get("health") or "", "Tiny"),
            p(d.get("temp") if d.get("temp") is not None else "-", "Tiny"),
            p(d.get("hours") if d.get("hours") is not None else "-", "Tiny"),
            p(risk.get("score", ""), "Tiny"),
            p(risk.get("level", ""), "Tiny"),
        ])
    if len(rows) == 1:
        rows.append([p("Sem dados SMART disponíveis.", "Tiny"), "", "", "", "", "", "", ""])
    story.append(table(rows, [46 * mm, 22 * mm, 22 * mm, 18 * mm, 12 * mm, 14 * mm, 12 * mm, 15 * mm]))
    for d in data.get("disks") or []:
        risk = d.get("risk") or {}
        story += [Spacer(1, 10), p(f"{d.get('model') or d.get('device')} - risco {risk.get('level')} ({risk.get('score')}/100)", "H2c")]
        for r in risk.get("reasons") or []:
            story.append(p(f"- {r}", "Small"))
        attrs = (d.get("attributes") or [])[:12]
        if attrs:
            arows = [["ID", "Atributo", "Valor bruto"]]
            for a in attrs:
                arows.append([p(a[0], "Tiny"), p(a[1], "Tiny"), p(a[2], "Tiny")])
            story.append(table(arows, [12 * mm, 80 * mm, 70 * mm]))
        hist = d.get("history") or []
        if hist:
            hrows = [["Data", "Saude", "Score", "Temp.", "Horas", "Desgaste"]]
            for h in hist[-6:]:
                hrows.append([p(h[0], "Tiny"), p(h[1], "Tiny"), p(h[2], "Tiny"),
                              p(h[3], "Tiny"), p(h[4], "Tiny"), p(h[5], "Tiny")])
            story.append(table(hrows, [38 * mm, 22 * mm, 16 * mm, 16 * mm, 22 * mm, 22 * mm]))
    story += [Spacer(1, 10), p("Partições", "H2c")]
    prows = [["Disco", "Part.", "Letra", "Rotulo", "Sistema", "Tamanho", "Livre"]]
    for part in data.get("partitions") or []:
        prows.append([p(part.get("DiskNumber"), "Tiny"), p(part.get("PartitionNumber"), "Tiny"),
                      p(part.get("DriveLetter") or "-", "Tiny"), p(part.get("Label") or "-", "Tiny"),
                      p(part.get("FileSystem") or "-", "Tiny"), p(fmt_size(part.get("Size")), "Tiny"),
                      p(fmt_size(part.get("Free")), "Tiny")])
    story.append(table(prows, [14 * mm, 14 * mm, 14 * mm, 38 * mm, 24 * mm, 26 * mm, 26 * mm]))
    story += [Spacer(1, 10), p("Recomendacoes", "H2c")]
    for r in _recommendations(data):
        story.append(p(f"- {r}", "Small"))
    story += [Spacer(1, 8), HRFlowable(width="100%", color=colors.HexColor("#d9e1ea")),
              p("Dados SMART sao indicativos e dependem do controlador/fabricante. "
                "Mantenha backups e verifique a temperatura periodicamente.", "Tiny")]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return path
