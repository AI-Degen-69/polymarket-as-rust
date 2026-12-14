(() => {
  const fixedOrderTables = new Set(["gatesTbl", "chkTbl"]);
  const states = new WeakMap();
  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  let status = document.getElementById("tableSortStatus");
  if (!status) {
    status = document.createElement("span");
    status.id = "tableSortStatus";
    status.className = "dashboard-visually-hidden";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    document.body.append(status);
  }

  function supported(table) {
    if (fixedOrderTables.has(table.id) || !table.tHead || !table.tBodies.length) return false;
    if (table.querySelector("th > .thbtn, th > .sortbtn")) return false;
    const rows = table.tHead.rows;
    return rows.length === 1 && [...rows[0].cells].every(th => th.colSpan === 1 && th.rowSpan === 1);
  }

  function stateFor(table) {
    let state = states.get(table);
    if (!state) {
      state = { index: -1, direction: "ascending", seenRows: new WeakSet() };
      states.set(table, state);
    }
    return state;
  }

  function addSortIcon(button) {
    if (button.querySelector(":scope > .sort-icon")) return;
    const icon = document.createElement("span");
    icon.className = "sort-icon";
    icon.setAttribute("aria-hidden", "true");
    button.append(icon);
  }

  function enhance(table) {
    if (!supported(table)) return;
    const state = stateFor(table);
    [...table.tHead.rows[0].cells].forEach((th, index) => {
      th.scope = "col";
      let button = th.querySelector(":scope > button[data-dashboard-sort]");
      if (!button && !th.querySelector(":scope > button")) {
        button = document.createElement("button");
        button.type = "button";
        button.className = "sortable-head";
        button.setAttribute("aria-description", "Sortable");
        while (th.firstChild) button.append(th.firstChild);
        th.append(button);
      }
      if (button) {
        addSortIcon(button);
        button.dataset.dashboardSort = "true";
        button.dataset.sortIndex = String(index);
        button.setAttribute("aria-description", "Sortable");
      }
    });
    if (state.index >= 0 && [...table.tBodies[0].rows].some(row => !state.seenRows.has(row))) {
      sort(table, state, state.direction, state.index, false);
    }
  }

  function valueOf(row, index) {
    const cell = row.cells[index];
    if (!cell) return null;
    const raw = (cell.dataset.sortValue || cell.dataset.value || cell.textContent || "").trim();
    if (!raw || raw === "—" || raw === "–") return null;
    if (/^\d{4}-\d{2}-\d{2}(?:[T ].*)?$/.test(raw)) {
      const date = Date.parse(raw);
      if (Number.isFinite(date)) return { type: "number", value: date };
    }
    const numeric = raw.replace(/[$€£,%\s]/g, "").replace(/^\+/, "").match(/^([\-−]?)(\d+(?:\.\d+)?)$/);
    if (numeric) {
      const sign = numeric[1] === "-" || numeric[1] === "−" ? -1 : 1;
      return { type: "number", value: sign * Number(numeric[2]) };
    }
    return { type: "text", value: raw };
  }

  function isDefault(row) {
    return row.classList.contains("defaults-row") || !!row.querySelector(".def-badge") ||
      [...row.cells].some(cell => /^DEFAULTS(?:\.json)?$/i.test(cell.textContent.trim()));
  }

  function isSummary(row) { return row.classList.contains("summary-row"); }

  function sort(table, state, direction, index, announce) {
    const tbody = table.tBodies[0];
    const headers = [...table.tHead.rows[0].cells];
    const factor = direction === "ascending" ? 1 : -1;
    const pinned = [...tbody.rows].filter(isDefault);
    const summary = [...tbody.rows].filter(row => !isDefault(row) && isSummary(row));
    const rows = [...tbody.rows].filter(row => !isDefault(row) && !isSummary(row));
    rows.sort((a, b) => {
      const left = valueOf(a, index), right = valueOf(b, index);
      if (left == null && right == null) return 0;
      if (left == null) return 1;
      if (right == null) return -1;
      if (left.type === "number" && right.type === "number") return factor * (left.value - right.value);
      return factor * collator.compare(String(left.value), String(right.value));
    });
    [...pinned, ...rows, ...summary].forEach(row => {
      state.seenRows.add(row);
      tbody.append(row);
    });
    headers.forEach((header, i) => {
      if (i === index) header.setAttribute("aria-sort", direction);
      else header.removeAttribute("aria-sort");
    });
    state.index = index;
    state.direction = direction;
    if (announce) {
      const label = headers[index]?.textContent.trim() || "עמודה";
      status.textContent = `מיון לפי ${label}, ${direction === "ascending" ? "עולה" : "יורד"}, ${rows.length} שורות`;
    }
  }

  document.addEventListener("click", event => {
    const button = event.target.closest("button[data-dashboard-sort]");
    if (!button) return;
    const table = button.closest("table");
    if (!table) return;
    const state = stateFor(table);
    const index = Number(button.dataset.sortIndex);
    const direction = state.index === index
      ? (state.direction === "ascending" ? "descending" : "ascending")
      : "ascending";
    sort(table, state, direction, index, true);
  });

  function scan() {
    document.querySelectorAll("th > .thbtn, th > .sortbtn").forEach(button => {
      button.closest("th").scope = "col";
      button.setAttribute("aria-description", "Sortable");
      addSortIcon(button);
    });
    document.querySelectorAll("table").forEach(enhance);
  }
  scan();
  let queued = false;
  new MutationObserver(records => {
    const tableChanged = records.some(record => [...record.addedNodes, ...record.removedNodes].some(node =>
      node.nodeType === Node.ELEMENT_NODE &&
      (node.matches("table, thead, tbody, tr") || node.querySelector("table, thead, tbody, tr"))));
    if (!tableChanged || queued) return;
    queued = true;
    queueMicrotask(() => { queued = false; scan(); });
  }).observe(document.body, { childList: true, subtree: true });
})();
