const API_BASE = (window.INAM_API_BASE || "").replace(/\/$/, "");
const form = document.getElementById("scan-form");
const fileInput = document.getElementById("file");
const fileName = document.getElementById("file-name");
const statusBox = document.getElementById("status");
const report = document.getElementById("report");
let latestReport = null;

fileInput.addEventListener("change", () => {
  fileName.textContent = fileInput.files[0]?.name || "கோப்பு எதுவும் தேர்ந்தெடுக்கப்படவில்லை";
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!fileInput.files.length) {
    statusBox.textContent = "முதலில் PDF, DOCX அல்லது TXT கோப்பைத் தேர்ந்தெடுக்கவும்.";
    return;
  }
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  statusBox.textContent = "ஆவணம் வாசிக்கப்பட்டு ஒப்பீடு செய்யப்படுகிறது...";
  report.classList.add("hidden");
  try {
    const response = await fetch(API_BASE + "/api/scan", {
      method: "POST",
      body: new FormData(form)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "ஆய்வை முடிக்க முடியவில்லை.");
    latestReport = data;
    renderReport(data);
    statusBox.textContent = "ஆய்வு முடிந்தது. அறிக்கை கீழே உள்ளது.";
    report.classList.remove("hidden");
    report.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    statusBox.textContent = "ஆய்வில் பிழை: " + error.message;
  } finally {
    button.disabled = false;
  }
});

function renderReport(data) {
  const score = Number(data.exact_ngram_window_similarity_percent || 0);
  const hasComparison = Boolean(data.similarity_score_available);
  document.getElementById("score").textContent = hasComparison ? score.toFixed(2) + "%" : "கணக்கிடப்படவில்லை";
  document.getElementById("meter-fill").style.width = hasComparison ? Math.min(100, score) + "%" : "0%";
  document.getElementById("scope").textContent = data.analysis_scope;
  document.getElementById("page-count").textContent = data.pages_or_units_analyzed;
  document.getElementById("token-count").textContent = data.total_tokens;
  document.getElementById("match-count").textContent = data.match_count;
  document.getElementById("notice").textContent = data.notice;
  const pages = document.getElementById("page-results");
  pages.replaceChildren();
  for (const item of data.pages || []) {
    const row = document.createElement("div");
    row.className = "page-row";
    const left = document.createElement("span");
    left.textContent = "பக்கம் " + item.page + " · " + item.token_count + " சொற்கள்";
    const right = document.createElement("strong");
    right.textContent = item.exact_ngram_similarity_percent + "%";
    row.append(left, right);
    pages.append(row);
  }
  const matches = document.getElementById("matches");
  matches.replaceChildren();
  if (!data.matches?.length) {
    const empty = document.createElement("p");
    empty.textContent = "வழங்கப்பட்ட ஒப்பீட்டு உரையுடன் பொருந்திய தொடர் எதுவும் கண்டறியப்படவில்லை.";
    matches.append(empty);
  } else {
    for (const item of data.matches) {
      const card = document.createElement("article");
      card.className = "match-card";
      const title = document.createElement("strong");
      title.textContent = item.source_title + " · பக்கம் " + item.page;
      const phrase = document.createElement("p");
      phrase.textContent = "“" + item.matched_phrase + "”";
      card.append(title, phrase);
      if (item.source_url) {
        const link = document.createElement("a");
        link.href = item.source_url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = item.source_url;
        card.append(link);
      }
      matches.append(card);
    }
  }
}

document.getElementById("download-json").addEventListener("click", () => {
  if (!latestReport) return;
  const blob = new Blob([JSON.stringify(latestReport, null, 2)], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "inam-tamil-similarity-report.json";
  anchor.click();
  URL.revokeObjectURL(url);
});
