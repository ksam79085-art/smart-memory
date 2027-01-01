"""Encrypted version metadata, scoped recall and project operations."""
import json
import re
import time
import uuid
import unicodedata

from collections import OrderedDict
from threading import Lock
from heapq import nsmallest
from difflib import SequenceMatcher
from hashlib import sha256
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field

ID = Annotated[str, Field(pattern=r"^[a-f0-9]{8}$")]
Short = Annotated[str, Field(max_length=240)]
Kind = Literal["fact","rule","assumption","decision","mistake","checkpoint","goal","task","person","document","project"]
class Details(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    key: Annotated[str, Field(max_length=96)] = ""
    source: Short = "user"
    reason: Short = ""
    fix: Short = ""
    next_step: Short = ""
    state: Literal["open","blocked","done"] = "open"
    progress: Annotated[int,Field(ge=0,le=100)] = 0
    due: int | None = Field(default=None,ge=1,le=253402300799)
    expires: int | None = Field(default=None,ge=1,le=253402300799)
    aliases: list[Short] = Field(default_factory=list,max_length=8)
    links: list[ID] = Field(default_factory=list,max_length=10)

def norm(s):
    return " ".join(unicodedata.normalize("NFKC",s).casefold().split())

ASCII_WORDS = re.compile("[a-z0-9]+")

# Search normalization is deliberately separate from key/identity normalization.
# Preserve vowel signs, virama and nukta; remove optional Indic join controls.
def search_norm(s):
    return norm(s).replace("\u200c", "").replace("\u200d", "")


STOPWORDS = frozenset((
    "the is my a what mera meri hai का की है kya क्या me in "
    "mera mere meri meraa mujhe mujko bata batao please mereko ka ki ke ko se "
    "मेरा मेरी मेरे मुझे मुझको बताओ बताइए के को से हैं और and of"
).split())


def terms(s):
    if not s:
        return set()
    if s.isascii():
        words = ASCII_WORDS.findall(s.lower())
    else:
        words = "".join(c if c.isalnum() or unicodedata.category(c).startswith("M")
                        else " " for c in search_norm(s)).split()
    return set(words) - STOPWORDS


# Hand-curated whole-word equivalents. No dependency, model, network, stem
# guessing or automatic translation. Keep ambiguous terms conservative (see aam).
GROUPS = tuple(frozenset(search_norm(words).split()) for words in (
    "colour color colours colors rang रंग रंगों",
    "mistake mistakes error errors गलती गलतियां गलतियाँ galti galtiyan bug",
    "deadline due tareekh tarikh तारीख तारीख़ अंतिमतिथि",
    "project projects परियोजना परियोजनाएं pariyojana प्रोजेक्ट",
    "task tasks काम kaam कार्य karya todo टास्क",
    "cost budget कीमत क़ीमत price बजट kharcha kharch lagat खर्च लागत",
    "goal goals target लक्ष्य lakshya laksh",
    "decision फैसले फैसला फ़ैसला निर्णय faisla nirnay",
    "fix solution समाधान samadhan",
    "blocked blocker रुका बाधा ruka badha",
    "meeting बैठक baithak मीटिंग",
    "preference preferences पसंद पसन्द pasand favorite favourite favorites favourites preferred पसंदीदा पसन्दीदा pasandida pasandeeda pasandidah प्रिय priya priy",
    "fruit fruits फल फलों phal phalon fal falon",
    "mango mangoes आम aam",
    "apple apples सेब seb",
    "banana bananas केला केले kela kele",
    "guava अमरूद amrood amrud",
    "orange oranges संतरा संतरे santra santre",
    "vegetable vegetables सब्जी सब्ज़ी सब्जियां sabzi sabji",
    "next अगला agla",
    "checkpoint प्रगति progress pragati",
    "blue नीला नीले neela nila", "green हरा हरे hara",
    "red लाल laal lal", "yellow पीला पीले peela pila",
    "white सफेद सफ़ेद safed", "black काला काले kaala kala",
    "name नाम naam", "city शहर shahar shehar",
    "address पता pata", "country देश desh",
    "food खाना khana भोजन bhojan",
    "drink पेय pey", "water पानी paani pani",
    "language भाषा bhasha bhaasha", "english अंग्रेजी अंग्रेज़ी angrezi angreji",
    "hindi हिन्दी हिंदी",
    "workplace कार्यस्थल karyasthal",
    "school विद्यालय vidyalaya", "book books किताब किताबें kitaab kitab",
    "document documents दस्तावेज दस्तावेज़ dastavez",
    "person व्यक्ति vyakti", "friend दोस्त dost", "family परिवार parivar pariwaar",
    "phone फ़ोन फोन fon", "email ईमेल eemel",
    "birthdate जन्मतिथि janmatithi", "birthday जन्मदिन janmdin",
    "travel यात्रा yatra yaatra", "location स्थान sthan sthaan",
    "today आज aaj",
))
# "Aam" means both mango and common. Require fruit context for aam.
# "Kal" can mean either tomorrow or yesterday; do not translate it.
SYNONYMS = {word: group for group in GROUPS for word in group}
FRUIT_WORDS = SYNONYMS["fruit"]
AMBIGUOUS_MANGO = frozenset(("आम", "aam"))

# Deterministic reading of Devanagari words, retaining long vowels and
# distinct aspirated consonants. The common Hindi final-schwa omission is
# supported; irregular roman spellings are handled by the curated aliases.
CONSONANTS = dict(zip(
    "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
    "k kh g gh ng ch chh j jh ny t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l".split()))
NUKTA = {"क":"q","ख":"kh","ग":"gh","ज":"z","ड":"r","ढ":"rh","फ":"f","य":"y"}
INDEPENDENT_VOWELS = dict(zip("अआइईउऊऋएऐओऔ", "a aa i ii u uu ri e ai o au".split()))
VOWEL_SIGNS = dict(zip("ािीुूृेैोौ", "aa i ii u uu ri e ai o au".split()))
OTHER_SIGNS = {"ं":"n", "ँ":"n", "ः":"h"}


def transliterate(word):
    # Do not invent spellings for mixed-script words, emoji, numbers or
    # unsupported characters; they remain available via direct matching.
    if not word or not all("\u0900" <= c <= "\u097f" for c in word):
        return None
    pieces = []
    i = 0
    while i < len(word):
        c = word[i]
        i += 1
        if c in CONSONANTS:
            consonant = CONSONANTS[c]
            if i < len(word) and word[i] == "़":
                consonant = NUKTA.get(c, consonant)
                i += 1
            if i < len(word) and word[i] in VOWEL_SIGNS:
                vowel = VOWEL_SIGNS[word[i]]
                i += 1
            elif i < len(word) and word[i] == "्":
                vowel = ""
                i += 1
            else:
                vowel = "a" if i < len(word) or not pieces else ""
            pieces.append(consonant + vowel)
        elif c in INDEPENDENT_VOWELS:
            pieces.append(INDEPENDENT_VOWELS[c])
        elif c in OTHER_SIGNS:
            pieces.append(OTHER_SIGNS[c])
        else:
            return None
    result = "".join(pieces)
    return result if len(result) >= 3 else None


def roman(word):
    if word.isascii() and word.isalpha():
        return word
    return transliterate(word)


def compile_queries(queries):
    return [(search_norm(query), terms(query)) for query in queries]


def synonym_matches(token, query_words, words):
    group = SYNONYMS.get(token)
    if not group:
        return set()
    # Never translate "aam aadmi" (ordinary person) into a mango memory.
    if token in AMBIGUOUS_MANGO and not query_words & FRUIT_WORDS:
        return set()
    found = group & words
    if not words & FRUIT_WORDS:
        found -= AMBIGUOUS_MANGO
    return found


def rank(queries, record):
    fields = {k: record[k] for k in ("key","text","type","reason","fix","next_step")}
    fields["aliases"] = " ".join(record["aliases"])
    index = {k:terms(v) for k,v in fields.items() if v}
    words = set().union(*index.values())
    roman_words = {}
    for word in words:
        form = roman(word)
        if form and len(form) >= 3:
            roman_words.setdefault(form, set()).add(word)
    exact_fields = {}
    for field, value in [("text", record["text"]), ("key", record["key"]),
                         *(("aliases", alias) for alias in record["aliases"])]:
        exact_fields.setdefault(search_norm(value), set()).add(field)
    best = (0, [], [])
    for query, tokens in queries:
        # Exact text/key/alias beats expanded or tokenized matches, even if
        # an exact value consists only of a stopword.
        if query and query in exact_fields:
            return 1, sorted(exact_fields[query]), ["exact"]
        if not tokens:
            continue
        kinds, hits, total = set(), set(), 0
        for token in sorted(tokens):
            matches = {token} & words
            kind, weight = "direct", 1
            if not matches:
                matches = synonym_matches(token, tokens, words)
                kind, weight = "synonym", .85
            if not matches:
                form = roman(token)
                # Only script-crossing transliteration, not Hindi-Hindi
                # homophone merging, and not bare ambiguous fruit words.
                if (form and len(form) >= 3 and token not in AMBIGUOUS_MANGO
                        and token not in {"कल", "kal"}):
                    matches = {w for w in roman_words.get(form, ())
                               if token.isascii() != w.isascii()
                               and w not in AMBIGUOUS_MANGO and w not in {"कल", "kal"}}
                kind, weight = "transliteration", .8
            if (not matches and token not in SYNONYMS and token.isascii()
                    and len(tokens) <= 12 and 5 <= len(token) <= 32 and token.isalpha()):
                # Retain bounded spelling recovery for unknown Latin words.
                # Do not fuzzy-match known concepts, amounts or identifiers.
                matches = {w for w in words if w.isascii() and w.isalpha()
                           and 5 <= len(w) <= 34 and w[:1] == token[:1]
                           and abs(len(w)-len(token)) <= 2
                           and SequenceMatcher(None, token, w).ratio() >= .84}
                kind, weight = "spelling", .6
            if not matches:
                # Require every significant query term, not just "favorite"
                # or "fruit". Related queries remain independent alternatives.
                total = 0
                break
            kinds.add(kind)
            hits.update(k for k, values in index.items() if matches & values)
            total += weight
        value = total / len(tokens)
        if value > best[0]:
            best = value, sorted(hits), sorted(kinds)
    return best


def score(query, r):
    return rank(compile_queries([query]), r)[0]


def field_changes(new, old):
    return [k for k in ("text","type",*Details.model_fields) if new.get(k) != old.get(k)]


def snapshot(rows):
    # Detect page drift without exposing the contents of any record.
    return sha256(json.dumps([(r["id"],r["version"]) for r in rows]).encode()).hexdigest()


def now():
    return int(time.time())

def decode_metadata(m, raw):
    return (json.loads(m.crypto.decrypt(raw[4:])) if raw.startswith("sb3:")
            else Details(source=raw[:240]).model_dump())


def original_source(m, row, meta, cache):
    """Recover a legacy chain's recorded origin without rewriting old rows.

    Use only this namespace, and only a per-request cache. An orphan or cycle
    has no verified origin; never substitute a fabricated original label.
    """
    seen = set()
    while True:
        i = row["id"]
        if i in cache:
            label = cache[i]
            break
        if i in seen:
            label = None
            break
        seen.add(i)
        if "original_source" in meta:
            label = meta["original_source"]
            break
        if not row["prev_id"]:
            label = meta["source"]
            break
        row = m._conn.execute(
            "SELECT id,ns,prev_id,source FROM memories WHERE id=? AND ns=?",
            (row["prev_id"], row["ns"])).fetchone()
        if row is None:
            label = None
            break
        meta = decode_metadata(m, row["source"])
    cache.update(dict.fromkeys(seen, label))
    return label


def unpack(m, row, origins=None):
    meta = decode_metadata(m, row["source"])
    if "original_source" not in meta:
        recorded = meta["source"]
        origin = original_source(m, row, meta, {} if origins is None else origins)
        # Old updates overloaded source. Preserve that historical label rather
        # than pretending we know who supplied an indistinguishable correction.
        meta["original_source"] = origin
        meta["correction_source"] = None
        if row["prev_id"]:
            meta["legacy_source"] = recorded
            if origin is not None and recorded != origin and not meta.get("restored_from"):
                meta["correction_source"] = recorded
        if origin is not None:
            meta["source"] = origin
    return {**meta, "id":row["id"], "text":m.crypto.decrypt(row["content"]), "type":row["type"],
            "prev_id":row["prev_id"], "version":row["version"], "ts":row["ts"], "status":row["status"]}


class Search:
    """Cache only the best IDs, ranking metadata and counts. Never cache user text."""
    def __init__(self):
        self.lock = Lock()
        self.cache = OrderedDict()

    def invalidate(self, owner):
        with self.lock:
            for key in list(self.cache):
                if key[0] == owner:
                    del self.cache[key]

    def run(self, m, ns, queries, kind, top_k):
        sql = "SELECT * FROM memories WHERE ns=? AND status='active'"
        args = [ns]
        if kind:
            sql += " AND type=?"
            args.append(kind)
        # One read transaction. Include the encrypted columns so external changes
        # invalidate even when IDs and timestamps are unchanged.
        rows = m._conn.execute(sql + " ORDER BY ts DESC,rowid DESC", args).fetchall()
        stamp = now()
        origins = {}
        key = None
        if len(rows) >= 16:
            digest = sha256()
            for row in rows:
                digest.update(repr(tuple(row)).encode())
            request = json.dumps([ns, queries, kind, digest.hexdigest()])
            key = (m.db_path, m.crypto.blind_token("search", request, 64))
            with self.lock:
                cached = self.cache.get(key)
                if cached and cached[0] <= stamp < cached[1]:
                    self.cache.move_to_end(key)
                else:
                    cached = None
            if cached:
                _, _, count, selected = cached
                raw_by_id = {row["id"]:row for row in rows}
                result = [dict(unpack(m, raw_by_id[mid], origins), **info)
                          for mid, info in selected[:top_k]]
                return self.response(result, count)

        deadline = stamp + 60
        compiled = compile_queries(queries)
        count = 0
        def matches():
            nonlocal deadline, count
            for row in rows:
                record = unpack(m, row, origins)
                expires = record["expires"]
                if expires:
                    if expires <= stamp:
                        continue
                    deadline = min(deadline, expires)
                value, fields, methods = rank(compiled, record)
                if value:
                    count += 1
                    yield record, dict(match=round(value,3), matched_fields=fields,
                                       match_methods=methods)
        # Stable order for ties, matching the previous newest-first full sort.
        hits = nsmallest(10, matches(), key=lambda h: (
            "exact" not in h[1]["match_methods"], -h[1]["match"]))
        if key:
            with self.lock:
                self.cache[key] = stamp, deadline, count, [(r["id"], info) for r, info in hits]
                self.cache.move_to_end(key)
                if len(self.cache) > 128:
                    self.cache.popitem(last=False)
        return self.response([dict(r, **info) for r, info in hits[:top_k]], count)

    @staticmethod
    def response(rows, count):
        return {"memories":rows, "total_matches":count, "ranking":"Exact first; all significant terms required, weighted lexical matches (not probability)"}


class Book:
    def __init__(self,m,ns):
        self.m,self.db,self.ns=m,m._conn,ns
        self.rows={}
        origins = {}
        for row in self.db.execute("SELECT * FROM memories WHERE ns=? ORDER BY ts DESC,rowid DESC",(ns,)):
            r = unpack(m, row, origins)
            self.rows[r["id"]]=r
        self.roots={}
        for i in self.rows:
            path=[]
            while i and i not in self.roots:
                if i in path or i not in self.rows: raise ValueError("Invalid version chain")
                path.append(i)
                i=self.rows[i]["prev_id"]
            root=self.roots[i] if i else path[-1]
            self.roots.update(dict.fromkeys(path,root))
        self.active=[r for r in self.rows.values() if r["status"]=="active"]
        self.live=[r for r in self.active if not r["expires"] or r["expires"]>now()]
        self.live_ids={r["id"] for r in self.live}

    def history(self,i):
        return [r for r in self.rows.values() if self.roots[r["id"]]==self.roots.get(i)]

    def timeline(self, i):
        chain = self.history(i)
        return [dict(r, changed_fields=field_changes(r, self.rows[r["prev_id"]])
                     if r["prev_id"] else [], expired=bool(r["expires"] and r["expires"] <= now()))
                for r in chain]

    def check(self,key,text):
        matches=[r for r in self.active if norm(key) and norm(r["key"])==norm(key)]
        return {"verdict":"unknown" if not matches else
                "expired" if matches[0] not in self.live else
                "unconfirmed" if matches[0]["type"]=="assumption" else
                "matches_saved" if norm(matches[0]["text"])==norm(text) else "differs",
                "evidence":[r for r in matches if r in self.live],
                "matches_older_version":any(
                    norm(x["key"]) == norm(key) and norm(x["text"]) == norm(text)
                    and x["status"] == "superseded" and (not x["expires"] or x["expires"] > now())
                    for r in matches if r in self.live for x in self.history(r["id"])),
                "basis":"Saved values only. An assumption is not a confirmed fact."}

    def save(self,text,kind,d,old=None,restored=None,correction_source=None):
        text=text.strip()
        if not text: raise ValueError("Empty memory")
        if kind in ("decision","mistake") and not (d.reason if kind=="decision" else d.fix):
            raise ValueError("Supply reason for decision or fix for mistake")
        if d.expires and d.expires<=now(): raise ValueError("Set a future expiry")
        if kind in ("task","goal"):
            if d.state=="done" or d.progress==100: d.state,d.progress="done",100
        d.aliases = list({norm(a): a for a in d.aliases if norm(a)}.values())
        links=[]
        visible={self.roots[r["id"]] for r in self.live}
        for i in d.links:
            root=self.roots.get(i)
            if root not in visible or (old and self.roots[old["id"]]==root):
                raise ValueError("Invalid link in this space")
            if root not in links: links.append(root)
        d.links=links
        if old and not restored and old["text"] == text and old["type"] == kind and all(
                old[k] == v for k, v in d.model_dump().items()) and (
                correction_source is None or correction_source == old.get("correction_source")):
            return {"result":"unchanged", "id":old["id"], "version":old["version"], "written":False,
                    "original_source":old["original_source"], "correction_source":old["correction_source"]}
        for r in self.active:
            if old and r["id"]==old["id"]: continue
            if (norm(d.key) and norm(r["key"])==norm(d.key)) or (not d.key and not r["key"] and kind==r["type"] and norm(text)==norm(r["text"])):
                if not old and norm(text)==norm(r["text"]) and kind==r["type"] and all(r[k]==v for k,v in d.model_dump().items()):
                    return {"id":r["id"],"result":"already_saved" if r["id"] in self.live_ids else "expired"}
                return {"result":"conflict","existing_id":r["id"],"written":False,
                        "existing_version":r["version"], "different_fields":field_changes(
                            dict(d.model_dump(),text=text,type=kind), r)}
        mid=uuid.uuid4().hex[:8]
        ts=time.time_ns()//1000000
        meta=d.model_dump()
        # Keep the first source label throughout the chain. Update-provided
        # details.source is the label for this version's correction, never an
        # override of the original. Both labels stay in encrypted metadata.
        meta["original_source"] = old["original_source"] if old else d.source
        meta["source"] = meta["original_source"]
        meta["correction_source"] = (
            "user restore" if restored else
            (correction_source or ("user correction" if old["text"] != text else "user update"))
            if old else None)
        if restored: meta["restored_from"]=restored
        version=1
        if old:
            changed=self.db.execute("UPDATE memories SET status='superseded', updated_ts=? WHERE ns=? AND id=? AND status='active'",(ts,self.ns,old["id"]))
            if changed.rowcount!=1: raise ValueError("Stale version")
            self.m._remove_index(old["id"])
            version=old["version"]+1
        self.db.execute("""INSERT INTO memories (id,ns,type,content,version,prev_id,status,source,ts,updated_ts)
                         VALUES(?,?,?,?,?,?,'active',?,?,?)""",
                        (mid,self.ns,kind,self.m.crypto.encrypt(text),version,old["id"] if old else None,
                        "sb3:"+self.m.crypto.encrypt(json.dumps(meta,ensure_ascii=False)),ts,ts))
        if kind=="fact": self.m._index_fact(mid,self.ns,text)
        result = {"id":mid, "version":version, "result":"saved", "written":True,
                  "original_source":meta["original_source"], "correction_source":meta["correction_source"]}
        if old:
            result.update(previous_id=old["id"], changed_fields=field_changes(
                dict(meta,text=text,type=kind), old))
        if restored:
            result["restored_from"] = restored
        if kind in ("fact","assumption","decision","rule"):
            from .insights import conflicts
            candidate = dict(meta, id=mid, type=kind, text=text)
            checks = conflicts([candidate, *(r for r in self.live if not old or r["id"]!=old["id"])], focus_id=mid)
            alerts = [issue for issue in checks["items"] if mid in issue["ids"]]
            if alerts:
                result["possible_conflicts"] = alerts
                result["review_required"] = True
        return result

    def restore_preview(self, i, previous):
        current = self.rows.get(i)
        if not current or current["status"] != "active":
            raise ValueError("Active memory not found")
        if previous == i or self.roots.get(previous) != self.roots[i]:
            raise ValueError("Expected an older version of this memory")
        prior = self.rows[previous]
        return {"preview":True,"current_id":i,"previous_id":previous,
                "changed_fields":field_changes(current, prior), "written":False,
                "expired":bool(prior["expires"] and prior["expires"] <= now()),
                "next_version":current["version"]+1}

    def change(self,i,text,details,kind=None,restore=None):
        current=self.rows.get(i)
        if not current or current["status"]!="active": raise ValueError("Active memory not found")
        base=current
        if restore:
            if restore==i or self.roots.get(restore)!=self.roots[i]: raise ValueError("Expected an older version of this memory")
            base=self.rows[restore]
        meta={k:base[k] for k in Details.model_fields}
        if details: meta.update(details.model_dump(exclude_unset=True, exclude={"source"}))
        meta["source"] = current["source"]
        correction_source = (details.source if details and "source" in details.model_fields_set
                             and details.source else None)
        if details and base["state"] == "done" and (kind or base["type"]) in ("task","goal"):
            if "state" in details.model_fields_set and details.state != "done" and "progress" not in details.model_fields_set:
                meta["progress"] = 0
            if "progress" in details.model_fields_set and details.progress < 100 and "state" not in details.model_fields_set:
                meta["state"] = "open"
        return self.save(base["text"] if text is None else text,kind or base["type"],
                         Details(**meta),current,restore,correction_source)

    def forget(self,i,preview=False,expected_current_id=None):
        ids=[r["id"] for r in self.history(i)]
        if not ids: return {"deleted":False}
        ids = set(ids)
        current = next(r["id"] for r in self.history(i) if r["status"]=="active")
        if expected_current_id is not None and current != expected_current_id:
            raise ValueError("Memory changed. Review the chain again")
        affected = sum(bool(set(r["links"]).intersection(ids)) for r in self.rows.values() if r["id"] not in ids)
        if preview:
            return {"preview":True, "current_id":current, "versions":len(ids),
                    "linked_versions_affected":affected, "reversible":False}
        for r in self.rows.values():
            if r["id"] not in ids and set(r["links"]).intersection(ids):
                # Modify only links. Preserve all stored metadata, including
                # old source labels and the new immutable provenance fields.
                raw = self.db.execute("SELECT source FROM memories WHERE ns=? AND id=?",
                                      (self.ns,r["id"])).fetchone()["source"]
                meta=decode_metadata(self.m, raw)
                meta["links"]=[x for x in meta["links"] if x not in ids]
                self.db.execute("UPDATE memories SET source=? WHERE ns=? AND id=?",
                    ("sb3:"+self.m.crypto.encrypt(json.dumps(meta)),self.ns,r["id"]))
        fts=self.db.execute("SELECT 1 FROM sqlite_master WHERE name='memories_fts'").fetchone()
        for x in ids:
            if fts: self.db.execute("DELETE FROM memories_fts WHERE id=?",(x,))
            self.db.execute("DELETE FROM memories WHERE id=? AND ns=?",(x,self.ns))
            for table in (["memories","memories_fts"] if fts else ["memories"]):
                if self.db.execute(f"SELECT 1 FROM {table} WHERE id=?",(x,)).fetchone():
                    raise ValueError("Deletion verification failed")
        return {"deleted":True,"links_cleaned_in_versions":affected,"versions_removed":len(ids),"verified":"live rows and searchable index only"}

    def overview(self):
        from .insights import brief, linked_context_review
        review_ids, linked_review = linked_context_review(self)
        def group(t):
            return [r for r in self.live if r["type"]==t]
        tasks=sorted([r for r in group("task")+group("goal") if r["state"]!="done"],
                     key=lambda r:(r["due"] or float("inf"),-r["ts"]))
        all_tasks = group("task") + group("goal")
        ready = next((r for r in tasks if r["state"] == "open" and r["id"] not in review_ids), None)
        summary = {"total":len(all_tasks), "completed":len(all_tasks)-len(tasks),
                   "blocked":sum(r["state"]=="blocked" for r in tasks),
                   "overdue":sum(bool(r["due"] and r["due"] < now()) for r in tasks),
                   "ready_id":ready["id"] if ready else None, "review_required":len(review_ids)}
        result = {"task_summary":summary, "project":group("project")[:1],"latest_checkpoint":group("checkpoint")[:1],
                "next_step":next((r["next_step"] for r in group("checkpoint")[:1] if r["next_step"]),ready["text"] if ready else None),
                "decisions":group("decision")[:4],"mistakes_and_fixes":group("mistake")[:4],
                "pending":[dict(r,overdue=bool(r["due"] and r["due"]<now()),
                                **({"review_required":True} if r["id"] in review_ids else {})) for r in tasks[:10]],
                "linked_context_review":linked_review,
                "pending_count":len(tasks),"assumptions":group("assumption")[:4],
                "expired_review":[r["id"] for r in self.active if r["id"] not in self.live_ids]}

        result["dashboard"] = brief(self,result,review_ids)
        if result["dashboard"]["focus"]:
            result["next_step"] = result["dashboard"]["focus"]["action"]
        return result

    def graph(self, i, depth=1):
        nodes = {self.roots[r["id"]]:r for r in self.live}
        focus = self.roots.get(i)
        if focus not in nodes:
            raise ValueError("Missing or expired node")
        edges = [(k,j) for k,r in nodes.items() for j in r["links"] if j in nodes]
        distances = {focus:0}
        truncated = False
        for level in range(1, depth+1):
            frontier = {k for k,v in distances.items() if v == level-1}
            neighbors = sorted({k for pair in edges if frontier.intersection(pair)
                                for k in pair if k not in distances})
            if not neighbors:
                break
            room = 60-len(distances)
            distances.update(dict.fromkeys(neighbors[:room], level))
            if len(neighbors)>room:
                truncated = True
                break
        return {"nodes":[{"root":k,"id":nodes[k]["id"],"label":nodes[k]["text"][:160],
                          "kind":nodes[k]["type"],"distance":v} for k,v in distances.items()],
                "edges":[(a,b) for a,b in edges if a in distances and b in distances],
                "truncated":truncated, "focus_root":focus}

