import re
from collections.abc import Mapping, Sequence
from uuid import UUID

from app.models.research_gap_analysis import ResearchGapAnalysis
from app.models.research_paper import ResearchPaper
from app.models.research_paper_insights import ResearchPaperInsights
from app.models.research_summary import ResearchSummary
from app.services.insight_extraction import CitedInsight, pdf_page_url


def build_report(
    topic: str,
    summary: ResearchSummary,
    summary_paper_ids: list[UUID],
    analysis: ResearchGapAnalysis | None,
    papers: list[ResearchPaper],
    saved_insights: Sequence[ResearchPaperInsights] = (),
    *,
    omissions: Mapping[UUID, str] | None = None,
    hidden_sections: Sequence[str] = (),
) -> str:
    show_literature = "literature_review" not in hidden_sections
    show_methods = "methods_comparison" not in hidden_sections
    if "research_gaps" in hidden_sections:
        analysis = None
    gaps = analysis.gaps if analysis is not None else []
    approved = [gap for gap in gaps if gap.get("review_status") == "approved"]
    selected_ids = set(analysis.selected_paper_ids) if analysis is not None else set()
    if any(
        paper_id not in selected_ids
        for gap in approved
        for paper_id in gap["supporting_paper_ids"]
    ):
        raise ValueError("An approved gap cites an unselected paper")

    papers_by_id = {paper.id: paper for paper in papers}
    source_ids = list(dict.fromkeys(
        summary_paper_ids + [
            UUID(paper_id)
            for gap in approved
            for paper_id in gap["supporting_paper_ids"]
        ]
    ))
    if any(paper_id not in papers_by_id for paper_id in source_ids):
        raise ValueError("A report source paper is unavailable")

    citation_numbers = {
        paper_id: number
        for number, paper_id in enumerate(source_ids, start=1)
    }

    lines = [
        f"# Research Report: {topic}",
        "",
        "## Research summary",
        "",
        summary.summary.strip(),
        "",
        "The summary was generated from the abstracts of these papers: "
        + ", ".join(
            f"[{citation_numbers[paper_id]}]"
            for paper_id in summary_paper_ids
        )
        + ".",
        "",
    ]
    insights_by_paper = {
        record.paper_id: [
            CitedInsight.model_validate(insight) for insight in record.insights
            if UUID(insight["paper_id"]) == record.paper_id
        ]
        for record in saved_insights
        if record.topic == topic and record.paper_id in citation_numbers
    }
    if show_literature:
        lines.extend(_literature_review(source_ids, papers_by_id, citation_numbers, insights_by_paper))
    if show_methods:
        lines.extend(_methods_comparison(source_ids, papers_by_id, citation_numbers, insights_by_paper))
    if analysis is not None:
        if approved:
            lines.extend(["## Reviewed research gaps", ""])
        else:
            gap_note = "No gaps were approved." if gaps else "No gaps identified."
            lines.extend(["## Research gaps", "", gap_note, ""])

    has_pdf_evidence = False
    for number, gap in enumerate(approved, start=1):
        insights = gap.get("cited_insights", [])
        uses_pdf = any(insight.get("page_number") for insight in insights)
        has_pdf_evidence |= uses_pdf
        evidence_label = "Evidence from the cited passages" if uses_pdf else "Evidence from the supplied abstracts"
        citations = ", ".join(
            f"[{citation_numbers[UUID(paper_id)]}]"
            for paper_id in gap["supporting_paper_ids"]
        )
        lines.extend([
            f"### Gap {number}: {gap['description']}",
            "",
            f"Category: {gap['category']}.",
            "",
            f"{evidence_label}: {gap['evidence']} {citations}",
            "",
        ])
        for insight in insights:
            citation = citation_numbers[UUID(insight["paper_id"])]
            quote = _escape_markdown(insight["evidence_quote"])
            lines.extend([
                _evidence_label(citation, insight.get("page_number"), insight.get("pdf_url")),
                "",
                *(f"> {line}" for line in quote.splitlines()),
                "",
            ])

    lines.extend([
        "## References",
        "",
    ])
    for paper_id in source_ids:
        paper = papers_by_id[paper_id]
        reference = f"[{citation_numbers[paper_id]}] {paper.title}."
        if paper.doi:
            reference += f" DOI: {paper.doi}."
        elif paper.paper_url:
            reference += f" URL: {paper.paper_url}."
        lines.append(reference)

    lines.extend([
        "",
        "## Scope",
        "",
        (
            "The summary is based on paper abstracts. Reviewed gaps cite the PDF pages or abstracts used as evidence."
            if has_pdf_evidence else "This report is based on paper abstracts."
        ),
    ])
    if show_literature or show_methods:
        categories = {insight.category for insights in insights_by_paper.values() for insight in insights}
        uses_literature = show_literature and bool(categories - {"methodology"})
        uses_methods = show_methods and "methodology" in categories
        if uses_literature or uses_methods:
            lines[-1] = (
                "The summary is based on paper abstracts. The evidence sections use saved verified quotes "
                "from the selected sources' PDF pages or abstracts."
            )
            if approved:
                lines[-1] += " Reviewed gaps cite their supporting evidence."
    if approved:
        lines[-1] += (
            " The gaps are reviewed proposals, not proof of absence in the wider literature."
        )
    if omissions:
        omitted_ids = [paper_id for paper_id in omissions if paper_id not in citation_numbers]
        if omitted_ids:
            lines.extend(["", "## Papers omitted from this report", "",
                          "This is a partial report. The following selected papers were omitted.", ""])
            for paper_id in omitted_ids:
                paper = papers_by_id.get(paper_id)
                title = paper.title if paper is not None else str(paper_id)
                lines.append(f"- **{_inline(title)}** — {_inline(omissions[paper_id])}")
    return "\n".join(lines)


def _escape_markdown(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~=&])", r"\\\1", text)


def _inline(text: str) -> str:
    return _escape_markdown(" ".join(text.split()))


def _evidence_label(citation: int, page_number: int | None, pdf_url: str | None) -> str:
    if not page_number:
        return f"Abstract quote [{citation}]"
    url = pdf_page_url(pdf_url, page_number)
    label = f"PDF page {page_number}"
    return f"[{label}](<{url}>) [{citation}]" if url else f"{label} [{citation}]"


def _literature_review(
    source_ids: list[UUID],
    papers: dict[UUID, ResearchPaper],
    numbers: dict[UUID, int],
    insights_by_paper: dict[UUID, list[CitedInsight]],
) -> list[str]:
    insights = [insight for paper_id in source_ids for insight in insights_by_paper.get(paper_id, [])]
    covered = len({insight.paper_id for insight in insights})
    lines = [
        "## Literature review",
        "",
        f"Saved verified insights were available for {covered} of {len(source_ids)} report sources.",
        "",
    ]
    review_categories = (
        ("research_problem", "Research questions and problems"),
        ("finding", "Findings"),
        ("limitation", "Limitations"),
        ("future_direction", "Future directions"),
    )
    for category, title in review_categories:
        matching = [insight for insight in insights if insight.category == category]
        if not matching:
            continue
        lines.extend([f"### {title}", ""])
        for insight in matching:
            number = numbers[insight.paper_id]
            label = _evidence_label(number, insight.page_number, insight.pdf_url)
            lines.extend([
                f"- **{_inline(papers[insight.paper_id].title)}.** {_inline(insight.claim)} {label}",
                "",
                *(f"  > {line}" for line in _escape_markdown(insight.evidence_quote).splitlines()),
                "",
            ])
    if not any(insight.category != "methodology" for insight in insights):
        lines.extend(["No saved findings, research problems, limitations, or future directions were available.", ""])

    return lines


def _methods_comparison(
    source_ids: list[UUID],
    papers: dict[UUID, ResearchPaper],
    numbers: dict[UUID, int],
    insights_by_paper: dict[UUID, list[CitedInsight]],
) -> list[str]:
    lines = ["## Methods comparison", ""]
    if not any(insight.category == "methodology" for insights in insights_by_paper.values() for insight in insights):
        return lines + ["No verified methods were available for the report sources.", ""]

    lines.extend([
        "| Paper | Reported method | Verified evidence |",
        "| --- | --- | --- |",
    ])
    for paper_id in source_ids:
        number = numbers[paper_id]
        paper = f"{_inline(papers[paper_id].title)} [{number}]"
        methods = [
            insight for insight in insights_by_paper.get(paper_id, [])
            if insight.category == "methodology"
        ]
        if not methods:
            lines.append(f"| {paper} | No verified method saved | |")
        for insight in methods:
            label = _evidence_label(number, insight.page_number, insight.pdf_url)
            lines.append(f"| {paper} | {_inline(insight.claim)} | “{_inline(insight.evidence_quote)}” · {label} |")
    return lines + [""]
