"use strict";
// Fixed synthetic fixture. No network, persistence, uploads, tokens, or production objects.
(() => {
  const $ = id => document.getElementById(id);
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  const steps = [
    ["Save", "Save a memory", "Save a project name and favorite color in the fictional Northstar namespace.", "Save sample memories"],
    ["Search", "Find a saved fact", "Search the fictional records for the favorite color.", "Search for favorite color"],
    ["Update", "Update a preference", "Change Blue to Green while keeping the earlier version.", "Update to Green"],
    ["History", "Inspect version history", "Compare the previous value with the active value.", "View history"],
    ["Undo", "Preview an undo", "Preview restoring the earlier color. The active record stays Green until a real confirmation.", "Preview undo"],
    ["Delete", "Preview selective deletion", "Preview deleting the favorite-color version chain while preserving the project name. No records are removed.", "Preview deletion"],
    ["Handoff", "Carry context to Claude", "Preview a portable, redacted bundle of selected fictional facts. No message is sent to either assistant.", "Create handoff preview"]
  ];
  let current, done, memory, handoff;
  const format = v => JSON.stringify(v, null, 2);
  function reset() {
    current = 0; done = 0; memory = []; handoff = null;
    $("result").replaceChildren(node("p", "Your action result will appear here.", "quiet"));
    $("action-status").textContent = ""; $("toast").hidden = true;
    render();
  }
  function render() {
    $("steps").replaceChildren(...steps.map((s, i) => {
      const item = node("li", undefined, "step" + (i < done ? " done" : ""));
      if (i === current && done < 7) item.setAttribute("aria-current", "step");
      item.append(node("span", i < done ? "✓" : String(i + 1)), node("span", s[0]));
      return item;
    }));
    $("progress").value = done;
    $("progress-text").textContent = done === 7 ? "Demo complete" : "Step " + (current + 1) + " of 7";
    $("complete-count").textContent = done + " complete";
    $("step-title").textContent = done === 7 ? "All seven previews complete." : steps[current][1];
    $("step-description").textContent = done === 7 ? "Try again, copy the simulated handoff, or read the real connection guide." : steps[current][2];
    $("run").textContent = steps[current][3]; $("run").hidden = done === 7 || done > current;
    $("next").hidden = done === 7 || done <= current;
    $("copy-handoff").hidden = handoff === null;
    $("records").replaceChildren(...(memory.length ? memory.map(m => {
      const card = node("div", undefined, "record");
      card.append(node("span", m.name, "record-title"), node("b", m.versions.at(-1)), node("span", "v" + m.versions.length + " · active", "tag"));
      return card;
    }) : [node("p", "No fictional facts yet.", "quiet")]));
  }
  function result(title, lines, data) {
    const elems = [node("p", title, "result-title"), ...lines.map(s => node("p", s))];
    if (data !== undefined) elems.push(node("pre", format(data)));
    $("result").replaceChildren(...elems);
  }
  $("run").addEventListener("click", () => {
    if (done !== current || current >= steps.length) return;
    switch (current) {
      case 0:
        memory = [{name:"Project name", versions:["Northstar"]},{name:"Favorite color",versions:["Blue"]}];
        result("Two sample records saved", ["Project name = Northstar", "Favorite color = Blue", "2 fictional records · version 1"]);
        break;
      case 1:
        result("1 matching fictional record", memory.filter(m => m.name === "Favorite color").map(m => m.name + " = " + m.versions.at(-1)));
        break;
      case 2:
        memory.find(m => m.name === "Favorite color").versions.push("Green");
        result("Preference updated", ["Previous: Blue (v1)", "Current: Green (v2)", "Project name was unchanged."]);
        break;
      case 3:
        result("Version timeline", ["v1 · Blue · superseded", "v2 · Green · active"]);
        break;
      case 4:
        result("Undo preview · no change committed", ["Would restore Blue as a new version.", "Current value remains Green (v2)."]);
        break;
      case 5:
        result("Deletion preview · no deletion committed", ["Would remove 2 versions of Favorite color.", "Would preserve Project name: Northstar.", "Both records are still active in this simulation."]);
        break;
      case 6:
        handoff = {demo:true, simulation:"browser-local", from:"ChatGPT", to:"Claude", namespace:"northstar-demo", memories:memory.map(m=>({name:m.name,value:m.versions.at(-1),version:m.versions.length})), example_contact:"[EMAIL]", note:"Fictional contact hidden; manual review required before real import."};
        result("Portable JSON preview · nothing sent", ["Northstar and Green selected; fictional address redacted."], handoff);
        break;
    }
    done += 1; render(); $("action-status").textContent = "Simulated ✓";
    if (done === 7) $("copy-handoff").focus(); else $("next").focus();
  });
  $("next").addEventListener("click", () => {
    if (done === current + 1 && done < steps.length) {
      current += 1;
      $("result").replaceChildren(node("p", "Ready for the next simulation.", "quiet"));
      $("action-status").textContent = ""; render();
      $("run").focus();
    }
  });
  $("reset").addEventListener("click", reset);
  async function copy(text) {
    const toast = $("toast");
    try {
      await navigator.clipboard.writeText(text);
      toast.textContent = "Copied to clipboard.";
    } catch {
      toast.textContent = "Clipboard unavailable. Select and copy the displayed text manually.";
    }
    toast.hidden = false;
  }
  $("copy-endpoint").addEventListener("click", () => copy($("endpoint").textContent));
  $("copy-config").addEventListener("click", () => copy($("oauth-config").textContent));
  $("copy-handoff").addEventListener("click", () => { if (handoff) copy(format(handoff)); });
  reset();
})();
