import sqlite3, os, json, hashlib, secrets
from pathlib import Path
from datetime import datetime

DB_PATH=os.getenv("LITREVIEW_DB",str(Path(__file__).resolve().parents[1]/"data"/"litreview.sqlite3"))
DATA_DIR=Path(__file__).resolve().parents[1]/"data"/"users"

def conn():
    c=sqlite3.connect(DB_PATH,check_same_thread=False)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init_db():
    Path(DB_PATH).parent.mkdir(parents=True,exist_ok=True)
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TEXT);
        CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL, description TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS folders(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, name TEXT NOT NULL, theme TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS articles(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, project_id INTEGER NOT NULL, folder_id INTEGER, title TEXT, authors TEXT, affiliations TEXT, journal TEXT, year TEXT, doi TEXT, citations INTEGER, url TEXT, pdf_url TEXT, abstract TEXT, full_text TEXT, filename TEXT, pdf_path TEXT, source TEXT, analysis_json TEXT, created_at TEXT, FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE, FOREIGN KEY(folder_id) REFERENCES folders(id) ON DELETE SET NULL);
        CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, project_id INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT);
        CREATE TABLE IF NOT EXISTS analyses(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, project_id INTEGER NOT NULL, kind TEXT NOT NULL, result_json TEXT NOT NULL, created_at TEXT);
        CREATE TABLE IF NOT EXISTS screening_records(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, project_id INTEGER NOT NULL, identity TEXT NOT NULL, title TEXT, doi TEXT, status TEXT NOT NULL DEFAULT 'identified', reason TEXT, duplicate_hits INTEGER NOT NULL DEFAULT 0, created_at TEXT, updated_at TEXT, UNIQUE(project_id, identity));
        CREATE TABLE IF NOT EXISTS article_notes(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, project_id INTEGER NOT NULL, article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE, note TEXT NOT NULL, created_at TEXT);
        CREATE INDEX IF NOT EXISTS idx_articles_project ON articles(project_id);
        CREATE INDEX IF NOT EXISTS idx_chats_project ON chats(project_id);
        """)
def _hash(password,salt): return hashlib.pbkdf2_hmac("sha256",password.encode(),salt.encode(),310000).hex()
def create_user(username,password):
    salt=secrets.token_hex(16)
    with conn() as c:
        cur=c.execute("INSERT INTO users(username,salt,password_hash,created_at) VALUES(?,?,?,?)",(username,salt,_hash(password,salt),datetime.utcnow().isoformat()))
        return cur.lastrowid
def authenticate(username,password):
    with conn() as c:
        row=c.execute("SELECT * FROM users WHERE username=?",(username,)).fetchone()
    if row and secrets.compare_digest(row["password_hash"],_hash(password,row["salt"])):
        return {"id":row["id"],"username":row["username"]}
    return None
def create_project(uid,name,description):
    with conn() as c: c.execute("INSERT INTO projects(user_id,name,description,created_at) VALUES(?,?,?,?)",(uid,name,description,datetime.utcnow().isoformat()))
def list_projects(uid):
    with conn() as c: return [dict(x) for x in c.execute("SELECT * FROM projects WHERE user_id=? ORDER BY id DESC",(uid,))]
def create_folder(uid,pid,name,theme):
    with conn() as c: c.execute("INSERT INTO folders(user_id,project_id,name,theme,created_at) VALUES(?,?,?,?,?)",(uid,pid,name,theme,datetime.utcnow().isoformat()))
def list_folders(pid):
    with conn() as c: return [dict(x) for x in c.execute("SELECT * FROM folders WHERE project_id=? ORDER BY name",(pid,))]
def normalize_doi(value):
    import re
    v=(value or "").strip().lower()
    v=re.sub(r"^https?://(dx\.)?doi\.org/", "", v)
    v=v.replace("doi:", "").strip()
    return v.rstrip(" .")

def normalize_title(value):
    import re, unicodedata
    v=unicodedata.normalize("NFKD", value or "").encode("ascii","ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", v)

def find_duplicate_article(pid, data):
    from difflib import SequenceMatcher
    doi=normalize_doi(data.get("doi")); title=normalize_title(data.get("title"))
    if not doi and not title: return None
    with conn() as c:
        rows=c.execute("SELECT id,title,doi,authors FROM articles WHERE project_id=?",(pid,)).fetchall()
    for row in rows:
        rd=normalize_doi(row["doi"]); rt=normalize_title(row["title"])
        if doi and rd and doi==rd: return dict(row)
        if title and rt and (title==rt or SequenceMatcher(None,title,rt).ratio()>=0.97):
            return dict(row)
    return None

def save_article(uid,pid,fid,data):
    pdf_path=None
    if data.get("pdf_bytes"):
        folder=DATA_DIR/str(uid)/str(pid)/str(fid or "unsorted")
        folder.mkdir(parents=True,exist_ok=True)
        safe="".join(ch for ch in data.get("filename","article.pdf") if ch.isalnum() or ch in "._-")[:120]
        pdf_path=str(folder/(secrets.token_hex(4)+"_"+safe))
        Path(pdf_path).write_bytes(data["pdf_bytes"])
    with conn() as c:
        c.execute("""INSERT INTO articles(user_id,project_id,folder_id,title,authors,affiliations,journal,year,doi,citations,url,pdf_url,abstract,full_text,filename,pdf_path,source,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(uid,pid,fid,data.get("title"),data.get("authors"),data.get("affiliations"),data.get("journal"),str(data.get("year") or ""),data.get("doi"),data.get("citations"),data.get("url"),data.get("pdf_url"),data.get("abstract"),data.get("full_text"),data.get("filename"),pdf_path,data.get("source"),datetime.utcnow().isoformat()))
def list_articles(pid):
    with conn() as c:
        return [dict(x) for x in c.execute("""SELECT a.*,f.name folder_name FROM articles a LEFT JOIN folders f ON a.folder_id=f.id WHERE a.project_id=? ORDER BY a.id DESC""",(pid,))]
def save_chat(uid,pid,role,content):
    with conn() as c: c.execute("INSERT INTO chats(user_id,project_id,role,content,created_at) VALUES(?,?,?,?,?)",(uid,pid,role,content,datetime.utcnow().isoformat()))
def get_chat_history(uid,pid):
    with conn() as c: return [dict(x) for x in c.execute("SELECT * FROM chats WHERE user_id=? AND project_id=? ORDER BY id",(uid,pid))]
def update_article_analysis(uid,pid,kind,result):
    with conn() as c:
        c.execute("INSERT INTO analyses(user_id,project_id,kind,result_json,created_at) VALUES(?,?,?,?,?)",(uid,pid,kind,json.dumps(result,ensure_ascii=False),datetime.utcnow().isoformat()))


def article_identity(data):
    doi=normalize_doi(data.get("doi")); title=normalize_title(data.get("title"))
    return "doi:"+doi if doi else ("title:"+title if title else "")

def record_screening_candidates(uid,pid,items):
    now=datetime.utcnow().isoformat()
    with conn() as c:
        for a in items:
            ident=article_identity(a)
            if not ident: continue
            cur=c.execute("SELECT id FROM screening_records WHERE project_id=? AND identity=?",(pid,ident)).fetchone()
            if cur:
                c.execute("UPDATE screening_records SET duplicate_hits=duplicate_hits+1, updated_at=? WHERE id=?",(now,cur["id"]))
            else:
                c.execute("INSERT INTO screening_records(user_id,project_id,identity,title,doi,status,created_at,updated_at) VALUES(?,?,?,?,?,'identified',?,?)",(uid,pid,ident,a.get("title"),normalize_doi(a.get("doi")),now,now))

def set_screening_status(uid,pid,data,status,reason=""):
    ident=article_identity(data)
    if not ident: return
    now=datetime.utcnow().isoformat()
    with conn() as c:
        c.execute("INSERT INTO screening_records(user_id,project_id,identity,title,doi,status,reason,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(project_id,identity) DO UPDATE SET status=excluded.status, reason=excluded.reason, updated_at=excluded.updated_at",(uid,pid,ident,data.get("title"),normalize_doi(data.get("doi")),status,reason,now,now))

def screening_summary(pid):
    with conn() as c:
        row=c.execute("SELECT COUNT(*) total, COALESCE(SUM(duplicate_hits),0) duplicates, COALESCE(SUM(CASE WHEN status='included' THEN 1 ELSE 0 END),0) included, COALESCE(SUM(CASE WHEN status='excluded' THEN 1 ELSE 0 END),0) excluded, COALESCE(SUM(CASE WHEN status='identified' THEN 1 ELSE 0 END),0) awaiting FROM screening_records WHERE project_id=?",(pid,)).fetchone()
    return dict(row) if row else {"total":0,"duplicates":0,"included":0,"excluded":0,"awaiting":0}


def delete_article(uid, pid, aid):
    """Supprime un article du corpus et son PDF local éventuel."""
    with conn() as c:
        row=c.execute("SELECT id,pdf_path,doi,title FROM articles WHERE id=? AND user_id=? AND project_id=?",(aid,uid,pid)).fetchone()
        if not row:
            return None
        info=dict(row)
        c.execute("DELETE FROM articles WHERE id=? AND user_id=? AND project_id=?",(aid,uid,pid))
    path=info.get("pdf_path")
    if path:
        try:
            candidate=Path(path).resolve()
            if DATA_DIR.resolve() in candidate.parents and candidate.is_file():
                candidate.unlink()
        except OSError:
            pass
    # La suppression manuelle retire aussi le statut 'included' du screening.
    ident=article_identity(info)
    if ident:
        with conn() as c:
            c.execute("UPDATE screening_records SET status='identified', reason='Retiré manuellement du corpus', updated_at=? WHERE project_id=? AND identity=?",(datetime.utcnow().isoformat(),pid,ident))
    return info


def list_article_notes(uid, pid, aid):
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT id,note,created_at FROM article_notes WHERE user_id=? AND project_id=? AND article_id=? ORDER BY id DESC", (uid,pid,aid))]

def save_article_note(uid, pid, aid, note):
    with conn() as c:
        cur=c.execute("INSERT INTO article_notes(user_id,project_id,article_id,note,created_at) VALUES(?,?,?,?,?)", (uid,pid,aid,note,datetime.utcnow().isoformat()))
        return cur.lastrowid

def delete_article_note(uid, pid, aid, note_id):
    with conn() as c:
        cur=c.execute("DELETE FROM article_notes WHERE id=? AND user_id=? AND project_id=? AND article_id=?", (note_id,uid,pid,aid))
        return cur.rowcount > 0


def latest_analyses(pid, uid=None):
    """Retourne le dernier résultat sauvegardé pour chaque type, dans un projet."""
    with conn() as c:
        if uid is None:
            rows=c.execute("""SELECT a.kind,a.result_json,a.created_at FROM analyses a
                              WHERE a.project_id=? AND a.id IN
                              (SELECT MAX(id) FROM analyses WHERE project_id=? GROUP BY kind)""",(pid,pid)).fetchall()
        else:
            rows=c.execute("""SELECT a.kind,a.result_json,a.created_at FROM analyses a
                              WHERE a.project_id=? AND a.user_id=? AND a.id IN
                              (SELECT MAX(id) FROM analyses WHERE project_id=? AND user_id=? GROUP BY kind)""",(pid,uid,pid,uid)).fetchall()
    out={}
    for row in rows:
        try: out[row["kind"]]={"result":json.loads(row["result_json"]),"created_at":row["created_at"]}
        except Exception: continue
    return out


def analysis_history(pid, uid, kind=None, limit=100):
    """Historique persistant, notamment pour les recherches et les idées générées."""
    with conn() as c:
        if kind:
            rows=c.execute("SELECT kind,result_json,created_at FROM analyses WHERE project_id=? AND user_id=? AND kind=? ORDER BY id DESC LIMIT ?",(pid,uid,kind,limit)).fetchall()
        else:
            rows=c.execute("SELECT kind,result_json,created_at FROM analyses WHERE project_id=? AND user_id=? ORDER BY id DESC LIMIT ?",(pid,uid,limit)).fetchall()
    out=[]
    for row in rows:
        try: out.append({"kind":row["kind"],"result":json.loads(row["result_json"]),"created_at":row["created_at"]})
        except Exception: pass
    return out
