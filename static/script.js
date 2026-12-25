const API_BASE = (window.INAM_API_BASE || "").replace(/\/$/, "");
const SUPABASE_URL = window.INAM_SUPABASE_URL;
const SUPABASE_KEY = window.INAM_SUPABASE_PUBLISHABLE_KEY;
const form = document.getElementById("scan-form");
const fileInput = document.getElementById("file");
const fileName = document.getElementById("file-name");
const statusBox = document.getElementById("status");
const report = document.getElementById("report");
const authStatus = document.getElementById("auth-status");
const authForms = document.getElementById("auth-forms");
const authUser = document.getElementById("auth-user");
const authState = document.getElementById("auth-state");
let latestReport = null;
let supabaseClient = null;
let currentSession = null;

if (window.supabase?.createClient && SUPABASE_URL && SUPABASE_KEY && !SUPABASE_KEY.startsWith("YOUR_")) {
  supabaseClient = window.supabase.createClient(SUPABASE_URL, SUPABASE_KEY);
  supabaseClient.auth.onAuthStateChange((_event, session) => {
    currentSession = session;
    updateAuthUI(session);
  });
  supabaseClient.auth.getSession().then(({ data }) => {
    currentSession = data.session;
    updateAuthUI(currentSession);
  });
} else {
  authStatus.textContent = "Supabase அமைப்பு கிடைக்கவில்லை. API URL மற்றும் Publishable Key-ஐச் சரிபார்க்கவும்.";
}

function updateAuthUI(session) {
  const signedIn = Boolean(session?.user);
  authForms.classList.toggle("hidden", signedIn);
  authUser.classList.toggle("hidden", !signedIn);
  authState.textContent = signedIn ? "உள்நுழைந்துள்ளார்" : "உள்நுழையவில்லை";
  document.getElementById("auth-message").textContent = signedIn
    ? "உள்நுழைந்த மின்னஞ்சல்: " + session.user.email
    : "";
  form.querySelector('button[type="submit"]').disabled = !signedIn;
  if (!signedIn) statusBox.textContent = "ஆய்வைத் தொடங்க முதலில் உள்நுழையவும்.";
}

async function authAction(action) {
  if (!supabaseClient) {
    authStatus.textContent = "Supabase இணைப்பு அமைக்கப்படவில்லை.";
    return;
  }
  const email = document.getElementById("auth-email").value.trim();
  const password = document.getElementById("auth-password").value;
  authStatus.textContent = "செயல்படுத்தப்படுகிறது...";
  try {
    let result;
    if (action === "signup") {
      if (!email || password.length < 8) throw new Error("சரியான மின்னஞ்சலும் குறைந்தது 8 எழுத்துகள் கொண்ட கடவுச்சொல்லும் தேவை.");
      result = await supabaseClient.auth.signUp({
        email, password,
        options: { emailRedirectTo: window.location.origin + window.location.pathname }
      });
      if (result.error) throw result.error;
      authStatus.textContent = result.data.session
        ? "கணக்கு உருவாக்கப்பட்டது. நீங்கள் உள்நுழைந்துள்ளீர்கள்."
        : "கணக்கு உருவாக்கப்பட்டது. மின்னஞ்சலுக்கு வந்துள்ள உறுதிப்படுத்தல் இணைப்பைக் கிளிக் செய்யுங்கள்.";
    } else if (action === "login") {
      result = await supabaseClient.auth.signInWithPassword({ email, password });
      if (result.error) throw result.error;
      currentSession = result.data.session;
      updateAuthUI(currentSession);
      authStatus.textContent = "வெற்றிகரமாக உள்நுழைந்துள்ளீர்கள்.";
    } else if (action === "reset") {
      if (!email) throw new Error("முதலில் உங்கள் மின்னஞ்சல் முகவரியை உள்ளிடுங்கள்.");
      result = await supabaseClient.auth.resetPasswordForEmail(email, {
        redirectTo: window.location.origin + window.location.pathname
      });
      if (result.error) throw result.error;
      authStatus.textContent = "கடவுச்சொல் மாற்ற இணைப்பு உங்கள் மின்னஞ்சலுக்கு அனுப்பப்பட்டுள்ளது.";
    }
  } catch (error) {
    authStatus.textContent = "பிழை: " + (error.message || "செயல்பாட்டை முடிக்க முடியவில்லை.");
  }
}

document.getElementById("signup-button").addEventListener("click", () => authAction("signup"));
document.getElementById("login-button").addEventListener("click", () => authAction("login"));
document.getElementById("reset-button").addEventListener("click", () => authAction("reset"));
document.getElementById("logout-button").addEventListener("click", async () => {
  if (!supabaseClient) return;
  const { error } = await supabaseClient.auth.signOut();
  if (error) authStatus.textContent = "வெளியேற முடியவில்லை: " + error.message;
  else authStatus.textContent = "வெளியேறிவிட்டீர்கள்.";
});

fileInput.addEventListener("change", () => {
  fileName.textContent = fileInput.files[0]?.name || "கோப்பு எதுவும் தேர்ந்தெடுக்கப்படவில்லை";
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!currentSession) {
    statusBox.textContent = "ஆய்வைத் தொடங்க முதலில் உள்நுழையவும்.";
    return;
  }
  if (!fileInput.files.length) {
    statusBox.textContent = "முதலில் PDF, DOCX அல்லது TXT கோப்பைத் தேர்ந்தெடுக்கவும்.";
    return;
  }
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  statusBox.textContent = "ஆவணம் வாசிக்கப்பட்டு ஒப்பீடு செய்யப்படுகிறது...";
  report.classList.add("hidden");
  try {
    const { data: sessionData } = await supabaseClient.auth.getSession();
    const accessToken = sessionData.session?.access_token;
    if (!accessToken) throw new Error("உங்கள் உள்நுழைவு காலாவதியாகியுள்ளது. மீண்டும் உள்நுழையவும்.");
    const response = await fetch(API_BASE + "/api/scan", {
      method: "POST",
      headers: { Authorization: "Bearer " + accessToken },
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
    button.disabled = !currentSession;
  }
});

function renderReport(data) {
  document.getElementById("print-document-name").textContent = data.document_name || "பெயரிடப்படாத ஆவணம்";
  const generatedAt = data.generated_at ? new Date(data.generated_at) : new Date();
  document.getElementById("print-generated-at").textContent = generatedAt.toLocaleString("ta-IN", { dateStyle: "long", timeStyle: "short" });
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

  const verificationStatus = document.getElementById("external-status");
  if (data.external_verification_status === "matches_found") {
    verificationStatus.textContent = "பொருந்திய இணைய ஆதாரத் தொடர்கள் கண்டறியப்பட்டுள்ளன. கீழே உள்ள ஆதாரங்களைச் சரிபார்க்கவும்.";
    verificationStatus.className = "verification-status found";
  } else if (data.external_verification_status === "no_exact_match_in_checked_sources") {
    verificationStatus.textContent = "சரிபார்க்கப்பட்ட இணைய ஆதாரங்களில் துல்லியப் பொருத்தம் கிடைக்கவில்லை. இதனால் ஆவணம் சொந்தமாக எழுதப்பட்டது என்று முடிவு செய்ய முடியாது.";
    verificationStatus.className = "verification-status inconclusive";
  } else {
    verificationStatus.textContent = "சரிபார்க்கப் பயன்படும் இணைய ஆதாரங்கள் கிடைக்கவில்லை. இந்த ஆய்வு முடிவு தீர்மானிக்கப்படாதது."; 
    verificationStatus.className = "verification-status inconclusive";
  }
  document.getElementById("web-query-count").textContent = data.search_queries_count || 0;
  document.getElementById("web-source-count").textContent = data.external_sources_compared || 0;
  document.getElementById("web-match-count").textContent = data.external_match_count || 0;

  const webMatches = document.getElementById("web-matches");
  webMatches.replaceChildren();
  if (!data.external_matches?.length) {
    const emptyWeb = document.createElement("p");
    emptyWeb.textContent = data.external_sources_compared
      ? "ஒப்பிடப்பட்ட இணைய ஆதாரங்களில் குறைந்தது 4 தொடர்ச்சியான சொற்கள் கொண்ட துல்லியப் பொருத்தம் கிடைக்கவில்லை."
      : "ஒப்பிடுவதற்கான வாசிக்கக்கூடிய இணைய ஆதார உரை கிடைக்கவில்லை. தேடல் முடிவுகள் கீழே காட்டப்பட்டுள்ளன.";
    webMatches.append(emptyWeb);
  } else {
    for (const item of data.external_matches) {
      const card = document.createElement("article");
      card.className = "match-card";
      const title = document.createElement("strong");
      title.textContent = item.source_title + " · ஆவணப் பக்கம் " + item.page;
      const phrase = document.createElement("p");
      phrase.textContent = "பொருந்திய தொடர்: “" + item.matched_phrase + "”";
      const method = document.createElement("p");
      method.textContent = item.source_content_method === "page"
        ? "மூல இணையப் பக்க உரையிலிருந்து சரிபார்க்கப்பட்டது."
        : "தேடல் முடிவின் சுருக்க உரையிலிருந்து மட்டும் சரிபார்க்கப்பட்டது.";
      card.append(title, phrase, method);
      if (item.source_url) {
        const link = document.createElement("a");
        link.href = item.source_url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = item.source_url;
        card.append(link);
      }
      webMatches.append(card);
    }
  }

  const webSources = document.getElementById("web-sources");
  webSources.replaceChildren();
  for (const source of data.external_sources || []) {
    const card = document.createElement("article");
    card.className = "match-card";
    const title = document.createElement("strong");
    title.textContent = source.title;
    const method = document.createElement("p");
    method.textContent = source.content_method === "page" ? "முழுப் பக்க உரை பெறப்பட்டது" : "தேடல் சுருக்கம் மட்டும்";
    const link = document.createElement("a");
    link.href = source.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = source.url;
    card.append(title, method, link);
    webSources.append(card);
  }
  document.getElementById("web-notice").textContent = data.external_comparison_notice || "இணைய மூல ஒப்பீட்டுத் தகவல் இல்லை.";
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


document.getElementById("download-pdf").addEventListener("click", () => {
  if (!latestReport) return;
  window.print();
});
