"""Encrypted version metadata, scoped recall and project operations."""
import json
import re
import time
import uuid
import unicodedata

from difflib import SequenceMatcher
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

def terms(s):
    words=set(re.findall(r"[^\W_]+",norm(s),flags=re.UNICODE)) | set(norm(s).split())
    for group in ("colour color rang रंग", "mistake error गलती galti bug", "deadline due तारीख",
                  "project परियोजना", "task काम kaam todo", "cost budget कीमत price",
                  "goal target लक्ष्य", "decision फैसला", "fix solution समाधान"):
        if words.intersection(group.split()):
            words.update(group.split())
    return words - {"the","is","my","a","what","mera","meri","hai","का","की","है"}

def score(query,r):
    q=terms(query)
    doc=" ".join([r["text"],r["key"],r["type"],r["fix"],r["reason"],*r["aliases"]])
    d=terms(doc)
    return sum(1 if w in d else max((0.6 for v in d if len(w)>4 and abs(len(w)-len(v))<=2
              and SequenceMatcher(None,w,v).ratio()>=.84),default=0) for w in q)/max(len(q),1)

def now():
    return int(time.time())

class Book:
    def __init__(self,m,ns):
        self.m,self.db,self.ns=m,m._conn,ns
        self.rows={}
        for row in self.db.execute("SELECT * FROM memories WHERE ns=? ORDER BY ts DESC,rowid DESC",(ns,)):
            raw=row["source"]
            meta=json.loads(m.crypto.decrypt(raw[4:])) if raw.startswith("sb3:") else Details(source=raw[:240]).model_dump()
            r={**meta,"id":row["id"],"text":m.crypto.decrypt(row["content"]),"type":row["type"],
               "prev_id":row["prev_id"],"version":row["version"],"ts":row["ts"],"status":row["status"]}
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

    def check(self,key,text):
        matches=[r for r in self.active if norm(key) and norm(r["key"])==norm(key)]
        return {"verdict":"unknown" if not matches else
                "expired" if matches[0] not in self.live else
                "unconfirmed" if matches[0]["type"]=="assumption" else
                "matches_saved" if norm(matches[0]["text"])==norm(text) else "differs",
                "evidence":[r for r in matches if r in self.live]}

    def save(self,text,kind,d,old=None,restored=None):
        text=text.strip()
        if not text: raise ValueError("Empty memory")
        if kind in ("decision","mistake") and not (d.reason if kind=="decision" else d.fix):
            raise ValueError("Supply reason for decision or fix for mistake")
        if d.expires and d.expires<=now(): raise ValueError("Set a future expiry")
        if kind in ("task","goal"):
            if d.state=="done" or d.progress==100: d.state,d.progress="done",100
        links=[]
        visible={self.roots[r["id"]] for r in self.live}
        for i in d.links:
            root=self.roots.get(i)
            if root not in visible or (old and self.roots[old["id"]]==root):
                raise ValueError("Invalid link in this space")
            if root not in links: links.append(root)
        d.links=links
        for r in self.active:
            if old and r["id"]==old["id"]: continue
            if (norm(d.key) and norm(r["key"])==norm(d.key)) or (not d.key and not r["key"] and kind==r["type"] and norm(text)==norm(r["text"])):
                if not old and norm(text)==norm(r["text"]) and kind==r["type"] and all(r[k]==v for k,v in d.model_dump().items()):
                    return {"id":r["id"],"result":"already_saved" if r["id"] in self.live_ids else "expired"}
                return {"result":"conflict","existing_id":r["id"],"written":False}
        mid=uuid.uuid4().hex[:8]
        ts=time.time_ns()//1000000
        meta=d.model_dump()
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
        return {"id":mid,"version":version,"result":"saved"}

    def change(self,i,text,details,kind=None,restore=None):
        current=self.rows.get(i)
        if not current or current["status"]!="active": raise ValueError("Active memory not found")
        base=current
        if restore:
            if restore==i or self.roots.get(restore)!=self.roots[i]: raise ValueError("Expected an older version of this memory")
            base=self.rows[restore]
        meta={k:base[k] for k in Details.model_fields}
        if details: meta.update(details.model_dump(exclude_unset=True))
        if not restore and text is not None and text!=base["text"] and (not details or "source" not in details.model_fields_set):
            meta["source"]="user correction"
        return self.save(base["text"] if text is None else text,kind or base["type"],Details(**meta),current,restore)

    def forget(self,i):
        ids=[r["id"] for r in self.history(i)]
        if not ids: return {"deleted":False}
        for r in self.rows.values():
            if r["id"] not in ids and set(r["links"]).intersection(ids):
                meta={k:r[k] for k in Details.model_fields}
                if "restored_from" in r: meta["restored_from"]=r["restored_from"]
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
        return {"deleted":True,"versions_removed":len(ids),"verified":"live rows and searchable index only"}

    def overview(self):
        def group(t):
            return [r for r in self.live if r["type"]==t]
        tasks=sorted([r for r in group("task")+group("goal") if r["state"]!="done"],
                     key=lambda r:(r["due"] or float("inf"),-r["ts"]))
        return {"project":group("project")[:1],"latest_checkpoint":group("checkpoint")[:1],
                "next_step":next((r["next_step"] for r in group("checkpoint")[:1] if r["next_step"]),tasks[0]["text"] if tasks else None),
                "decisions":group("decision")[:4],"mistakes_and_fixes":group("mistake")[:4],
                "pending":[dict(r,overdue=bool(r["due"] and r["due"]<now())) for r in tasks[:10]],
                "pending_count":len(tasks),"assumptions":group("assumption")[:4],
                "expired_review":[r["id"] for r in self.active if r["id"] not in self.live_ids]}

    def graph(self,i):
        nodes={self.roots[r["id"]]:r for r in self.live}
        focus=self.roots.get(i)
        if focus not in nodes: raise ValueError("Missing or expired node")
        edges=[(k,j) for k,r in nodes.items() for j in r["links"] if j in nodes and focus in (k,j)]
        keys={focus}|{k for edge in edges for k in edge}
        return {"nodes":[{"root":k,"id":nodes[k]["id"],"label":nodes[k]["text"][:160],"kind":nodes[k]["type"]} for k in sorted(keys)],
                "edges":edges}
