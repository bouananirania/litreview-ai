import io, re
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors

def make_markdown(project,articles):
    lines=[f"# Revue de littérature — {project}","",f"Nombre d'articles : {len(articles)}",""]
    for i,a in enumerate(articles,1):
        lines += [f"## {i}. {a['title'] or 'Titre non renseigné'}",f"- Auteurs : {a['authors'] or 'Non renseignés'}",f"- Année : {a['year'] or 'N/D'}",f"- DOI : {a['doi'] or 'N/D'}",f"- Revue : {a['journal'] or 'N/D'}","",a['abstract'] or "Résumé indisponible",""]
    return "\n".join(lines)
def make_bibtex(articles):
    out=[]
    for i,a in enumerate(articles,1):
        key=re.sub(r'\W+','',((a.get("authors") or "article").split(",")[0].split()[-1]+str(a.get("year") or i)))
        fields={"title":a.get("title"),"author":a.get("authors"),"year":a.get("year"),"doi":a.get("doi"),"journal":a.get("journal"),"url":a.get("url")}
        body=",\n".join(f"  {k} = {{{v}}}" for k,v in fields.items() if v)
        out.append(f"@article{{{key},\n{body}\n}}")
    return "\n\n".join(out)
def _safe_para(value):
    import html
    return html.escape(str(value or "—")).replace("\n", "<br/>")

def make_ris(articles):
    rows=[]
    for a in articles:
        rows += ["TY  - JOUR", "TI  - " + str(a.get("title") or ""), "AU  - " + str(a.get("authors") or ""),
                 "PY  - " + str(a.get("year") or ""), "JO  - " + str(a.get("journal") or ""),
                 "DO  - " + str(a.get("doi") or ""), "UR  - " + str(a.get("url") or ""),
                 "AB  - " + str(a.get("abstract") or ""), "ER  - ", ""]
    return "\n".join(rows)

def _latex_escape(value):
    text=str(value or "")
    repl={"\\":"\\textbackslash{}", "&":"\\&", "%":"\\%", "$":"\\$", "#":"\\#", "_":"\\_", "{":"\\{", "}":"\\}", "~":"\\textasciitilde{}", "^":"\\textasciicircum{}"}
    return "".join(repl.get(ch,ch) for ch in text)

def make_latex(project, articles):
    rows=[r"\documentclass[11pt,a4paper]{article}",r"\usepackage[utf8]{inputenc}",r"\usepackage[T1]{fontenc}",r"\usepackage[french]{babel}",r"\usepackage{hyperref}",r"\usepackage{longtable}",r"\usepackage[margin=2.3cm]{geometry}",r"\begin{document}",r"\title{Revue de littérature : " + _latex_escape(project) + "}",r"\author{LitReview AI}",r"\date{\today}",r"\maketitle",r"\section*{Périmètre}",f"Corpus : {len(articles)} publications."]
    for i,a in enumerate(articles,1):
        rows += [r"\section{"+_latex_escape(a.get("title") or "Titre non renseigné")+"}",
                 r"\textbf{Auteurs :} "+_latex_escape(a.get("authors") or "Non renseignés")+r"\\",
                 r"\textbf{Année :} "+_latex_escape(a.get("year") or "N/D")+r"\\",
                 r"\textbf{Revue :} "+_latex_escape(a.get("journal") or "N/D")+r"\\",
                 r"\textbf{DOI :} "+_latex_escape(a.get("doi") or "N/D")+r"\\",
                 r"\subsection*{Résumé}",_latex_escape(a.get("abstract") or "Résumé indisponible.")]
        if a.get("full_text"):
            rows += [r"\subsection*{Texte intégral extrait}",_latex_escape((a.get("full_text") or "")[:9000])]
    rows += [r"\end{document}"]
    return "\n\n".join(rows)

def _pdf_clean(value):
    """Nettoie les glyphes problématiques des polices PDF standard sans casser les accents."""
    import unicodedata
    text=str(value or "—")
    replacements={"’":"'", "‘":"'", "“":'"', "”":'"', "–":"-", "—":"-", "−":"-",
                  "•":"-", "·":"-", "→":"->", "←":"<-", "×":"x", "≤":"<=", "≥":">=",
                  "≠":"!=", "≈":"~", "…":"...", "\u00a0":" "}
    for a,b in replacements.items(): text=text.replace(a,b)
    # Retire les caractères de contrôle et les glyphes non gérés par Helvetica.
    text=''.join(ch if ch in "\n\t" or ord(ch)>=32 else " " for ch in text)
    # Les polices PDF standard de ReportLab ne couvrent pas tous les glyphes Unicode.
    # Conserver les accents latins et remplacer proprement les symboles non pris en charge.
    import unicodedata
    text=unicodedata.normalize("NFC", text).encode("latin-1", "replace").decode("latin-1")
    return text

def _pdf_para(value, style):
    import html
    value=_pdf_clean(value)
    value=html.escape(value).replace("\n", "<br/>")
    return Paragraph(value, style)

def _pdf_base(title, subtitle, page_size=None):
    from reportlab.platypus import SimpleDocTemplate
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib import colors
    buf=io.BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=page_size or A4,rightMargin=38,leftMargin=38,topMargin=38,bottomMargin=42,
                          title=_pdf_clean(title), author="LitReview AI")
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name="LRMeta",parent=styles["Normal"],fontName="Helvetica",fontSize=8,leading=11,textColor=colors.HexColor("#4B5563"),spaceAfter=5))
    styles.add(ParagraphStyle(name="LRBody",parent=styles["BodyText"],fontName="Helvetica",fontSize=9,leading=13,spaceAfter=7,wordWrap="CJK"))
    styles.add(ParagraphStyle(name="LRCell",parent=styles["BodyText"],fontName="Helvetica",fontSize=7,leading=9,wordWrap="CJK"))
    styles.add(ParagraphStyle(name="LRH1",parent=styles["Heading1"],fontName="Helvetica-Bold",fontSize=15,leading=19,spaceBefore=12,spaceAfter=8))
    styles.add(ParagraphStyle(name="LRH2",parent=styles["Heading2"],fontName="Helvetica-Bold",fontSize=11,leading=14,spaceBefore=9,spaceAfter=5))
    styles.add(ParagraphStyle(name="LRTitle",parent=styles["Title"],fontName="Helvetica-Bold",fontSize=22,leading=27,alignment=1,spaceAfter=12))
    return buf,doc,styles

def _markdown_blocks(text, styles, story, landscape_width=None):
    """Convertit proprement titres, listes, paragraphes et tableaux Markdown en ReportLab."""
    import html
    from reportlab.platypus import Table, TableStyle, Spacer, Paragraph
    from reportlab.lib import colors
    lines=str(text or "").replace("\r","").split("\n")
    paragraph=[]; table=[]; bullets=[]
    def flush_para():
        if paragraph:
            raw=" ".join(x.strip() for x in paragraph if x.strip())
            if raw: story.append(_pdf_para(raw,styles["LRBody"]))
            paragraph.clear()
    def flush_bullets():
        if bullets:
            for item in bullets: story.append(_pdf_para("- "+item,styles["LRBody"]))
            bullets.clear()
    def flush_table():
        if not table: return
        rows=[]
        for line in table:
            cells=[c.strip() for c in line.strip().strip('|').split('|')]
            if cells and all(re.fullmatch(r':?-{3,}:?',c.replace(' ','')) for c in cells): continue
            rows.append(cells)
        if rows:
            n=max(len(r) for r in rows); rows=[r+['']*(n-len(r)) for r in rows]
            width=landscape_width or 515
            colw=[width/n]*n
            wrapped=[[ _pdf_para(cell,styles["LRCell"]) for cell in row] for row in rows]
            t=Table(wrapped,colWidths=colw,repeatRows=1,hAlign='LEFT',splitByRow=1)
            t.setStyle(TableStyle([
                ('BACKGROUND',(0,0),(-1,0),colors.HexColor('#E5EAF0')),
                ('TEXTCOLOR',(0,0),(-1,0),colors.HexColor('#17212B')),
                ('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),
                ('GRID',(0,0),(-1,-1),0.35,colors.HexColor('#AAB4C0')),
                ('VALIGN',(0,0),(-1,-1),'TOP'),
                ('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4),
                ('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4),
            ]))
            story.append(t); story.append(Spacer(1,8))
        table.clear()
    for line in lines:
        st=line.strip()
        if st.startswith('|') and st.endswith('|'):
            flush_para(); flush_bullets(); table.append(st); continue
        if table: flush_table()
        if not st:
            flush_para(); flush_bullets(); continue
        if st.startswith('#'):
            flush_para(); flush_bullets()
            level=min(len(st)-len(st.lstrip('#')),3)
            heading=st[level:].strip()
            story.append(_pdf_para(heading,styles['LRH1'] if level<=2 else styles['LRH2']))
        elif st.startswith(('- ','* ')):
            flush_para(); bullets.append(st[2:])
        else:
            flush_bullets(); paragraph.append(st)
    flush_para(); flush_bullets()
    if table: flush_table()

def make_bibliographic_pdf(project, articles):
    from reportlab.platypus import Paragraph, Spacer, PageBreak
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    buf,doc,styles=_pdf_base("Rapport bibliographique - "+project,"Fiches détaillées des publications")
    story=[Spacer(1,55),_pdf_para("RAPPORT BIBLIOGRAPHIQUE",styles['LRTitle']),_pdf_para(project,styles['Heading2']),
           _pdf_para(f"Généré le {__import__('datetime').date.today().isoformat()} - {len(articles)} publication(s)",styles['LRMeta']),Spacer(1,25),
           _pdf_para("Périmètre",styles['LRH1']),_pdf_para("Ce rapport rassemble les métadonnées, les résumés et les textes intégraux réellement enregistrés. Les champs absents sont signalés comme non disponibles.",styles['LRBody']),PageBreak()]
    for i,a in enumerate(articles,1):
        story.append(_pdf_para(f"{i}. {a.get('title') or 'Titre non renseigné'}",styles['LRH1']))
        meta=[("Auteurs",a.get('authors')), ("Année",a.get('year')), ("Revue",a.get('journal')), ("Citations",a.get('citations')), ("DOI",a.get('doi')), ("URL",a.get('url'))]
        for label,value in meta:
            story.append(_pdf_para(f"{label} : {value if value not in (None,'') else 'Non renseigné'}",styles['LRMeta']))
        story.append(_pdf_para("Résumé",styles['LRH2']))
        story.append(_pdf_para(a.get('abstract') or "Résumé non disponible dans les métadonnées.",styles['LRBody']))
        full=(a.get('full_text') or '').strip()
        story.append(_pdf_para("Texte intégral",styles['LRH2']))
        if full:
            story.append(_pdf_para(full[:18000],styles['LRBody']))
            if len(full)>18000: story.append(_pdf_para("Aperçu tronqué dans ce rapport. Consulter le PDF original dans le corpus pour le texte complet.",styles['LRMeta']))
        else:
            story.append(_pdf_para("Non disponible. Importez le PDF original pour consulter et analyser le texte intégral.",styles['LRMeta']))
        story.append(Spacer(1,14))
    doc.build(story); return buf.getvalue()

def make_scientific_pdf(project, articles, analyses=None):
    from reportlab.platypus import Paragraph, Spacer, PageBreak, Table, TableStyle
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    buf,doc,styles=_pdf_base("Rapport scientifique complet - "+project,"Etat de l'art critique",landscape(A4))
    width=landscape(A4)[0]-76
    story=[Spacer(1,45),_pdf_para("RAPPORT SCIENTIFIQUE COMPLET",styles['LRTitle']),_pdf_para(project,styles['Heading2']),
           _pdf_para(f"Généré le {__import__('datetime').date.today().isoformat()} - {len(articles)} article(s)",styles['LRMeta']),Spacer(1,18),
           _pdf_para("Note méthodologique et limites",styles['LRH1']),
           _pdf_para("Les analyses ci-dessous sont issues des éléments effectivement présents dans le corpus. Les conclusions fondées uniquement sur les abstracts sont à interpréter avec prudence. Une proposition de recherche n'est pas une preuve de nouveauté : elle doit être confrontée à une recherche bibliographique complémentaire.",styles['LRBody']),
           _pdf_para("Matrice comparative bibliographique",styles['LRH1'])]
    # Tableau compact et lisible : cellules wrappees, en-tete repete, format paysage.
    rows=[["Article", "Annee", "Auteurs", "Revue", "Citations", "DOI", "Texte integral"]]
    for a in articles:
        rows.append([a.get('title') or 'Titre non renseigne',str(a.get('year') or 'N/D'),a.get('authors') or 'N/D',a.get('journal') or 'N/D',str(a.get('citations') if a.get('citations') is not None else 'N/D'),a.get('doi') or 'N/D','Oui' if a.get('full_text') else 'Non'])
    col_widths=[width*.27,width*.07,width*.19,width*.16,width*.08,width*.16,width*.07]
    wrapped=[[ _pdf_para(cell,styles['LRCell']) for cell in row] for row in rows]
    tab=Table(wrapped,colWidths=col_widths,repeatRows=1,hAlign='LEFT',splitByRow=1)
    tab.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#E5EAF0')),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('GRID',(0,0),(-1,-1),.35,colors.HexColor('#AAB4C0')),('VALIGN',(0,0),(-1,-1),'TOP'),('FONTSIZE',(0,0),(-1,-1),7),('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
    story += [tab,PageBreak()]
    analyses=analyses or {}
    sections=[('state_of_art','Etat de l art critique'),('comparison','Comparaison transversale et tableau comparatif'),('contradictions','Contradictions et resultats divergents'),('gaps','Lacunes scientifiques'),('quality_assessment','Evaluation de la qualite methodologique'),('research_proposals','Propositions de recherche'),('ontology','Ontologie du domaine'),('trends','Tendances scientifiques')]
    for key,title in sections:
        content=analyses.get(key)
        if not content: continue
        if isinstance(content,dict):
            content=content.get('text') or content.get('raw_response') or str(content)
        story.append(_pdf_para(title,styles['LRH1']))
        _markdown_blocks(str(content),styles,story,landscape_width=width)
        story.append(Spacer(1,12))
    if len(story)<=10:
        story.append(_pdf_para("Aucune analyse sauvegardee pour le moment. Lancez d'abord l'etat de l'art, la comparaison, les contradictions, les gaps et le generateur de propositions dans l'onglet Analyses.",styles['LRBody']))
    doc.build(story); return buf.getvalue()

def make_pdf(project,articles,analyses=None):
    """Compatibilite historique : le format PDF standard devient le rapport scientifique complet."""
    return make_scientific_pdf(project,articles,analyses)
