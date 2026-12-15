"""SQLite persistence for collections, conversations, task checkpoints and memory."""
from __future__ import annotations
import hashlib
import json
import sqlite3
import uuid
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


class TaskBusyError(RuntimeError):
    pass


class Store:
    def __new__(cls,root):
        # Only explicitly configured workspace roots opt into PostgreSQL.
        # Existing SQLite roots retain their data and behavior.
        if cls is Store and (Path(root)/'.postgres-workspace.json').is_file():
            from biopaper.postgres_store import PostgresStore
            return object.__new__(PostgresStore)
        return object.__new__(cls)

    def __init__(self, root: Path):
        self.root = Path(root)
        (self.root / 'workspace_data').mkdir(exist_ok=True)
        self.path = self.root / 'workspace_data' / 'workspace.sqlite3'
        with self.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS collections(id TEXT PRIMARY KEY,name TEXT NOT NULL,parent TEXT REFERENCES collections(id),UNIQUE(name,parent));
            CREATE TABLE IF NOT EXISTS memberships(paper TEXT,collection TEXT REFERENCES collections(id),PRIMARY KEY(paper,collection));
            CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,title TEXT,scope TEXT NOT NULL,created TEXT);
            CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,session TEXT REFERENCES sessions(id) ON DELETE CASCADE,role TEXT,content TEXT,created TEXT);
            CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,session TEXT REFERENCES sessions(id) ON DELETE CASCADE,status TEXT,request TEXT,checkpoint TEXT,result TEXT,updated TEXT);
            CREATE TABLE IF NOT EXISTS embeddings(key TEXT PRIMARY KEY,vector TEXT);
            ''')
            if 'task_id' not in {r['name'] for r in db.execute('PRAGMA table_info(messages)')}:
                db.execute('ALTER TABLE messages ADD COLUMN task_id TEXT')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS task_message_once ON messages(task_id,role)')
            if 'topic' not in {r['name'] for r in db.execute('PRAGMA table_info(sessions)')}:
                db.execute("ALTER TABLE sessions ADD COLUMN topic TEXT NOT NULL DEFAULT ''")
            db.executescript('''
            CREATE TABLE IF NOT EXISTS topic_preferences(topic TEXT,key TEXT,value TEXT,PRIMARY KEY(topic,key));
            CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY,task TEXT REFERENCES tasks(id) ON DELETE CASCADE,
                category TEXT,note TEXT,claim_index INTEGER,created TEXT);
            CREATE TABLE IF NOT EXISTS corrections(task TEXT REFERENCES tasks(id) ON DELETE CASCADE,
                claim_index INTEGER,note TEXT,created TEXT,PRIMARY KEY(task,claim_index));
            CREATE TABLE IF NOT EXISTS reviews(task TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,labels TEXT,created TEXT);
            ''')
            if 'replacement_task' not in {r['name'] for r in db.execute('PRAGMA table_info(corrections)')}:
                db.execute('ALTER TABLE corrections ADD COLUMN replacement_task TEXT REFERENCES tasks(id) ON DELETE SET NULL')
            from biopaper.research_memory import SCHEMA
            db.executescript(SCHEMA)

    @contextmanager
    def session_lock(self, session):
        """OS-owned lock releases automatically on process exit."""
        self.session_scope(session)
        folder = self.root / 'workspace_data' / 'locks'
        folder.mkdir(exist_ok=True)
        path = folder / (hashlib.sha256(session.encode()).hexdigest() + '.lock')
        with path.open('a+b') as handle:
            if path.stat().st_size == 0:
                handle.write(b'0')
                handle.flush()
            handle.seek(0)
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise TaskBusyError('此会话已有任务正在执行，请等待完成后再提交或恢复。') from None
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @contextmanager
    def db(self):
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def collections(self):
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT * FROM collections ORDER BY name')]

    def add_collection(self, name, parent=None):
        name = name.strip()
        if not name or len(name) > 80:
            raise ValueError('分类名需为 1–80 个字符')
        with self.db() as db:
            existing = db.execute('SELECT id FROM collections WHERE name=? AND parent IS ?', (name, parent)).fetchone()
            if existing:
                return existing['id']
            key = uuid.uuid4().hex
            db.execute('INSERT INTO collections VALUES(?,?,?)', (key, name, parent))
            return key

    def set_memberships(self, paper, collections):
        with self.db() as db:
            db.execute('DELETE FROM memberships WHERE paper=?', (str(paper),))
            db.executemany('INSERT INTO memberships VALUES(?,?)', [(str(paper), c) for c in set(collections)])

    def memberships(self, paper):
        with self.db() as db:
            return [r[0] for r in db.execute('SELECT collection FROM memberships WHERE paper=?', (str(paper),))]

    def bulk_memberships(self, papers, collections, replace=False):
        with self.db() as db:
            for paper in set(map(str, papers)):
                if replace:
                    db.execute('DELETE FROM memberships WHERE paper=?', (paper,))
                db.executemany('INSERT OR IGNORE INTO memberships VALUES(?,?)', [(paper, c) for c in set(collections)])

    def resolve_scope(self, collections=None, papers=None, descendants=True):
        """None means all; [] means an explicitly empty scope. Filters intersect."""
        scope = None
        if collections:
            ids = set(collections)
            if descendants:
                rows = self.collections()
                while True:
                    expanded = ids | {r['id'] for r in rows if r['parent'] in ids}
                    if expanded == ids:
                        break
                    ids = expanded
            with self.db() as db:
                scope = {r['paper'] for r in db.execute('SELECT paper,collection FROM memberships') if r['collection'] in ids}
        if papers is not None:
            scope = set(map(str, papers)) if scope is None else scope & set(map(str, papers))
        return None if scope is None else sorted(scope)

    def new_session(self, title, scope, topic=''):
        key = uuid.uuid4().hex
        with self.db() as db:
            db.execute('INSERT INTO sessions(id,title,scope,created,topic) VALUES(?,?,?,?,?)', (key, title[:100], json.dumps(scope), now(), topic[:500]))
        return key

    def sessions(self):
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT * FROM sessions ORDER BY created DESC')]

    def session_scope(self, session):
        with self.db() as db:
            row = db.execute('SELECT scope FROM sessions WHERE id=?', (session,)).fetchone()
            if not row:
                raise ValueError('会话不存在')
            return json.loads(row['scope'])

    def messages(self, session, limit=12):
        with self.db() as db:
            rows = db.execute('SELECT * FROM messages WHERE session=? ORDER BY id DESC LIMIT ?', (session, limit)).fetchall()
            return [dict(r) for r in reversed(rows)]

    def message(self, session, role, content):
        with self.db() as db:
            db.execute('INSERT INTO messages(session,role,content,created) VALUES(?,?,?,?)', (session, role, content, now()))

    def delete_session(self, session):
        with self.session_lock(session), self.db() as db:
            db.execute('DELETE FROM sessions WHERE id=?', (session,))

    def session_topic(self, session):
        with self.db() as db:
            row = db.execute('SELECT topic FROM sessions WHERE id=?', (session,)).fetchone()
            if not row:
                raise ValueError('会话不存在')
            return row[0]

    def set_session_topic(self, session, topic):
        with self.session_lock(session), self.db() as db:
            db.execute('UPDATE sessions SET topic=? WHERE id=?', (topic[:500], session))

    def preferences(self, topic=''):
        with self.db() as db:
            values = {r['key']: r['value'] for r in db.execute('SELECT * FROM preferences')}
            if topic:
                values.update({r['key']: r['value'] for r in db.execute('SELECT key,value FROM topic_preferences WHERE topic=?', (topic,))})
            return values

    def set_preference(self, key, value, topic=''):
        with self.db() as db:
            if topic:
                if value.strip():
                    db.execute('INSERT OR REPLACE INTO topic_preferences VALUES(?,?,?)', (topic, key, value.strip()[:2000]))
                else:
                    db.execute('DELETE FROM topic_preferences WHERE topic=? AND key=?', (topic, key))
                return
            if value.strip():
                db.execute('INSERT OR REPLACE INTO preferences VALUES(?,?)', (key, value.strip()[:2000]))
            else:
                db.execute('DELETE FROM preferences WHERE key=?', (key,))

    def start_task(self, session, request):
        key = uuid.uuid4().hex
        with self.db() as db:
            db.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?)', (key, session, 'running', json.dumps(request, ensure_ascii=False), '{}', '{}', now()))
        return key

    def checkpoint(self, key, checkpoint, status='running', result=None):
        with self.db() as db:
            db.execute('UPDATE tasks SET status=?,checkpoint=?,result=?,updated=? WHERE id=?',
                       (status, json.dumps(checkpoint, ensure_ascii=False), json.dumps(result or {}, ensure_ascii=False), now(), key))

    def finish_task(self, key, checkpoint, result):
        """Commit result + both messages atomically; retrying is idempotent."""
        with self.db() as db:
            task = db.execute('SELECT session,status FROM tasks WHERE id=?', (key,)).fetchone()
            if not task:
                raise ValueError('任务不存在')
            if task['status'] == 'completed':
                return
            db.execute('UPDATE tasks SET status=?,checkpoint=?,result=?,updated=? WHERE id=?',
                       ('completed', json.dumps(checkpoint, ensure_ascii=False), json.dumps(result, ensure_ascii=False), now(), key))
            for role, content in [('user', result['question']), ('assistant', result['summary'])]:
                db.execute('INSERT INTO messages(session,role,content,created,task_id) VALUES(?,?,?,?,?)',
                           (task['session'], role, content, now(), key))
            from biopaper.research_memory import ResearchMemory
            ResearchMemory(self).record_result(db,task['session'],key,result)

    def result_current(self, result, fingerprint, versions=None):
        dependencies = result.get('document_versions')
        if versions is not None and dependencies:
            return all(versions.get(p) == v for p, v in dependencies.items())
        return result.get('fingerprint') == fingerprint

    def memory_dependency_issues(self, result, _cache=None):
        """Conservatively invalidate descendants of disputed consumed claims.

        Stored originals are immutable. The read view is derived, including
        transitive dependencies; a replacement note is never source evidence.
        """
        from biopaper.memory_provenance import claim_hash
        if result.get('memory_dependencies') == []:
            return []
        read_cache = _cache if _cache is not None else {}
        cache = read_cache.setdefault('records', {})
        correction_cache = read_cache.setdefault('corrections', {})
        memo = read_cache.setdefault('memo', {})
        active = set()
        with self.db() as db:
            def inspect(value):
                key = value.get('task_id')
                if key in active or len(active) >= 64:
                    return ['cyclic_or_excessive_memory_lineage']
                if key in memo:
                    return memo[key]
                if key:
                    active.add(key)
                issues = []
                dependencies = value.get('memory_dependencies')
                if dependencies is None:
                    # Older results retain only explicitly recalled task IDs.
                    dependencies = [{'task_id': t, 'legacy_reference': True}
                                    for t in value.get('memory_info', {}).get('recalled_tasks', [])]
                    if key and 'memory_info' in value:
                        target = db.execute('SELECT session,updated FROM tasks WHERE id=?', (key,)).fetchone()
                        if target:
                            # Legacy working-history claims have no exact lineage.
                            # Quarantine only overlapping, later same-session results.
                            rows = db.execute('''SELECT DISTINCT t.id,t.result FROM tasks t
                                JOIN corrections c ON c.task=t.id
                                WHERE t.session=? AND t.updated<=? AND t.id<>?''',
                                (target['session'], target['updated'], key)).fetchall()
                            scope = set(value.get('effective_scope', []))
                            dependencies += [{'task_id': row['id'], 'legacy_reference': True}
                                             for row in rows if scope & set(json.loads(row['result']).get('effective_scope', []))]
                for dependency in dependencies:
                    source_id = dependency.get('task_id')
                    if source_id not in cache:
                        row = db.execute('SELECT result,status FROM tasks WHERE id=?', (source_id,)).fetchone()
                        cache[source_id] = (json.loads(row['result']), row['status']) if row else None
                    record = cache[source_id]
                    if not record or record[1] != 'completed':
                        issues.append(source_id)
                        continue
                    source = record[0]
                    if source_id not in correction_cache:
                        correction_cache[source_id] = db.execute('SELECT claim_index,replacement_task FROM corrections WHERE task=?', (source_id,)).fetchall()
                    corrections = correction_cache[source_id]
                    rejected = {r[0] for r in corrections}
                    hashes = {claim_hash(c) for i, c in enumerate(source.get('answer', {}).get('claims', [])) if i not in rejected}
                    # An explicitly selected completed replacement is a separately
                    # verified result, never the free-text correction note itself.
                    replaced_here = {claim_hash(source['answer']['claims'][r[0]]) for r in corrections
                                     if r[1] == key and 0 <= r[0] < len(source.get('answer', {}).get('claims', []))}
                    remaining_legacy_corrections = {r[0] for r in corrections if r[1] != key}
                    stale_versions = dependency.get('document_versions') and dependency['document_versions'] != source.get('document_versions', {})
                    if (inspect(source) or stale_versions or
                            (dependency.get('legacy_reference') and remaining_legacy_corrections) or
                            not set(dependency.get('claim_hashes', [])) <= hashes | replaced_here):
                        issues.append(source_id)
                if key:
                    active.remove(key)
                    memo[key] = issues
                return issues
            return inspect(result)

    def corrected_result(self, result, _cache=None):
        """Disputed claims are suppressed; replacements are not verified evidence."""
        read_cache = _cache if _cache is not None else {}
        corrections = read_cache.setdefault('corrections', {})
        key = result.get('task_id')
        if key not in corrections:
            with self.db() as db:
                corrections[key] = db.execute('SELECT claim_index,replacement_task FROM corrections WHERE task=?', (key,)).fetchall()
        indices = {r[0] for r in corrections[key]}
        invalid_dependencies = self.memory_dependency_issues(result, read_cache)
        if not indices and not invalid_dependencies:
            return result
        copy = json.loads(json.dumps(result))
        if invalid_dependencies:
            copy['answer'] = {'status': 'insufficient', 'claims': [],
                              'reason': '这次历史分析依赖的结论已更正或不可用，请重新核对原文后分析。'}
            copy['summary'] = copy['answer']['reason']
            copy['matrix'] = []
            copy['memory_dependency_invalidated'] = invalid_dependencies
            copy['correction_notice'] = '依赖的历史结论已变化，本条不再用于记忆；原始记录仍保留。'
            return copy
        copy.setdefault('answer', {})['claims'] = [c for i, c in enumerate(copy.get('answer', {}).get('claims', [])) if i not in indices]
        copy['summary'] = '\n'.join(c['text'] for c in copy['answer']['claims'])
        copy['correction_notice'] = '部分历史结论已被用户标记有误；未作为记忆使用。'
        return copy

    def memory_revision(self, session):
        """Corrections and topic membership can invalidate a frozen memory snapshot."""
        topic = self.session_topic(session)
        with self.db() as db:
            rows = [list(r) for r in db.execute('''SELECT c.task,c.claim_index,c.created,c.replacement_task
                FROM corrections c JOIN tasks t ON c.task=t.id JOIN sessions s ON t.session=s.id
                WHERE t.session=? OR (?<>'' AND s.topic=?) ORDER BY c.task,c.claim_index''', (session, topic, topic))]
            state=db.execute('SELECT revision FROM research_states WHERE session=?',(session,)).fetchone()
        return hashlib.sha256(json.dumps([topic, rows,state[0] if state else 0], ensure_ascii=False).encode()).hexdigest()

    def memory_context(self, session, fingerprint, budget=6000, versions=None, scope=None):
        """Evidence-linked conversation compaction without inventing summaries.

        Whole claims are retained within a character budget. Older-corpus turns
        never enter model context. Full transcripts remain available in the UI.
        """
        with self.db() as db:
            rows = db.execute("SELECT result FROM tasks WHERE session=? AND status='completed' ORDER BY updated DESC LIMIT 30", (session,)).fetchall()
            total = db.execute("SELECT COUNT(*) FROM tasks WHERE session=? AND status='completed'", (session,)).fetchone()[0]
        turns, omitted, focus = [], max(0, total - len(rows)), None
        read_cache = {}
        for row in rows:
            result = self.corrected_result(json.loads(row[0]), read_cache)
            if not self.result_current(result, fingerprint, versions):
                omitted += 1
                continue
            if focus is None:
                focus = result.get('effective_scope')
            effective = result.get('effective_scope') or []
            if result.get('memory_dependency_invalidated') or (scope is not None and not set(effective) <= set(scope)):
                omitted += 1
                continue
            turn = {'task': result.get('task_id'), 'question': result.get('question', '')[:1000], 'scope': result.get('effective_scope'), 'claims': [],
                    'document_versions': result.get('document_versions', {}),
                    'dimensions': result.get('plan', {}).get('dimensions', []),
                    'open_questions': [r.get('missing', '')[:150] for r in result.get('matrix', []) if r.get('missing')][:4]}
            for claim in result.get('answer', {}).get('claims', []):
                candidate = {**turn, 'claims': turn['claims'] + [claim]}
                if len(json.dumps(list(reversed(turns + [candidate])), ensure_ascii=False)) <= budget:
                    turn = candidate
                else:
                    break
            if not turn['claims']:
                turn['status'] = result.get('answer', {}).get('status')
                turn['reason'] = result.get('answer', {}).get('reason', '')[:500]
            if len(json.dumps(list(reversed(turns + [turn])), ensure_ascii=False)) <= budget:
                turns.append(turn)
            else:
                omitted += 1
        return {'recent_turns': list(reversed(turns)), 'focus': focus, 'omitted_turns': omitted,
                'character_budget': budget, 'context_characters': len(json.dumps(list(reversed(turns)), ensure_ascii=False))}

    def task(self, key):
        with self.db() as db:
            row = db.execute('SELECT * FROM tasks WHERE id=?', (key,)).fetchone()
            if not row:
                raise ValueError('任务不存在')
            result = dict(row)
            for field in ('request', 'checkpoint', 'result'):
                result[field] = json.loads(result[field])
            return result

    def tasks(self, session):
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT id,status,updated FROM tasks WHERE session=? ORDER BY updated DESC', (session,))]

    def memory_candidates(self, session, fingerprint, versions=None, scope=None):
        topic = self.session_topic(session)
        scope = self.session_scope(session) if scope is None else scope
        with self.db() as db:
            rows = db.execute("SELECT t.id,t.session,t.result FROM tasks t JOIN sessions s ON t.session=s.id WHERE t.status='completed' AND (t.session=? OR (?<>'' AND s.topic=?)) ORDER BY t.updated DESC LIMIT 100", (session, topic, topic)).fetchall()
        memories = []
        read_cache = {}
        for row in rows:
            result = self.corrected_result(json.loads(row['result']), read_cache)
            effective = result.get('effective_scope')
            if not effective or (scope is not None and not set(effective) <= set(scope)):
                continue
            if not self.result_current(result, fingerprint, versions) or result.get('answer', {}).get('status') != 'answered':
                continue
            claims = result.get('answer', {}).get('claims', [])[:3]
            if not claims:
                continue
            memory = {'task': row['id'], 'source_session': row['session'], 'question': result['question'][:1000], 'scope': effective,
                      'claims': claims, 'dimensions': result.get('plan', {}).get('dimensions', []),
                      'open_questions': [r.get('missing', '')[:150] for r in result.get('matrix', []) if r.get('missing')][:4],
                      'fingerprint': result.get('fingerprint'), 'document_versions': result.get('document_versions', {})}
            while len(json.dumps(memory, ensure_ascii=False)) > 3500 and memory['claims']:
                memory['claims'].pop()
            if memory['claims']:
                memories.append(memory)
        return memories

    def analysis_memory(self, session, fingerprint, query, limit=3, versions=None, scope=None, gateway=None):
        """Topic-scoped recall: BM25 and optional dense reciprocal-rank fusion."""
        from biopaper.evidence_search import BM25, Chunk
        candidates = self.memory_candidates(session, fingerprint, versions, scope)
        memories = {m['task']: m for m in candidates}
        texts = [m['question'] + ' ' + ' '.join(c['text'] for c in m['claims']) for m in candidates]
        chunks = [Chunk(m['task'], '', '', 0, text) for m, text in zip(candidates, texts)]
        rankings = [[r['chunk_id'] for r in BM25(chunks).search(query, 20)]]
        if gateway is not None and candidates:
            import numpy as np
            vectors = np.asarray(gateway.embeddings(texts), dtype=float)
            q = np.asarray(gateway.embeddings([query])[0], dtype=float)
            scores = vectors @ q / ((np.linalg.norm(vectors, axis=1) + 1e-12) * (np.linalg.norm(q) + 1e-12))
            rankings.append([candidates[int(i)]['task'] for i in np.argsort(-scores)[:20] if scores[int(i)] >= .35])
        scores = {}
        for ranking in rankings:
            for i, key in enumerate(ranking):
                scores[key] = scores.get(key, 0) + 1 / (60 + i + 1)
        recalled = []
        for key in sorted(scores, key=lambda k: (-scores[k], k))[:max(1, min(limit, 10))]:
            candidate = json.loads(json.dumps(memories[key]))
            while candidate['claims'] and len(json.dumps(recalled + [candidate], ensure_ascii=False)) > 6000:
                candidate['claims'].pop()
            if candidate['claims'] and len(json.dumps(recalled + [candidate], ensure_ascii=False)) <= 6000:
                recalled.append(candidate)
        return recalled

    def add_feedback(self, task, category, note='', claim_index=None, replacement_task=None):
        if category not in ('证据不支持', '遗漏内容', '记错上下文', '其他'):
            raise ValueError('反馈类型无效')
        original = self.task(task)
        result = original['result']
        if replacement_task:
            replacement = self.task(replacement_task)
            if category != '证据不支持' or replacement_task == task or replacement['status'] != 'completed' or replacement['session'] != original['session']:
                raise ValueError('替代记录必须是同一会话内其他已完成任务，且反馈类型为证据不支持')
        if claim_index is not None and (type(claim_index) is not int or not 0 <= claim_index < len(result.get('answer', {}).get('claims', []))):
            raise ValueError('结论编号无效')
        with self.db() as db:
            feedback_id=uuid.uuid4().hex
            db.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?)', (feedback_id, task, category, note[:3000], claim_index, now()))
            if category == '证据不支持':
                indices = [claim_index] if claim_index is not None else list(range(len(result.get('answer', {}).get('claims', []))))
                for i in indices:
                    db.execute('INSERT OR REPLACE INTO corrections(task,claim_index,note,created,replacement_task) VALUES(?,?,?,?,?)', (task, i, note[:3000], now(), replacement_task))
                from biopaper.research_memory import ResearchMemory
                ResearchMemory(self).record_correction(db,original['session'],task,result,feedback_id)

    def feedback(self, session):
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT f.* FROM feedback f JOIN tasks t ON f.task=t.id WHERE t.session=? ORDER BY f.created DESC', (session,))]

    def corrections(self, task):
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT * FROM corrections WHERE task=?', (task,))]

    def review(self, task, labels=None):
        keys = ('answer_correct', 'citation_supported', 'comparison_complete', 'abstention_correct', 'memory_correct')
        with self.db() as db:
            if labels is not None:
                if set(labels) != set(keys) or any(v is not None and type(v) is not bool for v in labels.values()):
                    raise ValueError('人工评估格式无效')
                db.execute('INSERT OR REPLACE INTO reviews VALUES(?,?,?)', (task, json.dumps(labels), now()))
            row = db.execute('SELECT labels FROM reviews WHERE task=?', (task,)).fetchone()
            return json.loads(row[0]) if row else {k: None for k in keys}

    def evaluation_records(self, session):
        records = []
        for row in self.tasks(session):
            task = self.task(row['id'])
            if task['status'] == 'completed':
                result = task['result']
                records.append({'task_id': task['id'], 'question': result['question'], 'scope': result.get('effective_scope'),
                                'fingerprint': result.get('fingerprint'), 'answer': result.get('answer'), 'evidence': result.get('evidence'),
                                'matrix': result.get('matrix'), 'review': self.review(task['id']),
                                'elapsed_ms': result.get('elapsed_ms'), 'model_calls': result.get('model_calls', [])})
        return records

    def get_embedding(self, key):
        return self.get_embeddings([key]).get(key)

    def get_embeddings(self, keys):
        """One connection and bounded SQL batches instead of one connection per chunk."""
        keys = list(dict.fromkeys(keys))
        values = {}
        with self.db() as db:
            for start in range(0, len(keys), 500):
                batch = keys[start:start + 500]
                marks = ','.join('?' for _ in batch)
                for row in db.execute('SELECT key,vector FROM embeddings WHERE key IN (' + marks + ')', batch):
                    try: values[row['key']] = json.loads(row['vector'])
                    except (ValueError, TypeError): values[row['key']] = None
        return values

    def put_embeddings(self, records):
        with self.db() as db:
            db.executemany('INSERT OR REPLACE INTO embeddings VALUES(?,?)', [(key, json.dumps(vector)) for key, vector in records])
