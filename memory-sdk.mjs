import fs from "node:fs";
import crypto from "node:crypto";

// ============================================================
// Utilities: Tokenization, Local Vector Embeddings & Similarity
// ============================================================

const STOP_WORDS = new Set([
  "the", "is", "are", "am", "was", "were", "a", "an", "and", "or", "to", "in",
  "of", "for", "on", "with", "at", "by", "from", "this", "that", "it", "my",
  "your", "about", "me", "hai", "hain", "ho", "hoon", "ko", "ka", "ki", "ke",
  "mein", "se", "ne", "par", "pe", "kya", "mera", "meri", "mere", "tum", "main",
  "ye", "yeh", "wo", "woh", "bhi", "toh", "aur", "ek", "liye", "batao", "karo",
  "है", "हैं", "को", "का", "की", "के", "में", "से", "पर", "और", "एक", "यह", "वह", "मैं"
]);

function estimateTokens(text = "") {
  return Math.ceil(text.length / 4);
}

function normalizeText(text = "") {
  return text.toLowerCase().trim().replace(/\s+/g, " ");
}

function tokenize(text = "") {
  // Supports English + Hindi/Devanagari (including matras \p{M})
  const matches = text.toLowerCase().match(/[\p{L}\p{M}\p{N}]+/gu) || [];
  return matches.filter((t) => t.length > 1 && !STOP_WORDS.has(t));
}

function fnv1aHash(str) {
  let hash = 0x811c9dc5;
  for (let i = 0; i < str.length; i++) {
    hash ^= str.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

// Local deterministic L2-normalized embedding (zero API cost for testing)
// Replace via constructor option `embedFn` for OpenAI/Ollama/Gemini embeddings
function localEmbed(text, dims = 128) {
  const vec = new Float64Array(dims);
  const tokens = tokenize(text);

  for (const token of tokens) {
    // Full word feature
    const h = fnv1aHash(token);
    const sign = (h & 1) === 0 ? 1 : -1;
    vec[h % dims] += sign * 1.5;

    // Character 3-grams for partial/typo matching (e.g., "memory" <-> "MemoryLayer")
    if (token.length >= 3) {
      for (let i = 0; i <= token.length - 3; i++) {
        const gram = token.slice(i, i + 3);
        const gh = fnv1aHash("g:" + gram);
        const gSign = (gh & 1) === 0 ? 1 : -1;
        vec[gh % dims] += gSign * 0.45;
      }
    }
  }

  let norm = 0;
  for (let i = 0; i < dims; i++) norm += vec[i] * vec[i];
  norm = Math.sqrt(norm);
  if (norm === 0) return Array.from(vec);
  return Array.from(vec, (v) => Number((v / norm).toFixed(6)));
}

function cosineSimilarity(a, b) {
  if (!a || !b || a.length !== b.length) return 0;
  let dot = 0;
  let normA = 0;
  let normB = 0;
  for (let i = 0; i < a.length; i++) {
    dot += a[i] * b[i];
    normA += a[i] * a[i];
    normB += b[i] * b[i];
  }
  if (normA === 0 || normB === 0) return 0;
  return dot / (Math.sqrt(normA) * Math.sqrt(normB));
}

function makeId(prefix = "mem") {
  return `${prefix}_${crypto.randomBytes(4).toString("hex")}`;
}

// ============================================================
// 1. Extraction & Triples Engine
// ============================================================

export class ExtractionEngine {
  constructor(options = {}) {
    // Optional async hook: (text, role) => ({ constraints: [], triples: [] })
    this.customExtractor = options.customExtractor || null;
  }

  async extract(text, role = "user") {
    if (this.customExtractor) {
      return this.customExtractor(text, role);
    }

    const sentences = text
      .split(/[.!?\n]+/)
      .map((s) => s.trim())
      .filter((s) => s.length > 2);

    const constraints = [];
    const triples = [];

    for (const sentence of sentences) {
      // Detect hard constraints / permanent rules
      const isConstraint =
        /\b(sirf|only|always|hamesha|never|kabhi\s*mat|must|strictly|do not|don't|no paid)\b/i.test(sentence) ||
        /(सिर्फ|हमेशा|कभी\s*मत|कभी\s*नहीं|ज़रूर|बिल्कुल\s*नहीं)/u.test(sentence);

      if (role === "user" && isConstraint) {
        constraints.push(sentence);
      }

      // Extract semantic triples (Subject - Predicate - Object)
      let matched = false;

      const patterns = [
        {
          re: /\b(?:my name is|i am called|mera naam)\s+([^,]+?)(?:\s+hai)?$/i,
          map: (m) => ({ subject: "user", predicate: "name", object: m[1].trim(), topic: "profile", priority: 0.95 })
        },
        {
          re: /\b(?:i live in)\s+([^,]+)$/i,
          map: (m) => ({ subject: "user", predicate: "location", object: m[1].trim(), topic: "profile", priority: 0.85 })
        },
        {
          re: /\b(?:main)\s+([^,]+?)\s+mein\s+rehta/i,
          map: (m) => ({ subject: "user", predicate: "location", object: m[1].trim(), topic: "profile", priority: 0.85 })
        },
        {
          re: /\b(?:my\s+)?project\s+(?:name\s+)?is\s+([^,]+)$/i,
          map: (m) => ({ subject: "project", predicate: "focus", object: m[1].trim(), topic: "project", priority: 0.92 })
        },
        {
          re: /\b(?:working on|building)\s+([^,]+)$/i,
          map: (m) => ({ subject: "project", predicate: "focus", object: m[1].trim(), topic: "project", priority: 0.90 })
        },
        {
          re: /\b(?:i\s+use|using)\s+([^,]+)$/i,
          map: (m) => ({ subject: "user", predicate: "uses", object: m[1].trim(), topic: "stack", priority: 0.85 })
        },
        {
          re: /\b(?:i\s+prefer|prefer)\s+([^,]+)$/i,
          map: (m) => ({ subject: "user", predicate: "prefers", object: m[1].trim(), topic: "preference", priority: 0.88 })
        }
      ];

      for (const { re, map } of patterns) {
        const m = sentence.match(re);
        if (m) {
          triples.push({ ...map(m), rawText: sentence });
          matched = true;
          break;
        }
      }

      if (!matched && role === "user" && !sentence.endsWith("?")) {
        const isSmallTalkNoise =
          /\b(lunch|dinner|breakfast|khaya|khana|weather|mausam|chai|coffee|hello|hi|hey|bye|thanks|shukriya)\b/i.test(sentence);

        triples.push({
          subject: "context",
          predicate: isSmallTalkNoise ? "chitchat" : "note",
          object: sentence,
          topic: isSmallTalkNoise ? "noise" : "general",
          priority: isSmallTalkNoise ? 0.12 : (isConstraint ? 0.78 : 0.45),
          rawText: sentence
        });
      }
    }

    return { constraints, triples };
  }
}

// ============================================================
// 2. Dual-Store Indexing (Vector Triples + Fast Summary Store)
// ============================================================

const SINGLE_VALUE_PREDICATES = new Set(["name", "location", "focus", "budget", "deadline"]);

export class DualStore {
  constructor(options = {}) {
    this.storagePath = options.storagePath || "./smart_memory_db.json";
    this.embedFn = options.embedFn || (async (text) => localEmbed(text, 128));

    // Store A: Indexed Semantic Triples with Vector Embeddings
    this.triples = [];

    // Store B: Fast Summary & Raw Episodic Log Store
    this.summaryStore = {
      rollingSummary: "",
      episodicLogs: []
    };

    // Dedicated store for Pinned Hard Constraints (never left to vector search)
    this.pinnedConstraints = new Map();
  }

  buildTripleKey(subject, predicate, object) {
    const s = normalizeText(subject);
    const p = normalizeText(predicate);
    if (SINGLE_VALUE_PREDICATES.has(p)) {
      return `${s}::${p}`; // Overwrites old value (avoids Delhi vs Noida conflict)
    }
    return `${s}::${p}::${normalizeText(object)}`;
  }

  async upsertTriple(triple, timestamp = Date.now()) {
    const key = this.buildTripleKey(triple.subject, triple.predicate, triple.object);
    const embedText = `${triple.subject} ${triple.predicate} ${triple.object} ${triple.rawText || ""}`;
    const embedding = await this.embedFn(embedText);

    const existing = this.triples.find((t) => t.key === key);
    if (existing) {
      // Deduplicate & update stale value
      existing.object = triple.object;
      existing.rawText = triple.rawText || existing.rawText;
      existing.topic = triple.topic || existing.topic;
      existing.priority = Math.max(existing.priority, triple.priority ?? 0.5);
      existing.embedding = embedding;
      existing.updatedAt = timestamp;
      existing.updateCount = (existing.updateCount || 1) + 1;
      return { action: "updated", entry: existing };
    }

    const entry = {
      id: makeId("trp"),
      key,
      subject: triple.subject,
      predicate: triple.predicate,
      object: triple.object,
      rawText: triple.rawText || `${triple.subject} ${triple.predicate} ${triple.object}`,
      topic: triple.topic || "general",
      priority: triple.priority ?? 0.5,
      embedding,
      createdAt: timestamp,
      updatedAt: timestamp,
      lastAccessedAt: timestamp,
      accessCount: 0,
      updateCount: 1,
      pinned: Boolean(triple.pinned)
    };

    this.triples.push(entry);
    return { action: "inserted", entry };
  }

  addEpisodicLog(role, content, timestamp = Date.now()) {
    this.summaryStore.episodicLogs.push({
      id: makeId("epi"),
      role,
      content,
      timestamp
    });
  }

  save() {
    const payload = {
      triples: this.triples,
      summaryStore: this.summaryStore,
      pinnedConstraints: Array.from(this.pinnedConstraints.entries())
    };
    fs.writeFileSync(this.storagePath, JSON.stringify(payload, null, 2), "utf8");
  }

  load() {
    if (!fs.existsSync(this.storagePath)) return false;
    const raw = JSON.parse(fs.readFileSync(this.storagePath, "utf8"));
    this.triples = raw.triples || [];
    this.summaryStore = raw.summaryStore || { rollingSummary: "", episodicLogs: [] };
    this.pinnedConstraints = new Map(raw.pinnedConstraints || []);
    return true;
  }
}

// ============================================================
// 3. Constraint Pinning Layer
// ============================================================

export class ConstraintPinningLayer {
  constructor(store) {
    this.store = store;
  }

  pin(ruleText, timestamp = Date.now()) {
    const key = normalizeText(ruleText);
    if (!this.store.pinnedConstraints.has(key)) {
      this.store.pinnedConstraints.set(key, {
        id: makeId("pin"),
        rule: ruleText.trim(),
        createdAt: timestamp
      });
    }
    return this.store.pinnedConstraints.get(key);
  }

  unpin(ruleId) {
    for (const [k, v] of this.store.pinnedConstraints.entries()) {
      if (v.id === ruleId) {
        this.store.pinnedConstraints.delete(k);
        return true;
      }
    }
    return false;
  }

  renderBlock() {
    if (this.store.pinnedConstraints.size === 0) return "";
    const lines = Array.from(this.store.pinnedConstraints.values()).map((c) => `- ${c.rule}`);
    return `### PINNED CONSTRAINTS (ALWAYS FOLLOW)\n${lines.join("\n")}`;
  }
}

// ============================================================
// 4. Scoring & Noise Filtering Layer
// ============================================================

export class ScoringFilter {
  constructor(options = {}) {
    this.weights = {
      relevance: 0.50,
      recency: 0.25,
      priority: 0.18,
      usage: 0.07,
      ...(options.weights || {})
    };
    this.halfLifeDays = options.halfLifeDays ?? 14;
    this.minRelevance = options.minRelevance ?? 0.08;
    this.minScore = options.minScore ?? 0.24;
    this.topK = options.topK ?? 6;
    this.maxMemoryTokens = options.maxMemoryTokens ?? 220;
  }

  recencyScore(timestamp, now = Date.now()) {
    const ageDays = Math.max(0, (now - timestamp) / (1000 * 60 * 60 * 24));
    return Math.exp((-Math.LN2 * ageDays) / this.halfLifeDays);
  }

  select(triples, queryEmbedding, now = Date.now()) {
    const scored = [];
    let noiseDropped = 0;

    for (const t of triples) {
      const relevance = Math.max(0, cosineSimilarity(queryEmbedding, t.embedding));
      const recency = this.recencyScore(t.updatedAt, now);
      const priority = Math.max(0, Math.min(1, t.priority));
      const usage = Math.min(1, Math.log1p(t.accessCount || 0) / 3);

      const finalScore =
        this.weights.relevance * relevance +
        this.weights.recency * recency +
        this.weights.priority * priority +
        this.weights.usage * usage;

      // Hard relevance gate stops high-priority unrelated facts from leaking in
      if (relevance < this.minRelevance || finalScore < this.minScore) {
        noiseDropped++;
        continue;
      }

      scored.push({
        triple: t,
        scores: {
          final: Number(finalScore.toFixed(3)),
          relevance: Number(relevance.toFixed(3)),
          recency: Number(recency.toFixed(3)),
          priority: Number(priority.toFixed(3)),
          usage: Number(usage.toFixed(3))
        }
      });
    }

    scored.sort((a, b) => b.scores.final - a.scores.final);

    const selected = [];
    let usedTokens = 0;

    for (const item of scored) {
      if (selected.length >= this.topK) break;
      const line = `- [${item.triple.topic}] ${item.triple.subject} ${item.triple.predicate}: ${item.triple.object}`;
      const lineTokens = estimateTokens(line);

      if (usedTokens + lineTokens > this.maxMemoryTokens) {
        noiseDropped++;
        continue;
      }

      // Reinforce selected memory (spaced-repetition style)
      item.triple.accessCount = (item.triple.accessCount || 0) + 1;
      item.triple.lastAccessedAt = now;

      selected.push({ ...item, formatted: line });
      usedTokens += lineTokens;
    }

    const overflowDropped = Math.max(0, scored.length - selected.length);
    return { selected, noiseDropped, overflowDropped, usedTokens };
  }
}

// ============================================================
// 5. Periodic Consolidation & Forgetting Engine
// ============================================================

export class ConsolidationEngine {
  constructor(store, scoringFilter, options = {}) {
    this.store = store;
    this.scoringFilter = scoringFilter;
    this.keepRecentLogs = options.keepRecentLogs ?? 4;
    this.forgetThreshold = options.forgetThreshold ?? 0.28;
    this.promoteAccessThreshold = options.promoteAccessThreshold ?? 3;
    this.timer = null;
  }

  consolidate(now = Date.now()) {
    // A. Distill old episodic logs into rolling summary and trim raw buffer
    let logsDistilled = 0;
    if (this.store.summaryStore.episodicLogs.length > this.keepRecentLogs) {
      const cutoff = this.store.summaryStore.episodicLogs.length - this.keepRecentLogs;
      const oldLogs = this.store.summaryStore.episodicLogs.slice(0, cutoff);
      const existingLines = new Set(
        this.store.summaryStore.rollingSummary
          .split("\n")
          .map((l) => l.trim())
          .filter(Boolean)
      );

      for (const log of oldLogs) {
        if (log.role === "user" && log.content.length > 10) {
          const distilled = `• ${log.content.slice(0, 90)}`;
          if (!existingLines.has(distilled)) {
            existingLines.add(distilled);
            logsDistilled++;
          }
        }
      }

      // Cap rolling summary to latest 8 concise lines to avoid bloat
      this.store.summaryStore.rollingSummary = Array.from(existingLines).slice(-8).join("\n");
      this.store.summaryStore.episodicLogs = this.store.summaryStore.episodicLogs.slice(cutoff);
    }

    // B. Promote hot episodic facts -> durable semantic priority, forget stale noise
    const kept = [];
    const forgotten = [];
    let promoted = 0;

    for (const t of this.store.triples) {
      const recency = this.scoringFilter.recencyScore(t.updatedAt, now);
      const usageBoost = Math.min(1, Math.log1p(t.accessCount || 0) / 3);

      // Promote frequently retrieved facts
      if ((t.accessCount || 0) >= this.promoteAccessThreshold && t.priority < 0.9) {
        t.priority = Number(Math.min(0.95, t.priority + 0.1).toFixed(2));
        promoted++;
      }

      const retention = 0.5 * recency + 0.5 * Math.max(t.priority, usageBoost);

      if (!t.pinned && retention < this.forgetThreshold) {
        forgotten.push({
          key: t.key,
          object: t.object,
          retention: Number(retention.toFixed(3))
        });
      } else {
        kept.push(t);
      }
    }

    this.store.triples = kept;

    return { logsDistilled, promoted, forgottenCount: forgotten.length, forgotten };
  }

  startAuto(intervalMs = 60_000) {
    if (this.timer) return;
    this.timer = setInterval(() => {
      this.consolidate();
      this.store.save();
    }, intervalMs);
  }

  stopAuto() {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }
}

// ============================================================
// SDK Wrapper: Plugs in front of ANY LLM (OpenAI / Gemini / Ollama)
// ============================================================

export class SmartMemorySDK {
  constructor(options = {}) {
    this.store = new DualStore(options);
    this.extractor = new ExtractionEngine(options);
    this.pinner = new ConstraintPinningLayer(this.store);
    this.filter = new ScoringFilter(options.scoring);
    this.consolidator = new ConsolidationEngine(this.store, this.filter, options.consolidation);
    this.autoConsolidateAtLogs = options.autoConsolidateAtLogs ?? 20;

    if (options.autoLoad !== false) {
      this.store.load();
    }
  }

  async ingest(role, content, timestamp = Date.now()) {
    this.store.addEpisodicLog(role, content, timestamp);
    const { constraints, triples } = await this.extractor.extract(content, role);

    const pinnedAdded = constraints.map((rule) => this.pinner.pin(rule, timestamp));
    const tripleResults = [];
    for (const triple of triples) {
      tripleResults.push(await this.store.upsertTriple(triple, timestamp));
    }

    if (this.store.summaryStore.episodicLogs.length >= this.autoConsolidateAtLogs) {
      this.consolidator.consolidate(timestamp);
    }

    return { pinnedAdded, tripleResults };
  }

  async buildPrompt(userQuery, baseSystemPrompt = "You are a helpful AI assistant.", now = Date.now()) {
    const queryEmbedding = await this.store.embedFn(userQuery);
    const { selected, noiseDropped, usedTokens } = this.filter.select(
      this.store.triples,
      queryEmbedding,
      now
    );

    const sections = [baseSystemPrompt];

    const pinnedBlock = this.pinner.renderBlock();
    if (pinnedBlock) sections.push(pinnedBlock);

    if (selected.length > 0) {
      sections.push(
        `### RELEVANT MEMORIES\n${selected.map((s) => s.formatted).join("\n")}`
      );
    }

    if (this.store.summaryStore.rollingSummary) {
      sections.push(`### CONVERSATION SUMMARY\n${this.store.summaryStore.rollingSummary}`);
    }

    const systemPrompt = sections.join("\n\n");

    return {
      systemPrompt,
      userQuery,
      stats: {
        pinnedCount: this.store.pinnedConstraints.size,
        memoriesInjected: selected.length,
        noiseDropped,
        memoryTokens: usedTokens,
        selectedDetails: selected.map((s) => ({
          fact: s.formatted,
          scores: s.scores
        }))
      }
    };
  }

  // Middleware wrapper: intercepts LLM call, injects memory, then ingests turn asynchronously
  async wrapLLM(userQuery, llmCallback, baseSystemPrompt) {
    const packet = await this.buildPrompt(userQuery, baseSystemPrompt);
    const assistantReply = await llmCallback(packet.systemPrompt, packet.userQuery);

    // Async background save
    Promise.all([
      this.ingest("user", userQuery),
      this.ingest("assistant", assistantReply)
    ]).then(() => this.store.save());

    return { reply: assistantReply, debug: packet.stats };
  }

  save() {
    this.store.save();
  }

  getStats() {
    return {
      pinnedConstraints: this.store.pinnedConstraints.size,
      totalTriples: this.store.triples.length,
      episodicLogsBuffered: this.store.summaryStore.episodicLogs.length,
      summaryLines: this.store.summaryStore.rollingSummary
        ? this.store.summaryStore.rollingSummary.split("\n").length
        : 0
    };
  }
}

// ============================================================
// Built-in Self Test (runs with: node memory-sdk.mjs)
// ============================================================

async function runDemo() {
  const dbPath = "./test_memory_db.json";
  if (fs.existsSync(dbPath)) fs.unlinkSync(dbPath);

  const mem = new SmartMemorySDK({ storagePath: dbPath, autoLoad: false });
  const DAY = 24 * 60 * 60 * 1000;
  const now = Date.now();

  console.log("=== 1. Purani aur Nayi Baatein Ingest ho rahi hain ===");
  // 30 days ago (facts + noise + old city)
  await mem.ingest("user", "I live in Delhi", now - 30 * DAY);
  await mem.ingest("user", "I use Python", now - 30 * DAY);
  await mem.ingest("user", "Aaj lunch mein dal chawal khaya", now - 30 * DAY);
  await mem.ingest("user", "Weather kaafi accha tha aaj", now - 30 * DAY);

  // 15 days ago (hard constraints + project details)
  await mem.ingest("user", "Sirf Python use karo, no paid APIs", now - 15 * DAY);
  await mem.ingest("user", "Always keep answers concise", now - 15 * DAY);
  await mem.ingest("user", "My project name is MemoryLayer", now - 15 * DAY);
  await mem.ingest("user", "I prefer local embeddings", now - 15 * DAY);

  // Today (updates old location Delhi -> Noida, proves deduplication!)
  await mem.ingest("user", "I live in Noida", now);
  await mem.ingest("user", "I use Node.js for CLI testing", now);

  console.log("Before Consolidation Stats:", mem.getStats());

  console.log("\n=== 2. Query ke liye Optimized Prompt Build ===");
  const promptPacket = await mem.buildPrompt(
    "Mere project ke liye Python memory setup aur mera location batao",
    "You are a sharp AI coding assistant.",
    now
  );

  console.log("\n--- FINAL PROMPT SENT TO MODEL ---");
  console.log(promptPacket.systemPrompt);
  console.log("\n--- SCORING & FILTER DEBUG ---");
  console.dir(promptPacket.stats, { depth: null });

  console.log("\n=== 3. Consolidation & Forgetting Job Run ===");
  const cleanup = mem.consolidator.consolidate(now);
  mem.save();

  console.log("Cleanup Report:", cleanup);
  console.log("After Consolidation Stats:", mem.getStats());
  console.log(`\nMemory DB saved to: ${dbPath}`);
}

runDemo();
