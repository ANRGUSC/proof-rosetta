"use strict";
(() => {
  const inventory = document.querySelector("#claim-inventory");
  const rows = Array.from(document.querySelectorAll("#claim-inventory li[data-claim]"));
  const controls = inventory?.querySelector("#inventory-controls");
  let refreshActive = () => {};
  if (controls) {
    // Search locally in static builds too. Activity text is deliberately excluded.
    const query = controls.querySelector("#inventory-query");
    const filter = controls.querySelector("#inventory-filter");
    const count = controls.querySelector("#inventory-count");
    const records = rows.map(row => ({
      row, groups: row.dataset.groups.split(" "),
      text: (row.dataset.claim + " " + row.querySelector("a").textContent).toLowerCase()
    }));
    function narrow() {
      let matches = 0;
      const term = query.value.trim().toLowerCase();
      for (const {row, groups, text} of records) {
        const match = filter.value === "active" ? row.classList.contains("working")
          : !filter.value || groups.includes(filter.value);
        row.hidden = !text.includes(term) || !match;
        if (!row.hidden) matches++;
      }
      count.value = matches + " of " + records.length + " shown";
    }
    if (location.protocol.startsWith("http")) {
      filter.add(new Option("Active now", "active"));
      refreshActive = () => { if (filter.value === "active") narrow(); };
    }
    filter.addEventListener("change", narrow);
    query.addEventListener("input", narrow);
    controls.querySelector("#inventory-reset").onclick = () => {
      query.value = filter.value = "";
      narrow();
      query.focus();
    };
    controls.hidden = false;
    narrow();
  }
  if (!location.protocol.startsWith("http")) return;
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  const feed = (!local && (inventory || document.currentScript).dataset.feed) || "activity.json";
  // A reader lives under proofs/ and resolves activity.json from the atlas root.
  const url = new URL(feed, document.baseURI);
  const github = url.hostname === "api.github.com";
  const interval = github ? 75000 : 5000;
  const phases = {writing:"Writing Lean proof", checking:"Lean check running",
    finished:"Lean check finished", failed:"Lean check failed", paused:"Proof work paused"};
  let events = new Map(), available = true, started = false;
  function display() {
    const now = Date.now()/1000;
    for (const row of inventory ? rows : document.querySelectorAll(".reader-activity")) {
      const span = row.querySelector(".claim-activity");
      const history = events.get(row.dataset.claim) || [];
      const active = history.filter(r => ["writing","checking"].includes(r.phase) && r.expires > now);
      const shown = active.length ? active : history.slice(0,1);
      const parts = shown.map(r => {
        const expired = ["writing","checking"].includes(r.phase) && r.expires <= now;
        const label = expired ? "Activity update expired" : phases[r.phase];
        return label + " · " + r.task + " · " + new Date(1000*r.updated).toLocaleString();
      });
      row.classList.toggle("working", available && active.length > 0);
      const text = !available && (shown.length || row.querySelector(".proof-target"))
        ? "Live activity unavailable" : parts.join("\n");
      if (span.textContent !== text) span.textContent = text;
    }
    refreshActive();
  }
  async function update() {
    try {
      if (!inventory && !document.querySelector(".reader-activity")) return;
      url.searchParams.set("poll", Math.floor(Date.now()/interval));
      const headers = github ? {Accept:"application/vnd.github.raw+json"} : {};
      const res = await fetch(url, {cache:"no-store", headers});
      if (!res.ok) throw Error(res.status);
      const {runs} = await res.json();
      const grouped = new Map();
      for (const r of runs) {
        if (!r || !Object.hasOwn(phases,r.phase) || !Number.isFinite(r.updated) ||
            !Number.isFinite(r.expires) || typeof r.task !== "string") continue;
        if (!grouped.has(r.claim)) grouped.set(r.claim, []);
        grouped.get(r.claim).push(r);
      }
      for (const history of grouped.values()) history.sort((a,b) => b.updated-a.updated);
      events = grouped;
      available = true;
    } catch {
      available = false;
    } finally {
      display();
      setTimeout(update, interval);
    }
  }
  function onView() {
    if (started) display();
    else if (inventory || document.querySelector(".reader-activity")) {
      started = true;
      update();
    }
  }
  if (!inventory) window.addEventListener("hashchange", onView);
  onView();
})();
