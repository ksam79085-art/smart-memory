import fs from 'fs';
import path from 'path';
import crypto from 'crypto';
import readline from 'readline';
import { EventEmitter } from 'events';

// ==========================================
// 1. CONFIG & OBSERVABILITY / TRACING
// ==========================================
const CONFIG = {
  dbFile: './smart_memory_v2.enc.json',
  backupDir: './backups',
  auditLogFile: './audit_log.jsonl',
  encryptionKey: crypto.createHash('sha256').update(process.env.MEMORY_SECRET || 'local-dev-secret-key').digest(),
  geminiModel: 'gemini-3.5-flash-lite',
  apiKey: process.env.GEMINI_API_KEY || 'AQ.Ab8RN6J4azLSYyTPSfYh-hKToRTsVU15dsltroclbi091Ph64A',
  maxContextChars: 4000,
  shortTermLimit: 6,
  offlineOllamaUrl: process.env.OLLAMA_URL || '' // e.g., http://localhost:11434/api/generate
};

if (!fs.existsSync(CONFIG.backupDir)) fs.mkdirSync(CONFIG.backupDir, { recursive: true });

class Tracer {
  static log(event, data = {}) {
    const entry = { ts: new Date().toISOString(), event, ...data };
    console.log(`\x1b[90m[TRACE] ${event} | ${JSON.stringify(data)}\x1b[0m`);
    return entry;
  }
}

// ==========================================
// 2. ENCRYPTION (AES-256-GCM)
// ==========================================
const CryptoLayer = {
  encrypt(text) {
    const iv = crypto.randomBytes(12);
    const cipher = crypto.createCipheriv('aes-256-gcm', CONFIG.encryptionKey, iv);
    const enc = Buffer.concat([cipher.update(text, 'utf8'), cipher.final()]);
    const tag = cipher.getAuthTag();
    return `${iv.toString('hex')}:${tag.toString('hex')}:${enc.toString('hex')}`;
  },
  decrypt(payload) {
    const [ivHex, tagHex, encHex] = payload.split(':');
    const decipher = crypto.createDecipheriv('aes-256-gcm', CONFIG.encryptionKey, Buffer.from(ivHex, 'hex'));
    decipher.setAuthTag(Buffer.from(tagHex, 'hex'));
    return Buffer.concat([decipher.update(Buffer.from(encHex, 'hex')), decipher.final()]).toString('utf8');
  }
};

// ==========================================
// 3. PLUGGABLE STORAGE + BACKUP + AUDIT
// ==========================================
class SmartMemoryEngine extends EventEmitter {
  constructor(namespace = 'default') {
    super();
    this.namespace = namespace;
    this.shortTermBuffer = [];
    this.store = this._load();
    this._ensureNamespace(namespace);
    this._registerDefaultHooks();
  }

  _defaultData() {
    return {
      namespaces: {
        default: {
          pinnedRules: [
            'Sirf Python use karo, no paid APIs',
            'Always keep answers concise'
          ],
          memories: []
        }
      }
    };
  }

  _load() {
    if (!fs.existsSync(CONFIG.dbFile)) return this._defaultData();
    try {
      const raw = fs.readFileSync(CONFIG.dbFile, 'utf8');
      return JSON.parse(CryptoLayer.decrypt(raw));
    } catch {
      Tracer.log('storage_decrypt_fallback', { reason: 'Starting fresh store' });
      return this._defaultData();
    }
  }

  _save() {
    const encrypted = CryptoLayer.encrypt(JSON.stringify(this.store, null, 2));
    fs.writeFileSync(CONFIG.dbFile, encrypted, 'utf8');
    // Automated Backup
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 16);
    fs.writeFileSync(path.join(CONFIG.backupDir, `backup_${stamp}.enc`), encrypted, 'utf8');
  }

  _audit(action, details) {
    const line = JSON.stringify({ ts: new Date().toISOString(), ns: this.namespace, action, details });
    fs.appendFileSync(CONFIG.auditLogFile, line + '\n', 'utf8');
  }

  _ensureNamespace(ns) {
    if (!this.store.namespaces[ns]) {
      this.store.namespaces[ns] = { pinnedRules: [], memories: [] };
      this._save();
    }
  }

  _registerDefaultHooks() {
    this.on('memory:saved', (m) => Tracer.log('hook:onSave', { id: m.id, ns: this.namespace }));
    this.on('memory:retrieved', (count) => Tracer.log('hook:onRetrieve', { count, ns: this.namespace }));
    this.on('memory:deleted', (id) => Tracer.log('hook:onDelete', { id, ns: this.namespace }));
  }

  // Hybrid Search (Keyword + Local Token Overlap)
  _score(query, text) {
    const qTokens = new Set(query.toLowerCase().split(/\W+/).filter(Boolean));
    const tTokens = new Set(text.toLowerCase().split(/\W+/).filter(Boolean));
    if (!qTokens.size || !tTokens.size) return 0;
    let hits = 0;
    for (const w of qTokens) if (tTokens.has(w)) hits++;
    return hits / Math.sqrt(qTokens.size * tTokens.size);
  }

  addMemory(text, type = 'fact') {
    const nsData = this.store.namespaces[this.namespace];
    const item = { id: crypto.randomBytes(4).toString('hex'), type, text, ts: Date.now() };
    if (type === 'rule') nsData.pinnedRules.push(text);
    else nsData.memories.push(item);
    this._save();
    this._audit('ADD', item);
    this.emit('memory:saved', item);
    return item;
  }

  deleteMemory(id) {
    const nsData = this.store.namespaces[this.namespace];
    const before = nsData.memories.length;
    nsData.memories = nsData.memories.filter((m) => m.id !== id);
    if (nsData.memories.length < before) {
      this._save();
      this._audit('DELETE', { id });
      this.emit('memory:deleted', id);
      return true;
    }
    return false;
  }

  // Pre-Deterministic Check + Hybrid Retrieval + Context Budget
  buildContext(query) {
    const nsData = this.store.namespaces[this.namespace];
    const rulesBlock = nsData.pinnedRules.map((r) => `- ${r}`).join('\n');

    const scored = nsData.memories
      .map((m) => ({ ...m, score: this._score(query, m.text) }))
      .filter((m) => m.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 5);

    this.emit('memory:retrieved', scored.length);

    let memBlock = scored.map((m) => `[${m.id}] ${m.text}`).join('\n');
    let bufferBlock = this.shortTermBuffer.map((b) => `${b.role}: ${b.text}`).join('\n');

    // Dynamic Context-Window Budget
    const combined = `PINNED RULES:\n${rulesBlock}\n\nRELEVANT MEMORY:\n${memBlock || '(none)'}\n\nRECENT CHAT:\n${bufferBlock || '(none)'}`;
    return combined.slice(0, CONFIG.maxContextChars);
  }

  pushTurn(role, text) {
    this.shortTermBuffer.push({ role, text });
    if (this.shortTermBuffer.length > CONFIG.shortTermLimit) {
      this.shortTermBuffer.shift();
    }
  }
}

// ==========================================
// 4. LLM CALLER (Gemini + Ollama Offline + Fallback)
// ==========================================
async function callLLM(systemContext, userQuery) {
  const start = Date.now();
  const prompt = `${systemContext}\n\nUSER: ${userQuery}\nASSISTANT:`;

  // Offline Ollama Mode
  if (CONFIG.offlineOllamaUrl) {
    const res = await fetch(CONFIG.offlineOllamaUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: 'qwen3.5:9b', prompt, stream: false })
    });
    const data = await res.json();
    Tracer.log('llm_latency', { ms: Date.now() - start, provider: 'ollama' });
    return data.response || '[Fallback: Empty Ollama response]';
  }

  // Gemini API
  if (!CONFIG.apiKey) {
    return '[Fallback] GEMINI_API_KEY set nahi hai.';
  }
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${CONFIG.geminiModel}:generateContent?key=${CONFIG.apiKey}`;
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }] })
  });
  const data = await res.json();
  const ms = Date.now() - start;
  Tracer.log('llm_latency', { ms, provider: 'gemini', model: CONFIG.geminiModel });

  if (data.error) return `[Fallback API Error]: ${data.error.message}`;
  const text = data.candidates?.[0]?.content?.parts?.[0]?.text;
  return text ? text.trim() : '[Fallback: Unexpected response format]';
}

// ==========================================
// 5. CLI INTERFACE
// ==========================================
let engine = new SmartMemoryEngine('default');
const rl = readline.createInterface({ input: process.stdin, output: process.stdout });

console.log('\n=== Smart Memory Engine v2.0 (Encrypted + Hybrid + Tracing) ===');
console.log('Commands: /save <fact> | /rule <rule> | /del <id> | /ns <name> | /mem | /exit\n');

function ask() {
  rl.question(`[${engine.namespace}] You: `, async (input) => {
    const line = input.trim();
    if (!line) return ask();
    if (line === '/exit' || line === 'exit') return rl.close();

    // Deterministic Local Commands
    if (line.startsWith('/save ')) {
      const m = engine.addMemory(line.slice(6).trim(), 'fact');
      console.log(`Saved [${m.id}]\n`);
      return ask();
    }
    if (line.startsWith('/rule ')) {
      engine.addMemory(line.slice(6).trim(), 'rule');
      console.log('Pinned rule added.\n');
      return ask();
    }
    if (line.startsWith('/del ')) {
      const ok = engine.deleteMemory(line.slice(5).trim());
      console.log(ok ? 'Deleted.\n' : 'ID not found.\n');
      return ask();
    }
    if (line.startsWith('/ns ')) {
      engine = new SmartMemoryEngine(line.slice(4).trim());
      console.log(`Switched namespace to: ${engine.namespace}\n`);
      return ask();
    }
    if (line === '/mem') {
      console.log(JSON.stringify(engine.store.namespaces[engine.namespace], null, 2), '\n');
      return ask();
    }

    // Normal Chat Turn
    const ctx = engine.buildContext(line);
    const reply = await callLLM(ctx, line);
    engine.pushTurn('User', line);
    engine.pushTurn('Assistant', reply);
    console.log(`\nGemini: ${reply}\n`);
    ask();
  });
}

ask();
