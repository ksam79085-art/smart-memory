import fs from "node:fs";
import readline from "node:readline";

const API_KEY = process.env.GEMINI_API_KEY;
if (!API_KEY) {
  console.error("Error: GEMINI_API_KEY set nahi hai!");
  process.exit(1);
}

function loadMemoryContext() {
  try {
    const db = JSON.parse(fs.readFileSync("./test_memory_db.json", "utf8"));
    const rules = (db.pinnedConstraints || [])
      .map(([, val]) => `- ${val.rule}`)
      .join("\n");
    return `Pinned Rules:\n${rules}\n`;
  } catch {
    return "";
  }
}

async function askGemini(userMessage) {
  const memory = loadMemoryContext();
  const url = `https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key=${API_KEY}`;

  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      system_instruction: {
        parts: [{ text: `You are a helpful AI assistant. Follow these user memories strictly:\n${memory}` }]
      },
      contents: [{ role: "user", parts: [{ text: userMessage }] }]
    })
  });

  const data = await res.json();
  if (data.error) return `API Error: ${data.error.message}`;
  return data.candidates?.[0]?.content?.parts?.[0]?.text || "No response";
}

const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
console.log("Gemini + Smart Memory ready! (Band karne ke liye 'exit' likho)\n");

function prompt() {
  rl.question("You: ", async (input) => {
    if (input.trim().toLowerCase() === "exit") return rl.close();
    const reply = await askGemini(input);
    console.log(`\nGemini: ${reply}\n`);
    prompt();
  });
}
prompt();
