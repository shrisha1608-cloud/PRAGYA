import hashlib
import re
import unicodedata
from pathlib import Path
from collections import Counter

from rag.pdf_loader import load_pdf
from rag.text_quality import garble_ratio, has_control_chars


# ============================================================
# CONFIGURATION
# ============================================================

DEFAULT_MAX_CHARS = 1200
DEFAULT_OVERLAP_CHARS = 150
QUARANTINE_UNREADABLE_THRESHOLD = 0.30

# Used only for identifying suspicious fragments.
# We do NOT blindly delete everything below this size.
MIN_CHUNK_CHARS = 80

_RAW_CONTROL_RE = re.compile(r"[\x01-\x08\x0b\x0c\x0e-\x1f]")


def _has_raw_control_chars(text: str) -> bool:
    return bool(text and _RAW_CONTROL_RE.search(text))


def _count_meaningful_words(text: str, min_letters: int = 2) -> int:
    """Unicode-aware word counter supporting Latin and Indic scripts (Devanagari, Tamil, Telugu, etc.)."""
    if not text:
        return 0
    count = 0
    for token in re.split(r"[\s,;:.!?।॥()\[\]{}\"'/\\|—–-]+", text):
        if not token:
            continue
        letters = sum(1 for ch in token if unicodedata.category(ch).startswith("L"))
        if letters >= min_letters:
            count += 1
    return count


# ============================================================
# TEXT NORMALIZATION
# ============================================================

def normalize_line(text):
    """Normalize one extracted PDF line."""

    if not text:
        return ""

    # Remove common PDF control characters.
    text = text.replace("\x08", " ")
    text = text.replace("\x00", " ")
    text = text.replace("\ufeff", " ")

    # Normalize whitespace.
    text = re.sub(r"[ \t]+", " ", text)

    # Remove whitespace before punctuation.
    text = re.sub(
        r"\s+([,.;:!?])",
        r"\1",
        text
    )

    return text.strip()


def normalize_text(text):
    """
    Normalize text while preserving paragraph boundaries.
    """

    if not text:
        return ""

    text = text.replace("\x08", " ")
    text = text.replace("\x00", " ")
    text = text.replace("\ufeff", " ")

    lines = []

    for raw_line in text.splitlines():

        line = normalize_line(raw_line)

        if line:
            lines.append(line)

    return "\n".join(lines).strip()


def normalized_key(text):
    """
    Canonical representation used for duplicate detection.
    """

    text = normalize_text(text)

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text.lower().strip()


# ============================================================
# PAGE NUMBER DETECTION
# ============================================================

PAGE_NUMBER_PATTERN = re.compile(
    r"^(?:"
    r"\d{1,4}"
    r"|"
    r"[ivxlcdm]{1,12}"
    r")$",
    re.IGNORECASE
)


def is_page_number(text):
    """
    Detect standalone page numbers.

    Examples:
        117
        232
        viii
        xix
    """

    if not text:
        return True

    text = normalize_line(text)

    if not text:
        return True

    return bool(
        PAGE_NUMBER_PATTERN.fullmatch(text)
    )


# ============================================================
# REPEATED HEADER / FOOTER DETECTION
# ============================================================

def collect_common_lines(pages):
    """
    Find lines repeated across many PDF pages.

    Repeated lines are usually:
        document title
        chapter title
        page headers
        page footers
    """

    counter = Counter()

    for page in pages:

        seen_on_page = set()

        raw_text = page.get(
            "text",
            ""
        )

        for raw_line in raw_text.splitlines():

            line = normalize_line(
                raw_line
            )

            if not line:
                continue

            if len(line) < 15:
                continue

            seen_on_page.add(
                line.lower()
            )

        for line in seen_on_page:
            counter[line] += 1

    return counter


def is_repeated_header_or_footer(
    line,
    common_lines,
    total_pages
):
    """
    Detect strongly repeated lines.
    """

    if not line:
        return False

    key = line.lower().strip()

    count = common_lines.get(
        key,
        0
    )

    if count < 4:
        return False

    if total_pages <= 0:
        return False

    ratio = count / total_pages

    return ratio >= 0.08


# ============================================================
# REFERENCE DETECTION
# ============================================================

def is_reference_line(line):
    """
    Detect standalone bibliography/reference lines.

    We deliberately keep this conservative because legitimate
    evidence can contain years and organization names.
    """

    if not line:
        return False

    line = normalize_line(
        line
    )

    lower = line.lower()

    # Explicit bibliography sections.
    if lower.startswith(
        (
            "references:",
            "bibliography:",
            "sources:"
        )
    ):
        return True

    # Numbered citation/reference.
    #
    # Example:
    # 44 Bordoloi, M., & Pandey, S. (2022...
    if re.match(
        r"^\d{1,3}\s+[A-Z][A-Za-z]+.*\(\d{4}[a-z]?\)",
        line
    ):
        return True

    return False


def is_footnote_line(line):
    """
    Detect obvious standalone footnote/reference lines.
    """

    if not line:
        return False

    line = normalize_line(
        line
    )

    # Protect percentages.
    if re.match(
        r"^\d+(?:\.\d+)?%",
        line
    ):
        return False

    # Example:
    # 44 Bordoloi...
    if re.match(
        r"^\d{1,3}\s+[A-Z][A-Za-z]",
        line
    ):
        return True

    return False


def is_reference_only_chunk(text):
    """
    Detect citation-only fragments that should not become
    semantic evidence chunks.
    """

    if not text:
        return True

    text = normalize_text(
        text
    )

    if not text:
        return True

    # --------------------------------------------------------
    # Parenthesized citation.
    # --------------------------------------------------------

    if re.fullmatch(
        r"\([^)]{20,250}\)",
        text
    ):
        return True

    # --------------------------------------------------------
    # Government / Ministry reference fragments.
    # --------------------------------------------------------

    reference_title_patterns = [

        r"^Government of India\s*[—-]",

        r"^Government of India\s*:",

        r"^Ministry of Education\s*[—-]",

        r"^Ministry of Education\s*:",

    ]

    for pattern in reference_title_patterns:

        if re.search(
            pattern,
            text,
            re.IGNORECASE
        ):
            return True

    # --------------------------------------------------------
    # Citation ending with a year.
    # --------------------------------------------------------

    if re.search(
        r"\b\d{4}\)?\.?$",
        text
    ):

        citation_words = [

            "education",
            "government",
            "ministry",
            "report",
            "policy",
            "nep",
            "ncf",
            "india",
            "unicef",
            "unesco",

        ]

        lower = text.lower()

        hits = sum(
            word in lower
            for word in citation_words
        )

        if hits >= 2:
            return True

    return False


# ============================================================
# INLINE REFERENCE ARTIFACT CLEANUP
# ============================================================

def remove_inline_reference_artifacts(text):
    """
    Remove obvious reference fragments accidentally inserted
    into normal prose by PDF extraction.

    Example corruption:

        infrastructure, such of Education, Government of India.
        as separate functional toilets

    becomes:

        infrastructure, such as separate functional toilets
    """

    if not text:
        return ""

    patterns = [

        r"\bsuch\s+of\s+Education,\s+Government\s+of\s+India\.\s+as\b",

        r"\bof\s+Education,\s+Government\s+of\s+India\.\s+as\b",

    ]

    for pattern in patterns:

        text = re.sub(
            pattern,
            "such as",
            text,
            flags=re.IGNORECASE
        )

    # Remove citation-only parenthesized fragments.
    text = re.sub(
        r"\(\s*[^()]{20,180},\s*\d{4}\s*\)\s*\.",
        "",
        text
    )

    return normalize_text(
        text
    )


# ============================================================
# HEADING DETECTION
# ============================================================

def is_heading(line):
    """
    Detect likely document headings.

    Examples:

        Chapter IV Challenges and Bottlenecks

        4.1.3 Gaps in Equity and Inclusion

        (iv) Uneven Access...

        (v) Physical Infrastructure...
    """

    if not line:
        return False

    line = normalize_line(
        line
    )

    if len(line) > 220:
        return False

    # --------------------------------------------------------
    # Chapter headings.
    # --------------------------------------------------------

    if re.match(
        r"^Chapter\s+[IVXLC]+\b",
        line,
        re.IGNORECASE
    ):
        return True

    # --------------------------------------------------------
    # Numbered headings.
    # --------------------------------------------------------

    if re.match(
        r"^\d+(?:\.\d+)+\s+\S+",
        line
    ):
        return True

    # --------------------------------------------------------
    # Roman subsections.
    # --------------------------------------------------------

    if re.match(
        r"^\([ivxlcdm]+\)\s+\S+",
        line,
        re.IGNORECASE
    ):
        return True

    # --------------------------------------------------------
    # Alphabetic subsections.
    # --------------------------------------------------------

    if re.match(
        r"^\([A-Z]\)\s+\S+",
        line
    ):
        return True

    return False


def clean_heading(text):
    """Clean section metadata."""

    text = normalize_line(
        text
    )

    return text.strip()


# ============================================================
# TOC / NAVIGATION DETECTION
# ============================================================

def is_toc_page(text):
    """
    Detect pages containing table-of-contents/navigation
    material instead of substantive evidence.
    """

    text = normalize_text(
        text
    )

    if not text:
        return True

    lower = text.lower()

    navigation_markers = [

        "table of contents",

        "list of figures",

        "list of tables",

        "list of maps",

        "list of abbreviations",

    ]

    if any(
        marker in lower
        for marker in navigation_markers
    ):
        return True

    # Systemic recommendation index.
    if re.search(
        r"\bA\.\s*SYSTEMIC RECOMMENDATIONS\b",
        text,
        re.IGNORECASE
    ):
        return True

    # Many numbered entries indicate TOC/index.
    recommendation_entries = len(
        re.findall(
            r"\b\d+[A-E]?\.\s+[A-Z]",
            text
        )
    )

    if recommendation_entries >= 6:
        return True

    # Many chapter entries on a short page.
    chapter_entries = len(
        re.findall(
            r"\bChapter\s+[IVXLC]+\b",
            text,
            re.IGNORECASE
        )
    )

    if (
        chapter_entries >= 3
        and len(text) < 2500
    ):
        return True

    return False


def is_title_only_page(text):
    """
    Detect report-title-only pages.
    """

    text = normalize_text(
        text
    )

    if not text:
        return True

    lower = text.lower()

    title_markers = [

        "policy recommendations with implementation roadmap",

        "school education system in india:",

    ]

    title_hits = sum(
        marker in lower
        for marker in title_markers
    )

    if (
        title_hits >= 1
        and len(text) < 300
    ):
        return True

    return False


def is_navigation_heading(text):
    """
    Detect headings belonging to navigation material.
    """

    text = normalize_text(
        text
    )

    if not text:
        return True

    lower = text.lower()

    markers = [

        "table of contents",

        "list of figures",

        "list of tables",

        "list of maps",

        "list of abbreviations",

    ]

    if any(
        marker in lower
        for marker in markers
    ):
        return True

    if re.search(
        r"\bA\.\s*SYSTEMIC RECOMMENDATIONS\b",
        text,
        re.IGNORECASE
    ):
        return True

    return False


# ============================================================
# PAGE CLEANING
# ============================================================

def clean_page(
    page,
    common_lines,
    total_pages
):
    """
    Clean one PDF page.
    """

    page_number = page.get(
        "page"
    )

    raw_text = normalize_text(
        page.get(
            "text",
            ""
        )
    )

    if not raw_text:

        return {
            "page": page_number,
            "lines": []
        }

    # --------------------------------------------------------
    # Remove complete TOC/navigation pages.
    # --------------------------------------------------------

    if is_toc_page(
        raw_text
    ):

        return {
            "page": page_number,
            "lines": []
        }

    # --------------------------------------------------------
    # Remove title-only pages.
    # --------------------------------------------------------

    if is_title_only_page(
        raw_text
    ):

        return {
            "page": page_number,
            "lines": []
        }

    cleaned_lines = []

    for raw_line in raw_text.splitlines():

        line = normalize_line(
            raw_line
        )

        if not line:

            # Preserve paragraph boundary.
            cleaned_lines.append("")

            continue

        # ----------------------------------------------------
        # Page numbers.
        # ----------------------------------------------------

        if is_page_number(
            line
        ):
            continue

        # ----------------------------------------------------
        # Repeated headers/footers.
        # ----------------------------------------------------

        if is_repeated_header_or_footer(
            line,
            common_lines,
            total_pages
        ):
            continue

        # ----------------------------------------------------
        # Standalone references.
        # ----------------------------------------------------

        if is_reference_line(
            line
        ):
            continue

        # ----------------------------------------------------
        # Standalone footnotes.
        # ----------------------------------------------------

        if is_footnote_line(
            line
        ):
            continue

        cleaned_lines.append(
            line
        )

    return {
        "page": page_number,
        "lines": cleaned_lines
    }


# ============================================================
# DOCUMENT STREAM
# ============================================================

def build_document_stream(
    cleaned_pages
):
    """
    Build document stream while preserving page boundaries.
    """

    stream = []

    for page in cleaned_pages:

        page_number = page[
            "page"
        ]

        for line in page[
            "lines"
        ]:

            stream.append(
                {
                    "page": page_number,
                    "text": line
                }
            )

        # Explicit page boundary.
        stream.append(
            {
                "page": page_number,
                "text": "",
                "page_boundary": True
            }
        )

    return stream


# ============================================================
# LINE JOINING
# ============================================================

def join_lines(lines):
    """
    Join PDF physical lines into logical paragraph text.
    """

    parts = []

    for line in lines:

        line = normalize_line(
            line
        )

        if not line:
            continue

        parts.append(
            line
        )

    if not parts:
        return ""

    text = " ".join(
        parts
    )

    # --------------------------------------------------------
    # Repair words broken by PDF line wrapping (lowercase pairs only;
    # preserve digit ranges such as 2024-25).
    # --------------------------------------------------------

    text = re.sub(
        r"([a-z])-\s+([a-z])",
        r"\1\2",
        text
    )

    text = re.sub(
        r"(\d)-\s+(\d)",
        r"\1-\2",
        text
    )

    text = re.sub(
        r"\s+([,.;:!?])",
        r"\1",
        text
    )

    return text.strip()


# ============================================================
# PAGE CONTINUATION DETECTION
# ============================================================

def looks_like_paragraph_continuation(
    previous_text,
    next_text
):
    """
    Conservative continuation detector.

    Used primarily across page boundaries.
    """

    if not previous_text:
        return False

    if not next_text:
        return False

    previous_text = previous_text.strip()
    next_text = next_text.strip()

    # Heading = new block.
    if is_heading(
        next_text
    ):
        return False

    # Strong continuation starters.
    lower_next = next_text.lower()

    continuation_starts = (

        "and ",

        "or ",

        "but ",

        "as ",

        "such ",

        "which ",

        "while ",

        "where ",

        "that ",

        "these ",

        "those ",

        "for ",

        "from ",

        "to ",

        "in ",

        "of ",

        "with ",

        "alongside ",

        "particularly ",

        "especially ",

        "resulting ",

        "thereby ",

    )

    if lower_next.startswith(
        continuation_starts
    ):
        return True

    # Previous paragraph is clearly incomplete.
    if previous_text.endswith(
        (
            "and",

            "or",

            "but",

            "as",

            "such",

            "of",

            "to",

            "for",

            "with",

            "from",

            "the",

            "a",

            "an",

        )
    ):
        return True

    return False


# ============================================================
# PARAGRAPH RECONSTRUCTION
# ============================================================

def build_paragraph_blocks(
    stream
):
    """
    Reconstruct logical paragraphs.

    Page metadata is retained exactly.
    """

    blocks = []

    current_lines = []
    current_pages = []

    pending_boundary = False

    for item in stream:

        text = item.get(
            "text",
            ""
        )

        page = item.get(
            "page"
        )

        is_boundary = item.get(
            "page_boundary",
            False
        )

        # ----------------------------------------------------
        # Page boundary.
        # ----------------------------------------------------

        if is_boundary:

            pending_boundary = True

            continue

        # ----------------------------------------------------
        # Empty physical line.
        # ----------------------------------------------------

        if not text:

            if current_lines:

                paragraph = join_lines(
                    current_lines
                )

                if paragraph:

                    blocks.append(
                        {
                            "text": paragraph,
                            "pages": sorted(
                                set(
                                    current_pages
                                )
                            )
                        }
                    )

                current_lines = []
                current_pages = []

            pending_boundary = False

            continue

        # ----------------------------------------------------
        # Heading.
        # ----------------------------------------------------

        if is_heading(
            text
        ):

            if current_lines:

                paragraph = join_lines(
                    current_lines
                )

                if paragraph:

                    blocks.append(
                        {
                            "text": paragraph,
                            "pages": sorted(
                                set(
                                    current_pages
                                )
                            )
                        }
                    )

                current_lines = []
                current_pages = []

            blocks.append(
                {
                    "text": text,
                    "pages": [page],
                    "is_heading": True
                }
            )

            pending_boundary = False

            continue

        # ----------------------------------------------------
        # Continuation after page boundary.
        # ----------------------------------------------------

        if pending_boundary:

            if current_lines:

                previous_text = join_lines(
                    current_lines
                )

                if (
                    looks_like_paragraph_continuation(
                        previous_text,
                        text
                    )
                    and page
                    == max(current_pages) + 1
                ):

                    current_lines.append(
                        text
                    )

                    current_pages.append(
                        page
                    )

                    pending_boundary = False

                    continue

                # Not a continuation.
                paragraph = join_lines(
                    current_lines
                )

                if paragraph:

                    blocks.append(
                        {
                            "text": paragraph,
                            "pages": sorted(
                                set(
                                    current_pages
                                )
                            )
                        }
                    )

                current_lines = []
                current_pages = []

            pending_boundary = False

        # ----------------------------------------------------
        # Normal line.
        # ----------------------------------------------------

        current_lines.append(
            text
        )

        current_pages.append(
            page
        )

    # --------------------------------------------------------
    # Final block.
    # --------------------------------------------------------

    if current_lines:

        paragraph = join_lines(
            current_lines
        )

        if paragraph:

            blocks.append(
                {
                    "text": paragraph,
                    "pages": sorted(
                        set(
                            current_pages
                        )
                    )
                }
            )

    return blocks


# ============================================================
# LONG PARAGRAPH SPLITTING
# ============================================================

def _tail_overlap(text: str, overlap_chars: int) -> str:
    """Return up to overlap_chars from the end of text, snapped to a word boundary."""
    if overlap_chars <= 0 or not text:
        return ""
    if len(text) <= overlap_chars:
        return text.strip()
    snippet = text[-overlap_chars:]
    space_idx = snippet.find(" ")
    if space_idx != -1 and space_idx < len(snippet) - 10:
        snippet = snippet[space_idx + 1:]
    return snippet.strip()


def split_by_sentences(
    text,
    max_chars,
    overlap_chars=DEFAULT_OVERLAP_CHARS,
):
    """
    Split long paragraphs at sentence boundaries (English + Indic danda/double-danda)
    with optional ~150-char trailing overlap.
    """

    text = normalize_text(
        text
    )

    if len(text) <= max_chars:
        return [text]

    sentences = re.split(
        r"(?<=[.!?।॥])\s+",
        text
    )

    pieces = []

    current = ""

    for sentence in sentences:

        sentence = sentence.strip()

        if not sentence:
            continue

        if not current:

            current = sentence

            continue

        candidate = (
            current
            + " "
            + sentence
        )

        if len(candidate) <= max_chars:

            current = candidate

        else:

            pieces.append(
                current
            )

            overlap = _tail_overlap(current, overlap_chars) if overlap_chars else ""
            # Do not bleed a previous Figure/Table block into a new Figure/Table chunk
            if re.match(r"^(?:Figure|Table|As highlighted in Figure)\b", sentence, re.IGNORECASE):
                overlap = ""
            if overlap and len(overlap) + 1 + len(sentence) <= max_chars:
                current = overlap + " " + sentence
            else:
                current = sentence

    if current:
        pieces.append(
            current
        )

    return pieces


def split_by_words(
    text,
    max_chars
):
    """
    Final fallback if one sentence itself exceeds max_chars.
    """

    words = text.split()

    pieces = []

    current = ""

    for word in words:

        candidate = (
            word
            if not current
            else current + " " + word
        )

        if len(candidate) <= max_chars:

            current = candidate

        else:

            if current:
                pieces.append(
                    current
                )

            current = word

    if current:
        pieces.append(
            current
        )

    return pieces


def split_long_text(
    text,
    max_chars,
    overlap_chars=DEFAULT_OVERLAP_CHARS,
):
    """
    Sentence-aware first, word-aware fallback.
    """

    if len(text) <= max_chars:
        return [text]

    sentence_pieces = split_by_sentences(
        text,
        max_chars,
        overlap_chars=overlap_chars,
    )

    final = []

    for piece in sentence_pieces:

        if len(piece) <= max_chars:

            final.append(
                piece
            )

        else:

            final.extend(
                split_by_words(
                    piece,
                    max_chars
                )
            )

    return final


# ============================================================
# SHORT CHUNK CLASSIFICATION
# ============================================================

def is_meaningful_short_chunk(
    text
):
    """
    Determine whether a short chunk contains meaningful prose.

    We do NOT automatically remove every short chunk because
    some legitimate evidence can be concise.
    """

    text = normalize_text(
        text
    )

    if not text:
        return False

    if len(text) >= MIN_CHUNK_CHARS:
        return True

    # Reference-only fragments.
    if is_reference_only_chunk(
        text
    ):
        return False

    # Very short heading fragments are metadata, not evidence.
    if is_heading(
        text
    ):
        return False

    # Keep short meaningful prose (Unicode-aware for Latin and Indic scripts).
    if _count_meaningful_words(text, min_letters=2) >= 6:
        return True

    return False


# ============================================================
# SHORT CONTINUATION MERGING
# ============================================================

def merge_short_continuations(
    chunks,
    max_chars
):
    """
    Merge short fragments into the previous chunk when they
    clearly continue the previous text.

    This specifically prevents cases like:

        Chunk 323:
        NEP 2020 Clauses 7.6 and

        Chunk 324:
        7.8 highlight the importance...

    from becoming separate retrieval chunks.
    """

    if not chunks:
        return []

    result = []

    for chunk in chunks:

        text = chunk[
            "text"
        ].strip()

        # ----------------------------------------------------
        # First chunk.
        # ----------------------------------------------------

        if not result:

            result.append(
                chunk
            )

            continue

        previous = result[-1]

        previous_text = previous[
            "text"
        ].strip()

        # ----------------------------------------------------
        # Never merge headings.
        # ----------------------------------------------------

        if is_heading(
            text
        ):

            result.append(
                chunk
            )

            continue

        # ----------------------------------------------------
        # Reference fragments are handled separately.
        # ----------------------------------------------------

        if is_reference_only_chunk(
            text
        ):

            # Don't keep obvious reference fragments.
            continue

        # ----------------------------------------------------
        # Only merge suspiciously short chunks.
        # ----------------------------------------------------

        if len(text) >= MIN_CHUNK_CHARS:

            result.append(
                chunk
            )

            continue

        # ----------------------------------------------------
        # Get page metadata.
        # ----------------------------------------------------

        previous_pages = previous.get(
            "pages",
            []
        )

        current_pages = chunk.get(
            "pages",
            []
        )

        if (
            not previous_pages
            or not current_pages
        ):

            result.append(
                chunk
            )

            continue

        previous_page = max(
            previous_pages
        )

        current_page = min(
            current_pages
        )

        # Only same page or immediate next page.
        if current_page not in (
            previous_page,
            previous_page + 1
        ):

            result.append(
                chunk
            )

            continue

        candidate = (
            previous_text
            + " "
            + text
        )

        # Never exceed max_chars.
        if len(candidate) > max_chars:

            result.append(
                chunk
            )

            continue

        # ----------------------------------------------------
        # Strong continuation signals.
        # ----------------------------------------------------

        lower_text = text.lower()

        continuation = False

        # Fragment starts lowercase/alphanumeric.
        if re.match(
            r"^[a-z0-9]",
            text
        ):
            continuation = True

        # Previous chunk clearly ends incomplete.
        if previous_text.lower().endswith(
            (
                "and",

                "or",

                "but",

                "as",

                "of",

                "to",

                "for",

                "with",

                "from",

                "the",

                "a",

                "an",

            )
        ):
            continuation = True

        # Numbered continuation like:
        #
        # 7.6 and
        # 7.8 highlight...
        if re.match(
            r"^\d",
            text
        ) and previous_text.endswith(
            (
                "and",
                "or",
                ",",
            )
        ):
            continuation = True

        if continuation:

            previous[
                "text"
            ] = normalize_text(
                candidate
            )

            previous[
                "pages"
            ] = sorted(
                set(
                    previous_pages
                    + current_pages
                )
            )

        else:

            result.append(
                chunk
            )

    return result


# ============================================================
# CREATE CHUNKS
# ============================================================

def create_chunks(
    pages,
    max_chars=DEFAULT_MAX_CHARS,
    overlap_chars=DEFAULT_OVERLAP_CHARS,
    quarantined_out=None,
):
    """
    Complete PRAGYA PDF chunking pipeline.
    """

    if not pages:
        return []

    if max_chars < 200:

        raise ValueError(
            "max_chars must be >= 200"
        )

    total_pages = len(
        pages
    )

    page_meta = {}
    for p in pages:
        pno = p.get("page")
        page_meta[pno] = {
            "printed_page": p.get("printed_page"),
            "unreadable_ratio": float(p.get("unreadable_ratio", 0.0) or 0.0),
            "norm_text": normalize_text(p.get("text", "")),
        }

    # --------------------------------------------------------
    # 1. Detect common headers / footers.
    # --------------------------------------------------------

    common_lines = collect_common_lines(
        pages
    )

    # --------------------------------------------------------
    # 2. Clean pages.
    # --------------------------------------------------------

    cleaned_pages = []

    for page in pages:

        cleaned_pages.append(
            clean_page(
                page,
                common_lines,
                total_pages
            )
        )

    # --------------------------------------------------------
    # 3. Build document stream.
    # --------------------------------------------------------

    stream = build_document_stream(
        cleaned_pages
    )

    # --------------------------------------------------------
    # 4. Reconstruct logical paragraphs.
    # --------------------------------------------------------

    blocks = build_paragraph_blocks(
        stream
    )

    # --------------------------------------------------------
    # 5. Convert blocks into chunks.
    # --------------------------------------------------------

    raw_chunks = []

    current_section = "FRONT MATTER"

    for block in blocks:

        text = normalize_text(
            block["text"]
        )

        if not text:
            continue

        # ----------------------------------------------------
        # Clean inline PDF artifacts.
        # ----------------------------------------------------

        text = remove_inline_reference_artifacts(
            text
        )

        if not text:
            continue

        # ----------------------------------------------------
        # Heading.
        # ----------------------------------------------------

        if block.get(
            "is_heading",
            False
        ):

            heading = clean_heading(
                text
            )

            if not heading:
                continue

            if is_navigation_heading(
                heading
            ):
                continue

            current_section = heading

            continue

        # ----------------------------------------------------
        # Remove reference-only blocks.
        # ----------------------------------------------------

        if is_reference_only_chunk(
            text
        ):
            continue

        # ----------------------------------------------------
        # Split oversized paragraphs.
        # ----------------------------------------------------

        pieces = split_long_text(
            text,
            max_chars,
            overlap_chars=overlap_chars,
        )

        for piece in pieces:

            piece = remove_inline_reference_artifacts(
                piece
            )

            piece = normalize_text(
                piece
            )

            if not piece:
                continue

            if is_reference_only_chunk(
                piece
            ):
                continue

            # ------------------------------------------------
            # Preserve meaningful short prose.
            # ------------------------------------------------

            if not is_meaningful_short_chunk(
                piece
            ):
                continue

            pages_for_chunk = block.get(
                "pages",
                []
            )

            first_page = (
                pages_for_chunk[0]
                if pages_for_chunk
                else None
            )

            raw_chunks.append(
                {
                    "source": "",
                    "page": first_page,
                    "pages": sorted(
                        set(
                            pages_for_chunk
                        )
                    ),
                    "section": (
                        current_section
                        if current_section
                        else "FRONT MATTER"
                    ),
                    "text": piece
                }
            )

    # --------------------------------------------------------
    # 6. Merge short continuation fragments.
    # --------------------------------------------------------

    chunks = merge_short_continuations(
        raw_chunks,
        max_chars
    )

    # --------------------------------------------------------
    # 7. Exact duplicate removal.
    # --------------------------------------------------------

    unique_chunks = []

    seen = set()

    for chunk in chunks:

        key = normalized_key(
            chunk["text"]
        )

        if not key:
            continue

        if key in seen:
            continue

        seen.add(
            key
        )

        unique_chunks.append(
            chunk
        )

    chunks = unique_chunks

    # --------------------------------------------------------
    # 7b. Quarantine unreadable / control-char chunks (never index garble).
    # --------------------------------------------------------

    clean_chunks = []
    for chunk in chunks:
        ctext = chunk["text"]
        pages_for_chunk = chunk.get("pages") or ([chunk["page"]] if chunk.get("page") is not None else [])
        max_unreadable = max(
            (page_meta.get(p, {}).get("unreadable_ratio", 0.0) for p in pages_for_chunk),
            default=0.0,
        )
        g_ratio = garble_ratio(ctext)
        has_ctrl = _has_raw_control_chars(ctext) or has_control_chars(ctext)
        if has_ctrl or max_unreadable >= QUARANTINE_UNREADABLE_THRESHOLD or g_ratio >= 0.10:
            if quarantined_out is not None:
                quarantined_out.append({
                    "source": chunk.get("source", ""),
                    "page": chunk.get("page"),
                    "pages": pages_for_chunk,
                    "reason": (
                        "control_chars" if has_ctrl
                        else "page_unreadable_ratio>=0.30" if max_unreadable >= QUARANTINE_UNREADABLE_THRESHOLD
                        else "garble_ratio>=0.10"
                    ),
                    "page_unreadable_ratio": round(max_unreadable, 4),
                    "garble_ratio": round(g_ratio, 4),
                    "text_preview": ctext[:160],
                })
            continue
        clean_chunks.append(chunk)

    chunks = clean_chunks

    # --------------------------------------------------------
    # 8. Attach provenance metadata (sha256, start_char, end_char, printed_page) & IDs.
    # --------------------------------------------------------

    for chunk_id, chunk in enumerate(
        chunks
    ):
        ctext = chunk["text"]
        first_page = chunk.get("page")
        pm = page_meta.get(first_page, {})
        page_text = pm.get("norm_text", "")
        anchor = ctext[:48]
        start_char = page_text.find(anchor) if (page_text and anchor) else -1
        if start_char < 0:
            start_char = 0
        end_char = start_char + len(ctext)

        chunk["chunk_id"] = chunk_id
        chunk["printed_page"] = pm.get("printed_page")
        chunk["start_char"] = start_char
        chunk["end_char"] = end_char
        chunk["text_sha256"] = hashlib.sha256(ctext.encode("utf-8")).hexdigest()

    return chunks


# ============================================================
# JUNK DETECTOR
# ============================================================

def is_junk_chunk(
    text
):
    """
    Public helper used by external tests.
    """

    text = normalize_text(
        text
    )

    if not text:
        return True

    # Standalone page number.
    if is_page_number(
        text
    ):
        return True

    # Reference-only chunk.
    if is_reference_only_chunk(
        text
    ):
        return True

    # No meaningful alphabetic/Unicode word content.
    if _count_meaningful_words(text, min_letters=2) < 1:
        return True

    return False


# ============================================================
# QUALITY AUDIT
# ============================================================

def audit_chunks(
    chunks,
    max_chars=DEFAULT_MAX_CHARS
):
    """
    Run complete chunk quality audit.
    """

    print()
    print("=" * 70)
    print(
        "PRAGYA CHUNK QUALITY AUDIT"
    )
    print("=" * 70)

    if not chunks:

        print(
            "No chunks found."
        )

        return

    lengths = [
        len(c["text"])
        for c in chunks
    ]

    print(
        f"Total chunks: {len(chunks)}"
    )

    print(
        f"Minimum size: {min(lengths)}"
    )

    print(
        f"Maximum size: {max(lengths)}"
    )

    # --------------------------------------------------------
    # Short chunks.
    # --------------------------------------------------------

    short = [
        c
        for c in chunks
        if len(c["text"]) < MIN_CHUNK_CHARS
    ]

    print(
        f"Chunks <{MIN_CHUNK_CHARS} chars: "
        f"{len(short)}"
    )

    # --------------------------------------------------------
    # Oversized chunks.
    # --------------------------------------------------------

    oversized = [
        c
        for c in chunks
        if len(c["text"]) > max_chars
    ]

    print(
        f"Chunks >{max_chars} chars: "
        f"{len(oversized)}"
    )

    # --------------------------------------------------------
    # Junk.
    # --------------------------------------------------------

    junk = [
        c
        for c in chunks
        if is_junk_chunk(
            c["text"]
        )
    ]

    print(
        f"Junk chunks: {len(junk)}"
    )

    # --------------------------------------------------------
    # Duplicate chunks.
    # --------------------------------------------------------

    keys = [
        normalized_key(
            c["text"]
        )
        for c in chunks
    ]

    duplicates = (
        len(keys)
        - len(set(keys))
    )

    print(
        f"Duplicate chunks: {duplicates}"
    )

    # --------------------------------------------------------
    # Missing section.
    # --------------------------------------------------------

    missing_section = [
        c
        for c in chunks
        if not c.get(
            "section"
        )
    ]

    print(
        f"Chunks without section: "
        f"{len(missing_section)}"
    )

    # --------------------------------------------------------
    # Invalid cross-page chunks.
    # --------------------------------------------------------

    invalid_page_ranges = []

    for c in chunks:

        pages_for_chunk = c.get(
            "pages",
            []
        )

        if not pages_for_chunk:
            continue

        sorted_pages = sorted(
            set(
                pages_for_chunk
            )
        )

        for a, b in zip(
            sorted_pages,
            sorted_pages[1:]
        ):

            if b != a + 1:

                invalid_page_ranges.append(
                    c
                )

                break

    print(
        f"Invalid cross-page chunks: "
        f"{len(invalid_page_ranges)}"
    )

    print(
        "=" * 70
    )

    # --------------------------------------------------------
    # Details.
    # --------------------------------------------------------

    if short:

        print()
        print(
            "SHORT CHUNKS:"
        )

        for c in short:

            print(
                f"ID={c['chunk_id']} "
                f"PAGES={c.get('pages')} "
                f"SIZE={len(c['text'])}"
            )

            print(
                f"TEXT={c['text']!r}"
            )

            print(
                "-" * 70
            )

    if junk:

        print()
        print(
            "JUNK CHUNKS:"
        )

        for c in junk:

            print(
                f"ID={c['chunk_id']} "
                f"PAGES={c.get('pages')} "
                f"TEXT={c['text'][:200]!r}"
            )

    if missing_section:

        print()
        print(
            "CHUNKS WITHOUT SECTION:"
        )

        for c in missing_section:

            print(
                f"ID={c['chunk_id']} "
                f"PAGES={c.get('pages')} "
                f"TEXT={c['text'][:200]!r}"
            )

    if invalid_page_ranges:

        print()
        print(
            "INVALID CROSS-PAGE CHUNKS:"
        )

        for c in invalid_page_ranges:

            print(
                f"ID={c['chunk_id']} "
                f"PAGES={c['pages']}"
            )


# ============================================================
# PAGE INSPECTION
# ============================================================

def print_page_chunks(
    chunks,
    page_number
):
    """
    Print chunks associated with a specific PDF page.
    """

    matches = [

        c
        for c in chunks
        if page_number in c.get(
            "pages",
            [c.get("page")]
        )

    ]

    print()
    print("=" * 70)
    print(
        f"PAGE {page_number} CHUNKS"
    )
    print("=" * 70)

    if not matches:

        print(
            "No chunks found."
        )

        return

    for chunk in matches:

        print()

        print(
            f"CHUNK ID: {chunk['chunk_id']}"
        )

        print(
            f"PAGE(S): {chunk.get('pages')}"
        )

        print(
            f"SECTION: {chunk['section']}"
        )

        print(
            f"CHARS: {len(chunk['text'])}"
        )

        print(
            "TEXT:"
        )

        print(
            chunk["text"]
        )

        print(
            "-" * 70
        )


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    print("=" * 70)
    print(
        "PRAGYA PARAGRAPH-AWARE PDF CHUNKER"
    )
    print("=" * 70)

    pdf_path = Path(
        "data/pdfs/"
        "School-Education-System-in-India.pdf"
    )

    if not pdf_path.exists():

        print()
        print(
            f"ERROR: PDF not found: "
            f"{pdf_path}"
        )

        raise SystemExit(1)

    # --------------------------------------------------------
    # Load PDF.
    # --------------------------------------------------------

    pages = load_pdf(
        pdf_path
    )

    print()
    print(
        f"SOURCE: {pdf_path.name}"
    )

    print(
        f"Pages: {len(pages)}"
    )

    # --------------------------------------------------------
    # Create chunks.
    # --------------------------------------------------------

    chunks = create_chunks(
        pages,
        max_chars=DEFAULT_MAX_CHARS
    )

    # --------------------------------------------------------
    # Add source.
    # --------------------------------------------------------

    for chunk in chunks:

        chunk["source"] = (
            pdf_path.name
        )

    print(
        f"Chunks: {len(chunks)}"
    )

    # --------------------------------------------------------
    # Show first 10 chunks.
    # --------------------------------------------------------

    print()
    print("=" * 70)

    for chunk in chunks[:10]:

        print()

        print(
            f"CHUNK {chunk['chunk_id']}"
        )

        print(
            f"Source: {chunk['source']}"
        )

        print(
            f"Page(s): {chunk.get('pages')}"
        )

        print(
            f"Section: {chunk['section']}"
        )

        print(
            f"Characters: "
            f"{len(chunk['text'])}"
        )

        print(
            f"Text: {chunk['text']}"
        )

        print(
            "-" * 70
        )

    # --------------------------------------------------------
    # Quality audit.
    # --------------------------------------------------------

    audit_chunks(
        chunks,
        max_chars=DEFAULT_MAX_CHARS
    )

    # --------------------------------------------------------
    # Inspect page 143.
    # --------------------------------------------------------

    print_page_chunks(
        chunks,
        143
    )

    # --------------------------------------------------------
    # Final count.
    # --------------------------------------------------------

    print()
    print("=" * 70)

    print(
        "TOTAL CHUNKS ACROSS ALL PDFs:",
        len(chunks)
    )

    print("=" * 70)