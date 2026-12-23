"""Local section-aware selection for customer research. Never edit the cited chunk."""
import re

RESEARCH = re.compile(
    r"\b(?:interviews?|survey(?:s| responses?)?|customer research|user research|feedback|"
    r"support tickets?|customer reviews?|complaints?|testimonials?)\b", re.I)
FILE = re.compile(r"\b(?:interviews?|surveys?|reviews?|feedback|tickets?|customer research)\b", re.I)
TURN = re.compile(r"\b[A-Z][a-z]{1,24}: (?=[A-Z“\"'])")
SURVEY = re.compile(r"\bsurvey (?:responses?|results?|findings)|\brespondents?\b", re.I)
UNRELATED = re.compile(
    r"\b(?:rules and scoring|scoring (?:rubric|instructions)|competition (?:instructions|rules)|"
    r"sign up alone|place you on a team|work in a team of|submission guidelines|"
    r"cost to (?:build|launch)|finance.s estimates|financial model(?:ing)?|added ARR|"
    r"fails? (?:its|the) pilot|payoffs? (?:are|times)|cost .{0,25}to build and launch|"
    r"agent pull requests in a week|per team per week|engineering statistics|"
    r"how to score|judging criteria|registration instructions|team registration|team formation|"
    r"probability the launch hits|expected value of a feature|"
    r"pull requests (?:opened|merged|per week)|engineering metrics)\b", re.I)
APPENDIX = re.compile(r"\bAppendix ([A-Z])\b(,? continued)?", re.I)


def excerpt(text):
    """Limit theme extraction to response text when a survey shares a table page."""
    match = SURVEY.search(text)
    if match and not UNRELATED.search(text[:match.start()]):
        text = re.split(r"\bTable [A-Z]\d+\b", text[match.start():], maxsplit=1)[0]
    if UNRELATED.search(text):
        return ""
    return text.strip()


def select(db, hits, tokens):
    # Expand only bounded document neighborhoods of query hits. Later pages
    # can contain dialogue without repeating the original research heading.
    digests = list(dict.fromkeys(r["digest"] for r in hits))[:12]
    # A dedicated feedback file can contain only quotes and no heading.
    for row in db.execute("SELECT name,digest FROM files ORDER BY name LIMIT 100"):
        if len(digests) >= 12:
            break
        if FILE.search(re.sub(r"[_-]", " ", row["name"])) and row["digest"] not in digests:
            digests.append(row["digest"])
    if not digests:
        return []
    rows = db.execute(f"""
        SELECT (SELECT min(name) FROM files WHERE files.digest=chunks.digest) AS document,
               digest, page, offset, body FROM chunks
        WHERE digest IN ({','.join('?' for _ in digests)})
        ORDER BY digest, page, offset LIMIT 500""", digests)
    ranked = []
    sections = set()
    pages = {}
    seen = set()
    for r in rows:
        text = r["body"]
        key = (r["digest"], r["page"])
        head = text[:200]
        heading = APPENDIX.search(head) if not r["offset"] else None
        dialogue = len(TURN.findall(text)) >= 2
        survey = SURVEY.search(text)
        if heading:
            section = (r["digest"], heading[1].upper())
            if RESEARCH.match(head[heading.end():].strip(" .:–-")):
                sections.add(section)
            if section in sections and (heading[2] or dialogue):
                pages[key] = "interview"
        if not excerpt(text):
            pages.pop(key, None)
            continue
        if survey:
            pages[key] = "survey"
        elif (dialogue and (heading or key in pages or RESEARCH.search(text))
              or RESEARCH.search(head) and not re.search(r"Appendix [A-Z].*Appendix", text, re.I)):
            pages[key] = "interview"
        elif FILE.search(re.sub(r"[_-]", " ", r["document"])):
            pages[key] = "feedback"
        if key not in pages:
            continue
        if pages[key] == "survey" and not survey and re.search(r"\bTable [A-Z]\d+", text):
            continue
        first = key not in seen
        seen.add(key)
        relevance = sum(token in text.casefold() for token in tokens)
        ranked.append(((first, bool(survey or dialogue), relevance), r))
    return [r for _, r in sorted(ranked, key=lambda pair: pair[0], reverse=True)]
