import hashlib
import logging
import time

from bs4 import BeautifulSoup
from langdetect import detect
from langdetect.lang_detect_exception import LangDetectException
from readability import Document
from sqlalchemy import create_engine, text
import trafilatura

from config import ExtractorConfig
from simhash import simhash

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("scamscope.extractor")


def main() -> None:
    config = ExtractorConfig()
    engine = create_engine(config.database_url, pool_pre_ping=True)
    logger.info("Extractor worker started.")
    try:
        while True:
            with engine.begin() as conn:
                rows = conn.execute(
                    text(
                        """
                        SELECT id, url, raw_html, ocr_text
                        FROM pages
                        WHERE raw_html IS NOT NULL AND (text IS NULL OR text = '')
                        ORDER BY fetched_at DESC NULLS LAST, created_at DESC
                        LIMIT :batch_size
                        """
                    ),
                    {"batch_size": max(1, int(config.batch_size))},
                ).mappings().all()

            if not rows:
                time.sleep(5)
                continue

            for row in rows:
                html = row["raw_html"] or ""
                title = None

                metadata = trafilatura.extract_metadata(html)
                if metadata and metadata.title:
                    title = metadata.title

                text_content = trafilatura.extract(
                    html,
                    include_comments=False,
                    include_tables=False,
                )
                if not text_content:
                    doc = Document(html)
                    title = title or doc.title()
                    summary = doc.summary(html_partial=True)
                    text_content = BeautifulSoup(summary, "html.parser").get_text(" ", strip=True)

                text_content = text_content.strip() if text_content else ""
                ocr_text = (row.get("ocr_text") or "").strip()
                if not text_content and ocr_text:
                    text_content = ocr_text
                elif text_content and ocr_text and ocr_text.lower() not in text_content.lower():
                    text_content = f"{text_content}\n\n{ocr_text}"

                snippet = text_content[:280] + "..." if len(text_content) > 280 else text_content

                lang = None
                if len(text_content) > 20:
                    try:
                        lang = detect(text_content)
                    except LangDetectException:
                        lang = None

                content_hash = (
                    hashlib.sha256(text_content.encode("utf-8")).hexdigest()
                    if text_content
                    else None
                )
                simhash_value = simhash(text_content) if text_content else None

                with engine.begin() as conn:
                    conn.execute(
                        text(
                            """
                            UPDATE pages
                            SET title=:title,
                                text=:text,
                                snippet=:snippet,
                                lang=:lang,
                                content_hash=:content_hash,
                                simhash=:simhash,
                                raw_html=NULL
                            WHERE id=:id
                            """
                        ),
                        {
                            "id": row["id"],
                            "title": title,
                            "text": text_content,
                            "snippet": snippet,
                            "lang": lang,
                            "content_hash": content_hash,
                            "simhash": simhash_value,
                        },
                    )
                logger.info("Extracted %s", row["url"])

            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Extractor worker stopping.")


if __name__ == "__main__":
    main()
