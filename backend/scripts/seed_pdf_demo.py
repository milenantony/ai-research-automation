"""Link a known public PDF to a local PaperX job for the README demo."""

import argparse
from datetime import datetime, timezone
from uuid import UUID

from app.database import SessionLocal
from app.models.research_job import ResearchJob
from app.services.paper_retrieval.arxiv import ArxivPaper
from app.services.paper_service import PaperService


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_id", type=UUID, help="UUID of an existing local research job")
    args = parser.parse_args()

    paper = ArxivPaper(
        external_id="1706.03762v7",
        title="Attention Is All You Need",
        abstract=(
            "The paper introduces the Transformer, an attention-based architecture for sequence "
            "transduction. It evaluates the model on machine translation and English constituency parsing."
        ),
        authors=[
            "Ashish Vaswani", "Noam Shazeer", "Niki Parmar", "Jakob Uszkoreit",
            "Llion Jones", "Aidan N. Gomez", "Lukasz Kaiser", "Illia Polosukhin",
        ],
        published_date=datetime(2017, 6, 12, tzinfo=timezone.utc),
        paper_url="https://arxiv.org/abs/1706.03762v7",
        pdf_url="https://arxiv.org/pdf/1706.03762v7",
        doi="10.48550/arXiv.1706.03762",
    )
    with SessionLocal.begin() as db:
        if db.get(ResearchJob, args.job_id) is None:
            parser.error("the job does not exist in the configured database")
        saved = PaperService.save_papers(db, [paper])
        PaperService.link_papers_to_job(db, args.job_id, saved)

    print(f"Demo paper linked to job {args.job_id}. Reload the job to see it.")


if __name__ == "__main__":
    main()
