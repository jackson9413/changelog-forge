"use strict";

var state = { report: null, samples: [], profiles: [] };

function byId(id) { return document.getElementById(id); }

function el(tag, className, text) {
  var node = document.createElement(tag);
  if (className) { node.className = className; }
  if (text !== undefined && text !== null) { node.textContent = String(text); }
  return node;
}

function clear(node) {
  while (node.firstChild) { node.removeChild(node.firstChild); }
}

function setStatus(message) {
  byId("warnings").textContent = message || "";
}

function payload() {
  return {
    log: byId("log").value,
    current_version: byId("current-version").value.trim(),
    target_version: byId("target-version").value.trim(),
    repo_url: byId("repo-url").value.trim(),
    profile: byId("profile").value,
    include_noise: byId("include-noise").checked
  };
}

function request(url, options) {
  return fetch(url, options).then(function (response) {
    return response.json().then(function (data) {
      if (!response.ok) {
        throw new Error(data && data.error ? data.error : "Request failed");
      }
      return data;
    });
  });
}

function init() {
  request("/api/profiles").then(function (data) {
    var select = byId("profile");
    clear(select);
    data.profiles.forEach(function (name) {
      var option = el("option", null, name);
      option.value = name;
      select.appendChild(option);
    });
    select.value = "general";
  }).catch(function () {});

  request("/api/samples").then(function (data) {
    state.samples = data.samples;
    var select = byId("sample");
    clear(select);
    data.samples.forEach(function (sample) {
      var label = sample.title + " - " + sample.id;
      var option = el("option", null, label);
      option.value = sample.id;
      select.appendChild(option);
    });
  }).catch(function () {});

  byId("analyze").addEventListener("click", runAnalysis);
  byId("clear").addEventListener("click", function () {
    byId("log").value = "";
    setStatus("");
  });
  byId("load-sample").addEventListener("click", loadSample);
  byId("save").addEventListener("click", saveRelease);

  Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (tab) {
    tab.addEventListener("click", function () { showTab(tab.getAttribute("data-tab")); });
  });

  Array.prototype.forEach.call(document.querySelectorAll("[data-copy]"), function (button) {
    button.addEventListener("click", function () {
      var key = button.getAttribute("data-copy");
      if (state.report) { copyText(state.report[key] || ""); }
    });
  });

  Array.prototype.forEach.call(document.querySelectorAll("[data-download]"), function (button) {
    button.addEventListener("click", function () {
      downloadFormat(button.getAttribute("data-download"));
    });
  });

  var textarea = byId("log");
  textarea.addEventListener("keydown", function (event) {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      runAnalysis();
    }
  });

  loadHistory();
}

function loadSample() {
  var id = byId("sample").value;
  if (!id) { return; }
  request("/api/samples/" + id).then(function (data) {
    byId("log").value = data.content;
    byId("current-version").value = data.current_version || "";
    byId("target-version").value = data.target_version || "";
    if (data.profile) { byId("profile").value = data.profile; }
    setStatus("Loaded sample: " + data.title);
    runAnalysis();
  }).catch(function (error) {
    setStatus("Could not load the sample: " + error.message);
  });
}

function runAnalysis() {
  var body = payload();
  if (!body.log.trim()) {
    setStatus("Paste a git log first, or load one of the samples.");
    return;
  }
  setStatus("Reviewing the range...");
  request("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  }).then(function (report) {
    state.report = report;
    render(report);
    var notes = report.warnings || [];
    setStatus(notes.length ? notes.join(" ") : "Review complete.");
  }).catch(function (error) {
    setStatus("The review failed: " + error.message);
  });
}

function render(report) {
  byId("empty-state").classList.add("hidden");
  byId("results").classList.remove("hidden");
  byId("log-format").textContent = "format: " + report.log_format;

  byId("score-value").textContent = report.score.toFixed(1);
  byId("score-verdict").textContent = verdictLabel(report.verdict);
  byId("meta-commits").textContent = report.stats.total;
  byId("meta-version").textContent = report.recommended_version || "none";
  byId("meta-reason").textContent = report.recommended_reason || "-";
  byId("meta-findings").textContent = report.findings.length;

  byId("changelog-output").textContent = report.changelog;
  byId("notes-output").textContent = report.release_notes;

  renderFindings(report);
  renderAxes(report);
  renderCommits(report);
  renderPlan(report);
  renderProfile(report);
}

function verdictLabel(verdict) {
  var labels = {
    ship_it: "ship it",
    release_ready: "release ready",
    mostly_ready: "mostly ready",
    needs_work: "needs work",
    not_ready: "not ready",
    risky: "risky",
    nothing_to_release: "nothing to release"
  };
  return labels[verdict] || verdict;
}

function renderFindings(report) {
  var container = byId("findings-output");
  clear(container);
  var counts = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };
  report.findings.forEach(function (finding) {
    counts[finding.severity] = (counts[finding.severity] || 0) + 1;
  });
  byId("findings-summary").textContent =
    counts.critical + " critical, " + counts.high + " high, " + counts.medium +
    " medium, " + counts.low + " low, " + counts.info + " info";

  if (!report.findings.length) {
    container.appendChild(el("p", "hint", "No findings. This range is clean."));
    return;
  }

  report.findings.forEach(function (finding) {
    var card = el("div", "finding " + finding.severity);
    var head = el("div", "finding-head");
    head.appendChild(el("span", "sev", finding.severity));
    head.appendChild(el("h4", null, finding.title));
    head.appendChild(el("span", "sev", finding.rule));
    card.appendChild(head);
    if (finding.evidence) {
      card.appendChild(el("p", "evidence", finding.evidence));
    }
    card.appendChild(el("p", null, finding.why));
    card.appendChild(el("p", "fix", "Fix: " + finding.fix));
    container.appendChild(card);
  });
}

function renderAxes(report) {
  var container = byId("axes-output");
  clear(container);
  report.axes.forEach(function (axis) {
    var row = el("div", "axis");
    var head = el("div", "axis-head");
    head.appendChild(el("span", null, axis.label + " (" + Math.round(axis.weight * 100) + "%)"));
    head.appendChild(el("span", null, axis.score.toFixed(1)));
    row.appendChild(head);
    var bar = el("div", "bar");
    var fill = el("div");
    fill.style.width = Math.max(2, Math.min(100, axis.score)) + "%";
    bar.appendChild(fill);
    row.appendChild(bar);
    row.appendChild(el("small", null, axis.detail));
    container.appendChild(row);
  });

  var caps = byId("caps-output");
  clear(caps);
  if (!report.caps.length) {
    caps.appendChild(el("li", null, "No structural caps were triggered."));
  } else {
    report.caps.forEach(function (cap) { caps.appendChild(el("li", null, cap)); });
  }
}

function renderProfile(report) {
  byId("profile-output").textContent = report.profile_label + " (" + report.profile + ")";
}

function renderCommits(report) {
  var table = byId("commits-output");
  clear(table);
  var head = el("thead");
  var headRow = el("tr");
  ["Commit", "Date", "Type", "Subject", "Author", "Refs", "Breaking"].forEach(function (title) {
    headRow.appendChild(el("th", null, title));
  });
  head.appendChild(headRow);
  table.appendChild(head);

  var body = el("tbody");
  report.commits.forEach(function (commit) {
    var row = el("tr", commit.include ? "" : "excluded");
    var shaCell = el("td");
    shaCell.title = commit.sha || "";
    shaCell.appendChild(el("span", "tag", commit.short_sha || "no sha"));
    if (commit.scope) { shaCell.appendChild(el("span", "tag", commit.scope)); }
    row.appendChild(shaCell);
    row.appendChild(el("td", null, commit.date || "-"));
    var typeCell = el("td");
    typeCell.appendChild(el("div", null, commit.type_label));
    typeCell.appendChild(el("span", "tag", commit.type));
    row.appendChild(typeCell);
    var subjectCell = el("td");
    subjectCell.textContent = commit.description || commit.subject;
    if (!commit.conventional) {
      subjectCell.appendChild(el("div", "hint", "suggested: " + commit.suggested_subject));
    }
    if (!commit.include && commit.excluded_reason) {
      subjectCell.appendChild(el("div", "hint", "excluded: " + commit.excluded_reason));
    }
    row.appendChild(subjectCell);
    row.appendChild(el("td", null, commit.author || "-"));
    row.appendChild(el("td", null, commit.refs.join(", ")));
    row.appendChild(el("td", null, commit.breaking ? "yes" : ""));
    body.appendChild(row);
  });
  table.appendChild(body);
}

function renderPlan(report) {
  var table = byId("plan-output");
  clear(table);
  var head = el("thead");
  var headRow = el("tr");
  ["Score gain", "Severity", "Axis", "Problem", "What to do"].forEach(function (title) {
    headRow.appendChild(el("th", null, title));
  });
  head.appendChild(headRow);
  table.appendChild(head);

  var body = el("tbody");
  if (!report.fix_plan.length) {
    var emptyRow = el("tr");
    var cell = el("td", null, "Nothing to fix.");
    cell.colSpan = 5;
    emptyRow.appendChild(cell);
    body.appendChild(emptyRow);
  }
  report.fix_plan.forEach(function (fix) {
    var row = el("tr");
    row.appendChild(el("td", null, "+" + fix.score_gain.toFixed(2)));
    row.appendChild(el("td", null, fix.severity));
    row.appendChild(el("td", null, fix.axis));
    row.appendChild(el("td", null, fix.title));
    row.appendChild(el("td", null, fix.action));
    body.appendChild(row);
  });
  table.appendChild(body);
}

function showTab(name) {
  Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (tab) {
    tab.classList.toggle("active", tab.getAttribute("data-tab") === name);
  });
  ["changelog", "notes", "findings", "score", "commits", "plan", "history"].forEach(function (key) {
    byId("panel-" + key).classList.toggle("hidden", key !== name);
  });
}

function copyText(text) {
  if (navigator.clipboard) {
    navigator.clipboard.writeText(text);
    setStatus("Copied to the clipboard.");
  } else {
    var area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    document.body.removeChild(area);
    setStatus("Copied to the clipboard.");
  }
}

function downloadFormat(fmt) {
  if (!state.report) { return; }
  var body = payload();
  fetch("/api/export/" + fmt, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  }).then(function (response) { return response.text(); }).then(function (text) {
    var names = { changelog: "CHANGELOG.md", "release-notes": "RELEASE-NOTES.md", csv: "commits.csv", md: "release-review.md", json: "report.json" };
    var blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    var link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = names[fmt] || "export.txt";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setStatus("Downloaded " + link.download);
  }).catch(function (error) {
    setStatus("The export failed: " + error.message);
  });
}

function saveRelease() {
  if (!state.report) {
    setStatus("Run a review before saving.");
    return;
  }
  var body = payload();
  var rating = byId("rating").value;
  body.rating = rating ? parseInt(rating, 10) : null;
  body.notes = byId("notes").value;
  request("/api/releases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  }).then(function () {
    setStatus("Saved to the local release log.");
    loadHistory();
  }).catch(function (error) {
    setStatus("Could not save the release: " + error.message);
  });
}

function loadHistory() {
  request("/api/releases").then(function (data) {
    var container = byId("history-output");
    clear(container);
    if (!data.releases.length) {
      container.appendChild(el("p", "hint", "No releases saved yet."));
      return;
    }
    data.releases.forEach(function (release) {
      var row = el("div", "history-row");
      var left = el("div");
      left.appendChild(el("div", null, (release.version || "unreleased") + "  " + release.verdict + "  " + release.score));
      left.appendChild(el("div", "meta", release.created_at + "  " + release.commit_count + " commits" + (release.notes ? "  " + release.notes : "")));
      row.appendChild(left);
      var right = el("div");
      var remove = el("button", "btn btn-ghost", "Delete");
      remove.addEventListener("click", function () {
        request("/api/releases/" + release.id, { method: "DELETE" }).then(loadHistory);
      });
      right.appendChild(remove);
      row.appendChild(right);
      container.appendChild(row);
    });
  }).catch(function () {});
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
