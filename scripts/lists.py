#!/usr/bin/env python3
"""
The clean lists for the Correspondence: every 2025 species of the union, and the journals and monographs that
published them. Offline and deterministic.

  python3 -I scripts/lists.py --coldp-zip clb-exports/<export>.zip --derived data/derived --raw data/raw \
      --review data/review/journal_review.tsv --out data/lists [--year 2025]

For another --year, its number replaces 2025 in the file names and rules below. The Garrulus journals
(data/raw/garrulus/c3_journals.tsv) are used as known titles where the file exists.
species_2025.tsv   one row per species of the union (COL26.11 XR + Plazi only + COL misdated), alphabetical:
                   name, authorship, origin, taxonomic group, kingdom to family (COL's; TreatmentBank's for
                   species COL lacks), COL ID and ChecklistBank URL, TreatmentBank treatment ID and URL, citation
                   of the original description, DOI, and journalID, the key into journals_2025.tsv.
journals_2025.tsv  one row per journal, series or monograph, alphabetical by title. journalID is the journal's
                   ISSN (the print ISSN where Crossref types one, ISSNs Crossref lists together count as one
                   journal), the ISBN of a monograph, else an artificial key X-<8 hex> derived from the normalised
                   title.

Journal of a species' publication, first that applies: Crossref's record of its DOI; COL's container title and
ISSN; the TreatmentBank article; the citation, read against every known title and abbreviation (Crossref,
COL, TreatmentBank, IPNI, Garrulus); the citation's own journal segment. Container titles lose a trailing
volume and pages ("Kogane, Tokyo 28:1-9"). Titles that stay ambiguous were reviewed by hand: the review file maps
a normalised variant to its type and proper title, which is then resolved like any other title, or to the ISSNs it
names for a title several journals share. Standard library.
"""
import argparse
import csv
import gzip
import hashlib
import html
import io
import json
import os
import re
import sys
import unicodedata
import zipfile
from collections import Counter, defaultdict

csv.field_size_limit(2 ** 31 - 1)
RELEASE = 317037
CLB_URL = "https://www.checklistbank.org/dataset/%d/taxon/%s"
TB_URL = "https://treatment.plazi.org/id/%s"
MONO_TYPES = {"book", "book-chapter", "monograph", "edited-book", "reference-book", "book-part", "book-section",
              "book-set", "book-series", "book-track", "dissertation", "report", "report-component"}
VOLUME = re.compile(r"[\s,.]*(?:(?<![A-Za-z])n\.?\s?s\.?\s+|(?<![A-Za-z])ns\s+|new series\s+|ser\.?\s*\d+\s*,?\s*|suppl\.?\s*|part\s+|no\.\s*)?(?:vol\.?\s*|volume\s+)?\(?\d+(?:[-–/.]\d+)?"
                    r"[A-Za-z]?\)?(?:\s*\([^)]*\))*(?:-[A-Za-z]?\d+)?\s*(?::\s*(?:pp?\.\s*)?[\deA-Za-z\[]|,\s+(?:pp?\.\s*)?[\de]\d*)",
                    re.I)
# a volume and issue that end the citation without pages: "Linzer biologische Beiträge 56(2)."
END_VOL = re.compile(r"[\s,]+(?:vol\.?\s*)?\d+(?:[-–/]\d+)?[A-Za-z]?(?:\s*\([^)]*\))*\s*$", re.I)
PUBLISHER = re.compile(r"\b(?:Press|Publish\w*|Verlag|Springer|Books|Editions?|Éditions?|Director|self-published|"
                       r"privately|Academic Publishing|University Press|Ltd\.?|GmbH|Inc\.?)\b", re.I)
# an author list rather than a journal: "Holloway, Graham J. & Andreas Herrmann", "Buck and Bennett"
AUTHORS = re.compile(r"^(?:see\s)?[A-Z][\w'’-]+,\s(?:[A-Z][\w'’-]+\s)*[A-Z]\.|^[A-Z][\w'’-]+ (?:and|&) [A-Z][\w'’-]+$|"
                     r"\b[A-Z]\.\s?[A-Z]?\.?\s?(?:&|and)\s|\bet al\.?$")
AUTHORS_LEFT = re.compile(r"\s&\s|\bet al\b|\b[A-Z]\.$|^in\s|,\s[A-Z]\.|\b[A-Z][a-zà-ž]+,\s[A-Z][a-zà-ž]+,\s")
TITLE_MARKS = re.compile(r"\b(?:sp\.\s?nov|spp\.\s?nov|n\.\s?sp|sp\.\s?n|gen\.\s?nov|new (?:\w+ )?(?:species|genus|subspecies))\b|"
                         r"\((?:Hymenoptera|Coleoptera|Diptera|Lepidoptera|Hemiptera|Araneae|Formicidae|Squamata|Bryozoa)",
                         re.I)
JOURNALISH = re.compile(r"\b(?:Journal|J\.|Society|Soc\.|Bulletin|Bull\.|Annals|Ann\.|Proceedings|Proc\.|Acta|Revista|"
                        r"Memoirs|Mem\.|Transactions|Trans\.|Records|Zeitschrift|Academy|Acad\.)", re.I)
# International Journal of Systematic and Evolutionary Microbiology: the validation lists of bacterial names
IJSEM = "1466-5026"
PAGES_ONLY = re.compile(r"\b\d+\s*pp\b|\bpp\.?\s*\d|\b\d+\s*(?:pages|S\.)(?:\W|$)")
YEARISH = re.compile(r"\(?\b(?:1[89]\d\d|20\d\d)[a-z]?\b\)?\.?|\((?:no date|n\.\s?d\.)\)\.?", re.I)
STOP = {"the", "of", "and", "de", "la", "le", "des", "du", "et", "and", "for", "in", "a", "an", "di",
        "der", "für", "fur", "und", "e", "y"}


def read_tsv(path):
  op = gzip.open if path.endswith(".gz") else open
  with op(path, "rt", encoding="utf-8", newline="") as f:
    return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def read_jsonl(path):
  if not os.path.exists(path):
    return []
  with gzip.open(path, "rt", encoding="utf-8") as f:
    return [json.loads(line) for line in f]


def norm_doi(doi):
  d = (doi or "").strip().lower()
  for p in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "https://dx.doi.org/", "doi:"):
    if d.startswith(p):
      d = d[len(p):]
  return d if d.startswith("10.") else ""


def norm_title(t):
  t = unicodedata.normalize("NFKD", (t or "").lower().replace("&", " and "))
  t = re.sub(r"[^\w ]", " ", "".join(ch for ch in t if not unicodedata.combining(ch)))
  return " ".join(w for w in t.split() if w not in STOP)


def unhtml(t):
  """Text without HTML tags and entities: COL citations carry DOI links, Crossref titles "&amp;"."""
  return re.sub(r"<[^<>]{1,300}>", "", html.unescape(re.sub(r"<[^<>]{1,300}>", "", t or "")))  # also "&lt;i&gt;"


def clean_container(t):
  """A container title without the volume and pages COL sometimes appends: 'Kogane, Tokyo 28:1-9'."""
  t = " ".join(unhtml(t).split())
  m = VOLUME.search(t)
  if m and m.start() > 2:
    t = t[:m.start()]
  t = re.sub(r"\(\s*\d[^)]*\)?\)?$|\s+\d+\s*\(.*$", "", t.strip(" .,;:"))  # "Insecta Mundi(1123)", "Insects 16((9))"
  words = t.split()
  # trailing volume, issue, article number, year: "Diversity 17", "Austral Entomology 64; e12719", ", vol. 31, no. 1"
  while len(words) > 1 and (re.search(r"\d", words[-1]) or words[-1].lower().strip(".,;:()") in ("vol", "no", "nr", "xx")):
    words.pop()
  t = " ".join(words).strip(" .,;:")
  # series markers: "Elytra, (N.S.)", "Richardiana, N.S", "Catharsius La Revue Nouvelle Série"
  t = re.sub(r"(?:[,\s]+\(?|\()(?:N\.\s?S\.?|NS|n\.\s?s\.?|nouvelle s[ée]rie|new series|neue folge|N\.\s?F\.?)\)?\.?$", "",
             t, flags=re.I)
  return t.strip(" .,;:")


def ipni_issns(text):
  """All ISSNs in IPNI's free-text ISSN field: 'Print: 2615-9023: online: 2815-5912', '24487589 (online)'."""
  out = []
  for m in re.finditer(r"\b(\d{4})-?(\d{3}[\dXx])\b", text or ""):
    out.append(f"{m.group(1)}-{m.group(2).upper()}")
  return out


def ipni_title(t):
  """IPNI's title without subtitle, place and bracketed romanisation: 'Acta Botanica Mexicana. Patzcuaro'."""
  t = re.sub(r"\s*\[[^\]]*\]", "", t or "")
  t = re.split(r"\s*[;:]\s", t)[0]
  ends = [m for m in re.finditer(r"(?<!\bSt)(?<!\bMt)\.\s", t)]
  segs = [t[:ends[-1].start()], t[ends[-1].end():]] if ends else [t]
  if len(segs) == 2 and len(segs[1].split()) <= 4 and all(w[:1].isupper() or w[:1] in "(&" for w in segs[1].replace(",", " ").split()):
    t = segs[0]
  return t.strip(" .,")


def first_word_agrees(a, b):
  a, b = norm_title(a).split(), norm_title(b).split()
  return bool(a and b and (a[0].startswith(b[0]) or b[0].startswith(a[0])))


def abbreviates(short, full):
  """True if every word of short starts the word of full in the same place: 'int syst evol microbiol' and
  'international systematic evolutionary microbiology' (ISO 4 style, stop words dropped by norm_title)."""
  a, f = short.split(), full.split()
  return len(a) == len(f) and len(a) >= 2 and all(w.startswith(x) for x, w in zip(a, f)) and a != f


def subtitle(title, q, rest):
  """True if the register title is the query followed by a subtitle ("Austrobaileya A Journal of Plant Systematics",
  "Gayana (Concepción)", "Darwiniana nueva serie"), not a longer title ("Fungi Iberici" for "Fungi")."""
  head = norm_title(re.split(r"\s*[:.(,;–]\s*|\s+-\s+", title)[0])
  return head == q or bool(re.match(r"(?:a|an|the)\s|.*\b(?:journal|serie|series|bulletin|revista|zeitschrift)\b", rest))


def art_key(title):
  return "X-" + hashlib.sha1(norm_title(title).encode()).hexdigest()[:8].upper()


class ISSNs:
  """Union-find over ISSNs that name one journal (print and electronic of one Crossref record)."""

  def __init__(self):
    self.p = {}

  def find(self, x):
    self.p.setdefault(x, x)
    while self.p[x] != x:
      self.p[x] = self.p[self.p[x]]
      x = self.p[x]
    return x

  def union(self, a, b):
    ra, rb = self.find(a), self.find(b)
    if ra != rb:
      self.p[max(ra, rb)] = min(ra, rb)


def norm_issn(i):
  i = (i or "").strip().upper()
  return i if re.fullmatch(r"\d{4}-\d{3}[\dX]", i) else ""


def review_issns(r):
  """The ISSNs a review row names in its optional issn column, ';'-separated."""
  return [i for i in (norm_issn(x) for x in (r.get("issn") or "").split(";")) if i]


def strip_tail(cit):
  """Drops URLs, DOIs and 'Available at' notes from the end of a citation."""
  c = re.sub(r"\s*(?:\bAvailable (?:at|from)\b|\bURL\b:?|https?://|\bdoi:\s*10\.|\bDOI:?\s*10\.|\b10\.\d{4,9}/)\S*.*$", "",
             cit or "", flags=re.I)
  return c.strip(" .,;")


def read_nlm(path):
  """The records of NLM's J_Medline.txt: dicts of its "Key: value" lines."""
  if not os.path.exists(path):
    return []
  recs, cur = [], {}
  with gzip.open(path, "rt", encoding="utf-8") as f:
    for line in f:
      if line.startswith("---"):
        if cur:
          recs.append(cur)
        cur = {}
      elif ": " in line:
        k, v = line.rstrip("\n").split(": ", 1)
        cur[k] = v.strip()
  if cur:
    recs.append(cur)
  return recs


SMALL = {"a", "an", "and", "of", "the", "in", "on", "for", "to", "de", "la", "le", "et", "und", "der", "die", "das",
         "del", "della", "di", "du", "des", "y", "e", "da", "do", "dos", "das", "for", "at", "by", "with", "fur", "für"}


def title_case(t):
  """NLM's sentence-case title in title case: "International journal of systematic ..." -> "International Journal of
  Systematic ...". Words with capitals inside ("mBio", "ISME") are left as they are."""
  out = []
  for n, w in enumerate((t or "").split()):
    if n and w.lower() in SMALL:
      out.append(w.lower())
    elif w[:1].islower() and w[1:] == w[1:].lower():
      out.append(w[:1].upper() + w[1:])
    else:
      out.append(w)
  return " ".join(out)


def citation_journal(cit, aliases):
  """The journal of a citation: a known title or abbreviation ending the part before the volume, else that part's
  last segment; a work with a page count and no volume is a monograph, named by its title. Returns (title, how,
  type)."""
  if "[Untitled" in (cit or ""):
    return "", "none", ""  # AntCat's "[Untitled. X sp. nov. attributed to ...]. In ..." names no journal
  c = re.sub(r"\s*\[[^\]\[()]{0,40}(?:\]|$)", "", strip_tail(cit)).strip(" .,;")
  c = re.sub(r"\s+\.(?=\s)", ".", re.sub(r"(?:\.\s*\(\d{4}\))+$", "", c))
  c = re.sub(r"\.(?:\s*\.)+", ".", c)
  # "... (Coleoptera: Curculionidae). monograph: 1-300": a book named by its title
  mono = re.search(r"(?:^|\.\s+)([^.]{12,}?(?:\([^)]*\))?)\.\s+monograph\s*:", c)
  if mono:
    return mono.group(1).strip(" .,;:"), "citation, monograph", "monograph"
  ipni_style = bool(re.search(r"[\d:]\s\((?:\d{4} publ\. )?\d{4}\)(?:[,.;]?\s*(?:nom\.|comb\.|stat\.|orth\.|sphalm\.|\().{0,120})?$", c))
  if ipni_style:
    # "Jones (2025). Austral. Orchid Res. 7: 239 (2025)", "Ann. Bot. Fenn. 62: 216 (2025)": up to the first number
    body = re.split(r"\(\d{4}\)\.\s+(?=\D)", c, maxsplit=1)[-1]
    j = re.split(r"\s+(?=[\d\[])|\s*:\s|\s+(?=\(\d{4})|\s+XX\b", body, maxsplit=1)[0].strip(" .,;:")
    # Index Fungorum style "Forejt & Vašutová, Mycol. Progr. 24: 5 (2025)", "Räsänen, J., & Stenberg. Nordic J. Bot.":
    # the journal follows the last author
    m = re.search(r"\s&\s*[^,&]*?(?:,\s|(?<=[a-zà-ž])\.\s)(?=\S)(.+)$", j)
    if m and not re.search(r"\)$", j[:m.start()]):
      j = m.group(1)
      stripped = re.sub(r"^(?:[A-Z]\.\s?)+(?=[A-Z][a-z])", "", j)
      if norm_title(j) not in aliases or len(stripped.split()) > 1:
        j = stripped
    elif ", " in j and AUTHORS_LEFT.search(j.rsplit(", ", 1)[0]):
      j = j.rsplit(", ", 1)[1]
    j = re.sub(r"^(?:in\s+)?[^.]*\bet al\.,\s*", "", j)
    if j:
      return j, "citation segment", ""
  vol = None
  for v in VOLUME.finditer(c):
    # the last volume, unless only another volume precedes it ("Journal ... 70(1): 218-234 93(3): 623-627")
    if vol is None or re.search(r"[A-Za-z]{3}", c[vol.end():v.start()]):
      vol = v
  end = END_VOL.search(c)
  if end and re.search(r"\bpp?\.?\s*$", c[:end.start()]):
    end = None
  m = vol or end or re.search(r"[:,]\s*e\d{4,}\b", c)  # an article number alone: "Journal ...: e2455949"
  if m and not (vol or end):
    vol = m
  head = c[:m.start()] if m else c
  head = re.sub(r"[\s,;]+(?:1[89]|20)\d\d[a-z]?\s*[;,.]?$", "", head)  # PubMed style "Microbiol 2025; 75:6575"
  ys = list(YEARISH.finditer(head))
  rest = head[ys[0].end():] if ys and head[ys[0].end():].strip(" .,;:)") else head
  rest = re.sub(r"^[\s.:,)]+", "", rest).strip(" .,;:")
  # authors without a year: "MacKay, W. P. New World Camponotus"
  rest = re.sub(r"^(?:[A-Z][\w'’-]+,\s(?:[A-Z]\.[\s-]?)+(?:,?\s*(?:&|and)\s+)?)+(?=[A-Z][a-z])", "", rest)
  if " In: " in rest or rest.startswith("In: "):
    rest = re.split(r"\bIn:\s", rest)[-1]
  words = rest.split()
  if not words:
    return "", "none", ""
  if vol is None and PAGES_ONLY.search(c):
    title = re.split(r"(?<=[a-z\)\]?!])\.\s+(?=[A-Z])", rest)[0]
    return title.strip(" .,;:"), "citation, monograph", "monograph"
  for n in range(min(len(words), 14), 0, -1):
    cand = " ".join(words[-n:])
    if re.search(r"(?<![A-Za-z])[a-z]{5,}\.\s", cand):
      continue  # across the end of a sentence: "... eight new species. Diversity"; a shorter one may start after it
    if n < len(words) and not re.search(r"[.,;:)\]]$", words[-n - 1]):
      continue  # a title starts after punctuation, not inside a longer one: "... Fauna and Environment"
    k = norm_title(cand)
    if k in aliases and len(k) >= 4:
      return cand.strip(" .,;:"), "known title in citation", ""
  # IPNI style "Jones (2025). Austral. Orchid Res. 7: 239 (2025)" and citations without author and year: all of it
  if ipni_style:
    return rest, "citation segment", ""
  segs = re.split(r"(?:(?<=[^\sA-Z.])|(?<=[A-Z]{2}))\.\s+(?=[A-Z0-9«“\"']|[a-z][A-Z])", rest)
  if len(segs) == 1 and m is None and len(words) > 8:
    return "", "none", ""
  last = segs[-1].strip(" .,;:")
  if PUBLISHER.search(last) and len(segs) > 1:
    return segs[0].strip(" .,;:"), "citation, monograph", "monograph"
  if (AUTHORS.search(last) and norm_title(last) not in aliases) or len(last) < 3 or TITLE_MARKS.search(last):
    return "", "none", ""
  return last, "citation segment", ""


def pub_key(doi, cit):
  """A publication: its DOI, else the citation up to its volume, so that IPNI-style citations of one article
  ("Austral. Orchid Res. 7: 239 (2025)", "...: 240 (2025)") count once."""
  if doi:
    return doi
  c = re.sub(r"(\d+[A-Za-z]?(?:\s*\([^)]*\))?)\s*:\s*\d.*$", r"\1", strip_tail(cit or ""))
  return "cit:" + norm_title(c) if c else ""


def fmt_people(people):
  out = []
  for a in people:
    given = "".join(p[0] + "." for p in re.split(r"[\s.\-]+", a.get("given") or "") if p)
    out.append(f"{a['family']}, {given}" if given else a["family"])
  if len(out) > 1:
    return ", ".join(out[:-1]) + " & " + out[-1]
  return out[0] if out else ""


def fmt_crossref(c):
  year = (c.get("online") or c.get("issued") or c.get("print") or "")[:4]
  parts = [f"{fmt_people(c.get('authors') or [])} ({year})".strip(), c.get("title") or ""]
  src = c.get("container") or ""
  if c.get("type") in ("book-chapter", "book-part", "book-section") and src:
    eds = fmt_people(c.get("editors") or [])
    src = "In: " + (eds + " (Eds) " if eds else "") + src
  vol = c.get("volume") or ""
  if c.get("issue"):
    vol += f"({c['issue']})"
  pages = c.get("page") or c.get("articleNumber") or ""
  loc = (vol + (": " + pages if pages else "")) if vol else pages
  if c.get("type") in MONO_TYPES and not c.get("container"):
    src = c.get("publisher") or ""
  tail = " ".join(x for x in (src, loc) if x)
  cit = ". ".join(p.rstrip(".") for p in parts + [tail] if p) + "."
  return cit + f" https://doi.org/{c['doi']}"


def coldp_extra(zip_path, ids):
  """Classification, remarks of the given COL IDs, from NameUsage.tsv."""
  out = {}
  with zipfile.ZipFile(zip_path) as zf:
    f = io.TextIOWrapper(zf.open("NameUsage.tsv"), encoding="utf-8", newline="")
    head = f.readline().rstrip("\n").split("\t")
    ix = {h.split(":", 1)[-1]: i for i, h in enumerate(head)}
    for line in f:
      i = line.split("\t", 1)[0]
      if i in ids:
        v = line.rstrip("\n").split("\t")
        out[i] = {k: v[ix[k]] for k in ("kingdom", "phylum", "class", "order", "family", "remarks", "scientificName",
                                          "authorship")}
  return out


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  for a in ("--coldp-zip", "--derived", "--raw", "--review", "--out"):
    ap.add_argument(a, required=True)
  ap.add_argument("--year", type=int, default=2025)
  args = ap.parse_args()
  D, R, Y = args.derived, args.raw, args.year

  names = {r["ID"]: r for r in read_tsv(os.path.join(D, f"col_{Y}_names.tsv"))}
  union = read_tsv(os.path.join(D, f"union_{Y}_names.tsv"))
  plazi = read_tsv(os.path.join(D, f"plazi_{Y}_names.tsv"))
  plazi_by_tr = {p["firstTreatment"]: p for p in plazi}
  plazi_by_col = {}
  for p in plazi:
    if p["colID"] and p["class"] in (f"col_{Y}", "col_spelling", "col_match", "col_variant"):
      plazi_by_col.setdefault(p["colID"], p)
  tb_species = {r["canonical"]: r for r in read_tsv(os.path.join(D, "plazi_tb_species.tsv"))}
  tb_articles = read_tsv(os.path.join(D, "plazi_tb_articles.tsv"))
  tb_by_doi = {norm_doi(a["doi"]): a for a in tb_articles if norm_doi(a["doi"])}
  cr = {}
  for r in read_jsonl(os.path.join(R, "crossref", "works.jsonl.gz")) + read_jsonl(os.path.join(R, "lists", "crossref_full.jsonl.gz")):
    if r.get("found"):
      cr[r["doi"]] = {**cr.get(r["doi"], {}), **r}
  # IPNI's record of a name can link an older publication of it: keep only those whose abbreviation agrees
  ipni = [r for r in read_jsonl(os.path.join(R, "lists", "ipni.jsonl.gz")) if r.get("found") and
          first_word_agrees(r["abbreviation"], r["publication"].get("abbreviation"))]
  gpath = os.path.join(R, "garrulus", "c3_journals.tsv")
  garrulus = read_tsv(gpath) if os.path.exists(gpath) else []
  review_rows = read_tsv(args.review) if os.path.exists(args.review) else []
  # "doi:<prefix>" rows: the journal of every DOI with that prefix, where Crossref files them under another journal
  doi_review = {r["variant"][4:].lower(): r for r in review_rows if r["variant"].startswith("doi:")}
  review = {norm_title(r["variant"]): r for r in review_rows if not r["variant"].startswith("doi:")}
  review_type = {**{norm_title(r["title"]): r["type"] for r in review.values() if r["title"]},
                 **{k: r["type"] for k, r in review.items()}}
  # Crossref's journal register, searched by title: the first candidate whose title matches
  register = []
  for r in read_jsonl(os.path.join(R, "lists", "crossref_journals.jsonl.gz")):
    q = norm_title(clean_container(r["query"]))
    for it in r["items"]:
      t = norm_title(it.get("title"))
      raw_q, raw_t = (re.sub(r"[^a-z ]", "", x.lower()) for x in (clean_container(r["query"]), it.get("title") or ""))
      ok = q == t or abbreviates(q, t) or (len(q) >= 5 and raw_t.startswith(raw_q + " ") and
                                              subtitle(it.get("title") or "", q, raw_t[len(raw_q) + 1:]) and len(t.split()) <= len(q.split()) + 6)
      if review.get(q, {}).get("type") == "noissn":
        ok = False
      ii = [norm_issn(i) for i in it.get("issn") or [] if norm_issn(i)]
      if ok and ii:
        register.append({"query": r["query"], "title": it["title"], "issn": ii, "issnTypes": it.get("issnTypes") or [],
                         "publisher": it.get("publisher")})
        break

  # Wikidata, searched by title: hits with an ISSN whose label, alias, title or ISO 4 abbreviation is the title
  wikidata = []
  for r in read_jsonl(os.path.join(R, "lists", "wikidata_journals.jsonl.gz")):
    q = norm_title(clean_container(r["query"]))
    if not q or review.get(q, {}).get("type") == "noissn":
      continue
    for it in r["items"]:
      names_ = it["title"] + it["labels"] + it["aliases"] + it["iso4"]
      if any(norm_title(x) == q for x in names_) or any(abbreviates(q, norm_title(x)) for x in it["iso4"]):
        ii = [norm_issn(i) for i in it["issn"] if norm_issn(i)]
        if ii:
          shown = next((x for x in it["title"] + it["labels"] if norm_title(x) == q), (it["title"] or it["labels"])[0])
          wikidata.append({"query": r["query"], "title": shown, "issn": ii, "names": names_})
          break

  # 1. ISSN groups
  issns = ISSNs()
  preferred = {}  # group member -> preferred id candidate (print ISSN)
  for c in cr.values():
    ii = [norm_issn(i) for i in c.get("issn") or []]
    ii = [i for i in ii if i]
    for i in ii[1:]:
      issns.union(ii[0], i)
    for t in c.get("issnTypes") or []:
      if t.get("type") == "print" and norm_issn(t.get("value")):
        preferred[norm_issn(t["value"])] = True
  for g in garrulus:
    if norm_issn(g["issn_l"]):
      issns.find(norm_issn(g["issn_l"]))
  for r in ipni:
    ii = ipni_issns(r["publication"].get("issn"))
    for i in ii[1:]:
      issns.union(ii[0], i)
  for r in register + wikidata:
    for i in r["issn"][1:]:
      issns.union(r["issn"][0], i)
    for t in r.get("issnTypes", []):
      if t.get("type") == "print" and norm_issn(t.get("value")):
        preferred[norm_issn(t["value"])] = True
  # reviewed ISSNs: the first is the journal's ID
  for r in list(review.values()) + list(doi_review.values()):
    ii = review_issns(r)
    for i in ii[1:]:
      issns.union(ii[0], i)
    if ii:
      preferred[ii[0]] = True

  def gid(issn):
    """The journal ID of an ISSN: the print ISSN of its group, else the smallest."""
    root = issns.find(issn)
    members = sorted(m for m in issns.p if issns.find(m) == root)
    prints = [m for m in members if m in preferred]
    return (prints or members)[0]

  gid_cache = {}

  def jid_of_issn(i):
    i = norm_issn(i)
    if not i:
      return ""
    if i not in gid_cache:
      gid_cache[i] = gid(i)
    return gid_cache[i]

  # 2. aliases: normalised title or abbreviation -> journal IDs, and display titles per ID
  alias = defaultdict(Counter)
  titles = defaultdict(Counter)      # ID -> title votes (weight by source)
  publisher = defaultdict(Counter)
  all_issns = defaultdict(set)

  def learn(title, issn, weight, display=True):
    j = jid_of_issn(issn)
    t = clean_container(title)
    if not j or not norm_title(t):
      return
    alias[norm_title(t)][j] += weight
    all_issns[j].add(norm_issn(issn))
    if display:
      titles[j][t] += weight

  for c in cr.values():
    if c.get("type") == "journal-article" and c.get("issn"):
      for i in c["issn"]:
        all_issns[jid_of_issn(i)].add(norm_issn(i))
      i0 = c["issn"][0]
      learn(c.get("container"), i0, 10)
      learn(c.get("short"), i0, 1, display=False)
      if c.get("publisher"):
        publisher[jid_of_issn(i0)][c["publisher"]] += 1
  for n in names.values():
    learn(n["referenceContainerTitle"], n["referenceIssn"], 3)
  for a in tb_articles:
    learn(a["journal"], a["issn"], 3)
  for r in ipni:
    pub = r["publication"]
    ii = ipni_issns(pub.get("issn"))
    if ii:
      learn(ipni_title(pub.get("title")), ii[0], 2)
      learn(pub.get("abbreviation"), ii[0], 2, display=False)
      learn(r["abbreviation"], ii[0], 2, display=False)
      learn(re.split(r"[\s,]+\d", r["abbreviation"])[0], ii[0], 2, display=False)
  for r in register:
    learn(r["title"], r["issn"][0], 2)
    learn(r["query"], r["issn"][0], 2, display=False)
    if r.get("publisher"):
      publisher[jid_of_issn(r["issn"][0])][r["publisher"]] += 1
  for r in wikidata:
    learn(r["title"], r["issn"][0], 2)
    for x in r["names"] + [r["query"]]:
      learn(x, r["issn"][0], 1, display=False)
  for g in garrulus:
    learn(g["journal"], g["issn_l"], 1)
    if g.get("publisher"):
      publisher[jid_of_issn(g["issn_l"])][g["publisher"]] += 0
  # NLM's PubMed journals: abbreviation or title -> ISSNs and title, looked up only for titles nothing else resolves
  nlm = {}
  for rec in read_nlm(os.path.join(R, "lists", "nlm_journals.txt.gz")):
    ii = [i for i in (norm_issn(rec.get("ISSN (Print)")), norm_issn(rec.get("ISSN (Online)"))) if i]
    if ii:
      for key in ("MedAbbr", "IsoAbbr", "JournalTitle"):
        k = norm_title(rec.get(key))
        if k and len(k) >= 3:
          nlm.setdefault(k, (ii, title_case(re.split(r"\s+:\s+", rec["JournalTitle"])[0])))
  # IPNI abbreviations of journals without ISSN: abbreviation -> full title
  ipni_full = {}
  for r in ipni:
    pub = r["publication"]
    if pub.get("title"):
      ipni_full[norm_title(r["abbreviation"])] = pub
      ipni_full[norm_title(pub.get("abbreviation"))] = pub

  # 3. entries
  entries = {}

  def entry(jid, **kw):
    e = entries.get(jid)
    if e is None:
      e = entries[jid] = {"journalID": jid, "type": kw.get("type", "journal"), "titles": Counter(), "issn": set(),
                          "isbn": set(), "publisher": Counter(), "species": 0, "publications": set(),
                          "plaziSpecies": 0, "how": Counter()}
    return e

  def resolve_title(raw, how, type_="journal", rescue=True, use_review=True):
    """A journal title from a citation or container: review, alias, IPNI abbreviation, else a new title entry."""
    t = clean_container(raw) if type_ != "monograph" else " ".join(raw.split()).strip(" .,;:")
    k = norm_title(t)
    if not k:
      return None
    rv = review.get(k) if use_review else None
    if rv and rv["type"] != "noissn":
      if rv["type"] == "drop":
        return None
      ii = review_issns(rv)
      if ii:
        # a title several journals share ("Conservation", "Ephemera"): the reviewer names the ISSN
        j = jid_of_issn(ii[0])
        all_issns[j] |= set(ii)
        return j, rv["title"] or t, how + "; reviewed"
      r = resolve_title(rv["title"] or t, how + "; reviewed", rv["type"] or type_, rescue, False)
      if r and r[0] == art_key(rv["title"] or t) and (k in alias or k in nlm or k in ipni_full):
        # the reviewed title is unknown to the registers, the spelling it replaces is not
        r = (resolve_title(t, how, rv["type"] or type_, rescue, False)[0], rv["title"] or t, how + "; reviewed")
      return r
    if type_ == "journal" and k in alias:
      return alias[k].most_common(1)[0][0], t, how
    if type_ == "journal" and k not in alias and k in nlm:
      ii, nt = nlm[k]
      known_ii = [i for i in ii if i in issns.p]
      j = jid_of_issn((known_ii or ii)[0])
      all_issns[j] |= set(ii)
      return j, nt, how + "; NLM"
    if type_ == "journal" and k in ipni_full:
      pub = ipni_full[k]
      ii = ipni_issns(pub.get("issn"))
      if ii:
        return jid_of_issn(ii[0]), ipni_title(pub["title"]), how + "; IPNI"
      t, how = ipni_title(pub["title"]), how + "; IPNI"
      k = norm_title(t)
      if k in alias:
        return alias[k].most_common(1)[0][0], t, how
    if type_ == "journal":
      hits = {j for full, j in full_titles.get(k[:1], []) if abbreviates(k, full)}
      if len(hits) == 1:
        return hits.pop(), t, how + "; abbreviation"
    if type_ == "journal" and rescue:
      # a known title ending a longer string ("... Buprestidae). Onychium"), or before a place ("Insecta Mundi,
      # Gainesville")
      words = t.split()
      for n in range(len(words) - 1, 0, -1):
        if not re.search(r"[.,;:)]$", words[-n - 1]):
          continue  # a title starts after punctuation: "... Buprestidae). Onychium", "Vlasenko & al., Phytotaxa"
        if words[-n - 1].endswith(",") and JOURNALISH.search(" ".join(words[:-n])):
          continue  # a section of the journal before the comma: "Journal of the Asiatic Society ..., Science"
        sub = " ".join(words[-n:]).strip(" .,;:")
        ks = norm_title(sub)
        if len(ks) >= 4 and ks != k and known(ks):
          return resolve_title(sub, how + "; end of string", type_, rescue=False)
      if ", " in t:
        pre = t.rsplit(", ", 1)[0]
        kp = norm_title(pre)
        if known(kp):
          return resolve_title(pre, how + "; place dropped", type_, rescue=False)
      if len(words) <= 7 and not AUTHORS.search(t):
        short_seen[k] += 1
    return art_key(t), t, how

  short_seen, standalone = Counter(), set()

  def known(k):
    return (k in alias or k in standalone or k in review or k in ipni_full or
            any(abbreviates(k, full) for full, _ in full_titles.get(k[:1], [])))
  # full titles of journals with ISSN, by first letter, for abbreviation matching
  full_titles = defaultdict(list)
  for k, js in alias.items():
    full_titles[k[:1]].append((k, js.most_common(1)[0][0]))

  known_titles = set(alias) | set(nlm) | set(ipni_full) | {k for k, r in review.items() if r["type"] == "journal"}
  species_rows = []
  extra_ids = {u["colID"] for u in union if u["colID"] and (u["origin"] != "COL" or not names[u["colID"]]["referenceCitation"])}
  coldp = coldp_extra(args.coldp_zip, extra_ids)

  # pass 1 collects the short journal titles citations name; pass 2 can then find them at the end of long strings
  for pass_no in (1, 2):
    if pass_no == 2:
      standalone = set(short_seen) | {norm_title(r["title"]) for r in review.values() if r["title"]}
    entries.clear()
    species_rows = []
    for u in union:
      n = names.get(u["colID"]) if u["origin"] == "COL" else None
      p = plazi_by_tr.get(u["plaziTreatment"]) if u["plaziTreatment"] else plazi_by_col.get(u["colID"])
      x = coldp.get(u["colID"], {})
      row = {"scientificName": u["name"], "authorship": u["authorship"], "origin": u["origin"],
             "taxGroup": u["taxGroup"], "colID": u["colID"],
             "colURL": CLB_URL % (RELEASE, u["colID"]) if u["colID"] else "",
             "plaziTreatmentID": p["firstTreatment"] if p else "",
             "plaziURL": TB_URL % p["firstTreatment"] if p else ""}
      if n:
        cls = {k: n[k] for k in ("kingdom", "phylum", "class", "order", "family")}
        cls_from = "COL"
      elif x:
        cls, cls_from = {k: x[k] for k in ("kingdom", "phylum", "class", "order", "family")}, "COL"
      else:
        t = tb_species.get(u["name"], {})
        cls, cls_from = {k: t.get(k, "") for k in ("kingdom", "phylum", "class", "order", "family")}, "TreatmentBank"
      row.update(cls, classificationFrom=cls_from)

      # publication: citation, DOI
      cit, cit_from, doi, validation = "", "", "", False
      if n:
        cit, cit_from, doi = n["referenceCitation"], "COL" if n["referenceCitation"] else "", norm_doi(n["referenceDoi"])
        if not cit and x.get("remarks"):
          m = re.search(r"validly published under the ICNP\.\s*(.+)$", x["remarks"])
          if m:
            cit, cit_from = m.group(1).strip(), "COL remarks (LPSN, effective publication)"
            ys = [int(y) for y in re.findall(r"\((\d{4})\)", cit)] or [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", cit)]
            if ys and ys[0] < Y:
              validation = True
              cit_from = f"COL remarks (LPSN, effective publication before {Y}, validly published in an IJSEM validation list)"
        if not doi and cit:
          mdoi = re.search(r"\b(10\.\d{4,9}/[^\s,;]+)", cit)
          if mdoi and norm_doi(mdoi.group(1).rstrip(".")) in cr:
            doi = norm_doi(mdoi.group(1).rstrip("."))
            cit_from += "; DOI from citation"
      tb_dois = [norm_doi(d) for d in (p["articleDois"].split(";") if p else []) if norm_doi(d)]
      tb_doi = tb_dois[0] if tb_dois else ""
      if not doi and tb_doi and (not cit or u["origin"] != "COL"):
        doi = tb_doi
      elif not doi and tb_doi and cit and tb_doi in cr:
        words = norm_title(cr[tb_doi].get("title")).split()[:6]
        if len(words) >= 3 and " ".join(words) in norm_title(cit):
          doi, cit_from = tb_doi, cit_from + "; DOI from TreatmentBank"
      c = cr.get(doi) if doi else None
      if not cit and c and c.get("title"):
        cit, cit_from = fmt_crossref(c), "Crossref"
      if not cit and p:
        j = (p["journals"] or "").split(";")[0]
        cit = f"{u['authorship']} ({Y}). {j}." if j else ""
        cit_from = "TreatmentBank (authority and journal only)" if cit else ""
        if doi:
          cit += f" https://doi.org/{doi}"
      cit = " ".join(unhtml(cit).split())
      row.update(citation=cit, citationFrom=cit_from, doi=doi)

      # journal
      res, pubkey, isbn = None, pub_key(doi, cit), ""
      dov = next((r for pre, r in sorted(doi_review.items()) if doi.startswith(pre)), None) if doi else None
      if validation:
        res = (jid_of_issn(IJSEM), "International Journal of Systematic and Evolutionary Microbiology",
               "LPSN validation list", "journal")
        pubkey = "validation list:" + pubkey
      elif dov:
        res = (jid_of_issn(review_issns(dov)[0]), dov["title"], "DOI prefix; reviewed", dov["type"] or "journal")
      elif c and c.get("type") in MONO_TYPES:
        book = c.get("container") if c.get("type") not in ("book", "monograph", "edited-book", "reference-book") else c.get("title")
        book = book or c.get("title")
        isbn = sorted(c.get("isbn") or [""])[0]
        jid = ("ISBN " + isbn) if isbn else art_key(book)
        res = (jid, book, "Crossref", "monograph")
      elif c and c.get("issn"):
        res = (jid_of_issn(c["issn"][0]), c.get("container"), "Crossref", "journal")
      elif n and (n["referenceIssn"] or n["referenceContainerTitle"]):
        if norm_issn(n["referenceIssn"]):
          res = (jid_of_issn(n["referenceIssn"]), clean_container(n["referenceContainerTitle"]), "COL container", "journal")
        elif not ("[Untitled" in cit or TITLE_MARKS.search(n["referenceContainerTitle"]) or
                  PUBLISHER.search(n["referenceContainerTitle"])):
          r = resolve_title(n["referenceContainerTitle"], "COL container")
          res = r and (*r, "journal")
      if res is None and doi and doi in tb_by_doi and (tb_by_doi[doi]["journal"] or tb_by_doi[doi]["issn"]):
        a = tb_by_doi[doi]
        if norm_issn(a["issn"]):
          res = (jid_of_issn(a["issn"]), a["journal"], "TreatmentBank", "journal")
        else:
          r = resolve_title(a["journal"], "TreatmentBank")
          res = r and (*r, "journal")
      misb = re.search(r"\bISBN[:\s]*((?:97[89][-\s]?)?(?:\d[-\s]?){9}[\dX])\b", cit or "")
      if res is None and misb:
        t, how, ctype = citation_journal(cit, known_titles)
        isbn = re.sub(r"[-\s]", "", misb.group(1))
        res = (("ISBN " + isbn), t or cit[:80], "citation ISBN", "monograph")
      if res is None and cit:
        t, how, ctype = citation_journal(cit, known_titles)
        if t:
          r = resolve_title(t, how, ctype or "journal")
          res = r and (*r, review.get(norm_title(clean_container(t)), {}).get("type") or ctype or "journal")
      if res is None and p and p["journals"]:
        r = resolve_title(p["journals"].split(";")[0], "TreatmentBank")
        res = r and (*r, "journal")
      if res:
        jid, title, how, type_ = res
        rt = review_type.get(norm_title(title)) or review_type.get(norm_title(clean_container(title)))
        if type_ == "journal" and rt in ("series", "monograph"):
          type_ = rt
        e = entry(jid, type=type_)
        if type_ in ("series", "monograph"):
          e["type"] = type_
        if not jid.startswith(("X-", "ISBN")):
          e["issn"] |= all_issns.get(jid, set()) | {jid}
        if isbn:
          e["isbn"] |= set((c or {}).get("isbn") or [isbn])
        if title:
          e["titles"][clean_container(title) if type_ != "monograph" else " ".join(title.split()).strip(" .,;:")] += 1
        if c and c.get("publisher"):
          e["publisher"][c["publisher"]] += 1
        e["species"] += 1
        e["plaziSpecies"] += 1 if row["plaziTreatmentID"] else 0
        e["publications"].add(pubkey)
        e["how"][how.split(";")[0]] += 1
        row.update(journalID=jid)
      else:
        row.update(journalID="")
      species_rows.append(row)

  # display title: Crossref's container title where the ID has one, else the most used
  tb_issns = {norm_issn(a["issn"]) for a in tb_articles if norm_issn(a["issn"])}
  tb_titles = {norm_title(a["journal"]) for a in tb_articles if a["journal"]}
  review_titles = {r["title"] for r in review.values() if r["title"]}
  jrows = []
  for jid, e in entries.items():
    votes = titles.get(jid) or e["titles"]
    title = sorted(votes.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if votes else ""
    if jid.startswith("X-") and e["titles"]:
      title = sorted(e["titles"].items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    # a reviewed title wins: it spells out an abbreviation or tells apart journals of the same name
    reviewed = Counter()
    for t, nv in list(e["titles"].items()) + [(title, 0)]:
      rv = review.get(norm_title(t))
      if rv and rv["title"] and rv["type"] != "drop":
        reviewed[rv["title"]] += nv + 1
      elif t in review_titles:
        reviewed[t] += nv + 1
    if reviewed:
      title = sorted(reviewed.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    pubs = publisher.get(jid) or e["publisher"]
    processed = bool(e["issn"] & tb_issns) or norm_title(title) in tb_titles
    others = sorted({t for t in e["titles"] if norm_title(t) != norm_title(title)}, key=str.lower)
    jrows.append({"journalID": jid, "title": title, "type": e["type"], "issn": ";".join(sorted(e["issn"])),
                  "isbn": ";".join(sorted(e["isbn"])),
                  "publisher": sorted(pubs.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if pubs else "",
                  "species": e["species"], "publications": len(e["publications"]), "plaziSpecies": e["plaziSpecies"],
                  "treatmentBankJournal": "yes" if processed else "",
                  "identifiedBy": ";".join(h for h, _ in e["how"].most_common()),
                  "otherTitles": " | ".join(others[:8])})
  # one journal under two ISSN groups (a predecessor's ISSN, an unlinked online ISSN) shows the same title: merge
  # into the group with more species
  by_title = defaultdict(list)
  for r in jrows:
    if r["type"] == "journal":
      by_title[norm_title(r["title"])].append(r)
  merged = {}
  for group in by_title.values():
    if len(group) > 1 and any(r["issn"] for r in group):
      group.sort(key=lambda r: (not r["issn"], -r["species"], r["journalID"]))
      keep = group[0]
      for r in group[1:]:
        merged[r["journalID"]] = keep["journalID"]
        keep["issn"] = ";".join(sorted((set(keep["issn"].split(";")) | set(r["issn"].split(";"))) - {""}))
        for k in ("species", "plaziSpecies"):
          keep[k] += r[k]
        keep["publications"] = len(entries[keep["journalID"]]["publications"] | entries[r["journalID"]]["publications"])
        entries[keep["journalID"]]["publications"] |= entries[r["journalID"]]["publications"]
        keep["treatmentBankJournal"] = keep["treatmentBankJournal"] or r["treatmentBankJournal"]
        print(f"merged {r['journalID']} into {keep['journalID']}: {keep['title']}", file=sys.stderr)
  jrows = [r for r in jrows if r["journalID"] not in merged]
  for r in species_rows:
    r["journalID"] = merged.get(r["journalID"], r["journalID"])
  sortkey = lambda t: re.sub(r"^(the|la|le|les|der|die|das)\s+", "", t.lower()).strip("«“\"' ")
  jrows.sort(key=lambda r: (sortkey(r["title"]), r["journalID"]))
  species_rows.sort(key=lambda r: (r["scientificName"].lower(), r["authorship"], r["colID"], r["plaziTreatmentID"]))

  os.makedirs(args.out, exist_ok=True)
  scols = ["scientificName", "authorship", "origin", "taxGroup", "kingdom", "phylum", "class", "order", "family",
           "classificationFrom", "colID", "colURL", "plaziTreatmentID", "plaziURL", "citation", "citationFrom", "doi",
           "journalID"]
  jcols = ["journalID", "title", "type", "issn", "isbn", "publisher", "species", "publications", "plaziSpecies",
           "treatmentBankJournal", "identifiedBy", "otherTitles"]
  for path, cols, rows in ((os.path.join(args.out, f"species_{Y}.tsv"), scols, species_rows),
                           (os.path.join(args.out, f"journals_{Y}.tsv"), jcols, jrows)):
    with open(path, "w", encoding="utf-8", newline="") as f:
      f.write("\t".join(cols) + "\n")
      for r in rows:
        f.write("\t".join(" ".join(str(r.get(k, "")).split()) for k in cols) + "\n")

  summary = {"species": len(species_rows),
             "species_with_citation": sum(1 for r in species_rows if r["citation"]),
             "species_with_doi": sum(1 for r in species_rows if r["doi"]),
             "species_with_journal": sum(1 for r in species_rows if r["journalID"]),
             "citation_from": dict(Counter(r["citationFrom"] or "none" for r in species_rows).most_common()),
             "entries": len(jrows), "entries_by_type": dict(Counter(r["type"] for r in jrows).most_common()),
             "journals_with_issn": sum(1 for r in jrows if r["type"] == "journal" and r["issn"]),
             "journals_without_issn": sum(1 for r in jrows if r["type"] == "journal" and not r["issn"]),
             "series_with_issn": sum(1 for r in jrows if r["type"] == "series" and r["issn"])}
  with open(os.path.join(args.out, "lists_summary.json"), "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=1)
    f.write("\n")
  print(json.dumps(summary, indent=1))


if __name__ == "__main__":
  main()
