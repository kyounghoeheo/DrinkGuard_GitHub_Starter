// 손님 휴대폰 화면. 서버가 보낸 상태(server/models.py의 GuestState) 하나만 보고 그린다.

const table = location.pathname.split("/").pop();
const api = `/api/tables/${table}`;
const $ = (id) => document.getElementById(id);

const LEVEL_ORDER = ["UNKNOWN", "L1", "L2"];
const TONES = { L2: "red", L1: "amber", UNKNOWN: "unseen" }; // 화면 전체의 색. style.css의 data-tone
// 질문에 이런 말이 있으면 답변을 기다리지 않고 119 안내부터 보여 준다.
const SYMPTOMS = /어지|졸[리려음]|토[할했하]|구토|메스[껍꺼]|의식|정신|숨[이을]|쓰러|몸이|힘이|마셨|마신/;

let state = null; // 서버가 보낸 최신 상태
let clockGap = 0; // 서버 시계와 휴대폰 시계의 차이(초)
let openId = null; // 크게 띄운 알림 번호. 없으면 목록을 보여 준다
let help = null; // 보고 있는 답변 { alert, type, question, result }
let newer = null; // 답변을 읽는 동안 새로 온 알림
const known = new Set(); // 이미 받은 알림 번호
let mine = 0; // 고르는 사진에서 누른 컵의 번호. 아직 누르지 않았으면 0
const sentences = new Map(); // 알림 번호 → NPU가 쓴 신고 문장(쓰는 중이면 null, 쓰지 못했으면 빈칸)
let drank = ""; // 신고 문장에 넣을 말. 손님이 고르기 전에는 빈칸, 고르면 "yes"나 "no"

// ── 서버와 주고받기 ───────────────────────────────

async function call(method, path, body, waitMs = 5000) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), waitMs);
  try {
    const response = await fetch(path, {
      method,
      signal: stop.signal,
      headers: { "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
    });
    if (response.status === 204) return null;
    const answer = await response.json();
    if (!response.ok) throw new Error(typeof answer.detail === "string" ? answer.detail : "요청을 처리하지 못했어요.");
    return answer;
  } finally {
    clearTimeout(timer);
  }
}

// 서버를 다시 켜면 인터넷 주소가 바뀌어서, 기다려도 이어지지 않고 QR을 다시 찍어야 할 때가 있다.
const OFFLINE = "연결이 끊겼어요. 계속 이러면 QR을 다시 찍어 주세요.";
// 서버가 이유를 말해 준 오류는 그대로, 연결 문제는 같은 말로 보여 준다.
const reason = (error, whenOffline) => (error.name === "Error" ? error.message : whenOffline);

let stream = null;
let streaming = false; // SSE로 소식이 오고 있으면 true
let heardAt = Date.now();

function connect() {
  stream?.close();
  streaming = false;
  stream = new EventSource(`${api}/stream`);
  stream.onmessage = (event) => {
    streaming = true;
    receive(JSON.parse(event.data));
  };
}

// 알림은 SSE로 바로 온다. 그래도 3초마다 한 번 더 확인하고, SSE가 오지 않는 인터넷 주소(tunnel.py)에서는 1초마다 물어본다.
async function poll() {
  try {
    receive(await call("GET", `${api}/me`));
  } catch (error) {
    $("offline").textContent = reason(error, OFFLINE);
  }
  if (stream?.readyState === EventSource.CLOSED) connect();
  setTimeout(poll, streaming ? 3000 : 1000);
}

function receive(next) {
  heardAt = Date.now();
  const late = state ? state.now - next.now : 0;
  if (late > 0 && late < 10) return; // 먼저 보낸 소식이 나중에 도착했다
  const before = state?.status;
  if (next.cups && !state?.cups) navigator.vibrate?.(200); // 누르고 바로 주머니에 넣었을 수 있다
  if (state?.cups?.picked && next.cups && !next.cups.picked) toast("고른 잔이 보이지 않아요. 다시 골라 주세요.");
  state = next;
  clockGap = next.now - Date.now() / 1000;

  const fresh = next.alerts.filter((alert) => !known.has(alert.id) && !alert.closed);
  next.alerts.forEach((alert) => known.add(alert.id));

  if (before === "watching" && next.status === "ended") openId = null;
  if (next.status === "watching" && fresh.length) {
    if (help) newer = fresh.at(-1);
    else openId = mostUrgent();
  }
  if (fresh.some((alert) => !alert.seen)) navigator.vibrate?.([300, 150, 300]);
  if (!document.hidden) {
    for (const alert of next.alerts) {
      if (!alert.seen) call("POST", `/api/alerts/${alert.id}/seen`).catch(() => {});
    }
  }
  render();
}

function mostUrgent() {
  const open = state.alerts.filter((alert) => !alert.closed);
  open.sort((a, b) => LEVEL_ORDER.indexOf(b.level) - LEVEL_ORDER.indexOf(a.level) || b.at - a.at);
  return open[0]?.id ?? null;
}

// ── 시각과 시간 ───────────────────────────────────

const now = () => Date.now() / 1000 + clockGap;

// "오후 9:14". 줄이 바뀔 때 "오후"만 남지 않게 붙여 둔다
const clock = (seconds) =>
  new Date(seconds * 1000).toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" }).replace(" ", "\u00a0");

// "새벽 1시 20분쯤". 112에 말할 때 쓴다
function spoken(seconds) {
  const at = new Date(seconds * 1000);
  const [hour, minute] = [at.getHours(), at.getMinutes()];
  const part = hour < 6 ? "새벽" : hour < 12 ? "오전" : hour < 18 ? "오후" : hour < 21 ? "저녁" : "밤";
  return `${part} ${hour % 12 || 12}시${minute ? ` ${minute}분` : ""}쯤`;
}

function duration(seconds, withSeconds = true) {
  const s = Math.max(0, Math.floor(seconds));
  const [hours, minutes] = [Math.floor(s / 3600), Math.floor(s / 60) % 60];
  if (hours) return `${hours}시간 ${minutes}분`;
  if (minutes) return withSeconds ? `${minutes}분 ${s % 60}초` : `${minutes}분`;
  return `${s}초`;
}

function when(alert) {
  if (!alert.gap) return `${clock(alert.at)} · 자리 비운 지 ${duration(alert.at - state.started_at, false)}`;
  return alert.until ? `${clock(alert.at)}부터 ${duration(alert.until - alert.at)} 동안` : `${clock(alert.at)}부터 지금까지`;
}

function unseenSeconds() {
  let total = 0;
  let countedTo = 0; // 겹치는 시간을 두 번 세지 않는다
  for (const gap of state.alerts.filter((alert) => alert.gap).sort((a, b) => a.at - b.at)) {
    const from = Math.max(gap.at, countedTo);
    const to = gap.until ?? now();
    total += Math.max(0, to - from);
    countedTo = Math.max(countedTo, to);
  }
  return total;
}

// ── 그리기 ────────────────────────────────────────

function render() {
  const alert = state.alerts.find((a) => a.id === openId);
  paint(["watching", "ended"].includes(state.status) ? (help?.alert ?? alert)?.level : null);
  drawPhotos(alert);
  if (!state.cups) loadCups(0); // 골랐거나 끝났으면 사진을 화면에도 남기지 않는다
  if (state.status === "idle") {
    $("photo-minutes").textContent = state.photo_minutes;
    $("leave").disabled = !state.camera;
    $("no-camera").hidden = state.camera;
    show("start");
  } else if (state.status === "busy") {
    show("busy");
  } else if (help) {
    $("newer").textContent = newer ? `새 알림: ${newer.title}` : "";
    drawReport();
    show("answer");
  } else if (alert) {
    drawAlert(alert);
    show("alert");
  } else if (state.cups) {
    drawPick(state.cups);
    show("pick");
  } else {
    drawList();
    show("list");
  }
  $("newer").hidden = !(help && newer);
}

function paint(level) {
  document.body.dataset.tone = TONES[level] ?? "calm";
  // 브라우저의 주소창도 같은 색으로 맞춘다
  document.querySelector("meta[name=theme-color]").content = getComputedStyle(document.body).getPropertyValue("--bg").trim();
}

function show(id) {
  if (!$(id).hidden) return;
  for (const screen of document.querySelectorAll(".screen")) screen.hidden = screen.id !== id;
  scrollTo(0, 0);
  $(id).querySelector("h1").focus({ preventScroll: true });
}

let drawnCups = 0; // 지금 보여 주는 사진의 질문 번호
function drawPick({ asked, again, boxes, picked }) {
  if (asked !== drawnCups) loadCups(asked, boxes);
  const buttons = [...$("cups").querySelectorAll("button")];
  buttons.forEach((button, i) => button.setAttribute("aria-pressed", i + 1 === mine));
  $("cups").classList.toggle("chosen", mine > 0);
  $("cups").inert = picked > 0;

  $("pick-why").textContent = again
    ? "잔이 옮겨져서 지금은 지켜보지 못하고 있어요. 고르면 그 잔을 다시 지켜봐요."
    : "컵이 여러 개 보여요. 고르면 그 잔만 지켜봐요.";
  $("pick-missing").textContent = again
    ? "컵만 보이게 나머지는 가렸어요. 내 잔이 없으면 자리로 돌아가 확인해 주세요."
    : "컵만 보이게 나머지는 가렸어요. 내 잔이 없으면 카메라에 잘 보이게 옮겨 주세요. 사진은 저절로 바뀌어요.";
  $("pick-missing").hidden = !buttons.length;
  $("pick-loading").textContent = picked ? `${picked}번 잔에 카메라를 맞추고 있어요` : "사진을 불러오고 있어요";
  $("pick-loading").hidden = buttons.length > 0 && !picked;
  $("pick-how").hidden = !buttons.length || mine > 0;
  $("pick-ok").textContent = `${mine}번 잔 지켜보기`;
  $("pick-ok").hidden = !mine || picked > 0;
  $("pick-return").textContent = again ? "돌아왔어요" : "그만두기";
}

function loadCups(asked, boxes) {
  drawnCups = asked;
  mine = 0;
  $("cups").replaceChildren(); // 앞 사진의 번호를 누르는 일이 없게 먼저 치운다
  if (!asked) return;
  const image = make("img");
  image.alt = "";
  image.onerror = () => (drawnCups = 0); // 다음 소식이 올 때 다시 불러온다
  image.onload = () => {
    if (asked !== drawnCups) return;
    $("cups").style.maxWidth = `${(50 * image.naturalWidth) / image.naturalHeight}vh`; // 세로로 긴 사진도 한 화면에 들어오게
    $("cups").replaceChildren(image, ...boxes.map(cupButton));
    render();
  };
  image.src = `${api}/cups/${asked}`;
}

function cupButton([left, top, right, bottom], i) {
  const button = make("button");
  button.append(make("b", i + 1));
  button.setAttribute("aria-label", `${i + 1}번 잔`);
  const place = { left: (left + right) / 2, top: (top + bottom) / 2, width: right - left, height: bottom - top };
  for (const side in place) button.style[side] = `${place[side] * 100}%`;
  button.onclick = () => {
    mine = i + 1;
    render();
  };
  return button;
}

function drawList() {
  const watching = state.status === "watching";
  const warnings = state.alerts.filter((alert) => alert.level !== "UNKNOWN");
  const lost = state.alerts.some((alert) => alert.gap && !alert.until);

  $("list").dataset.light = !watching ? "off" : lost ? "lost" : "on";
  $("list-title").textContent = !watching ? "감시를 마쳤어요" : lost ? "지금은 잔이 보이지 않아요" : "잔을 보고 있어요";
  $("list-period").textContent = `${clock(state.started_at)}부터${watching ? "" : ` ${clock(state.ended_at)}까지`}`;
  $("list-advice").hidden = !warnings.some((alert) => !alert.closed);
  $("list-found").textContent =
    [warnings.length && `알림 ${warnings.length}건`, state.passes && `손이 지나감 ${state.passes}번`]
      .filter(Boolean)
      .join("\n") || "없음";
  $("return").hidden = !watching;
  $("leave-again").hidden = watching;
  drawTimes();
  drawRows();
}

function drawTimes() {
  const until = state.ended_at ?? now();
  // "3분 14초"에서 숫자만 크게 보이도록 나눈다
  const parts = duration(until - state.started_at).match(/\d+|\D+/g);
  $("list-clock").replaceChildren(...parts.map((part) => make(/\d/.test(part) ? "b" : "span", part)));
  const unseen = unseenSeconds();
  $("list-gap").textContent = unseen >= 1 ? duration(unseen) : "없음";
}

let drawnRows = "";
function drawRows() {
  // 누르는 도중에 버튼이 새로 만들어지면 눌리지 않으므로, 바뀐 때만 다시 그린다.
  const key = JSON.stringify(state.alerts.map((alert) => [alert.id, alert.closed, alert.photos]));
  if (key === drawnRows) return;
  drawnRows = key;
  const rows = [...state.alerts].reverse().map((alert) => {
    const row = make("button");
    const mark = alert.closed ? "닫음" : alert.photos?.length ? "사진" : "";
    row.append(make("span", clock(alert.at), "time"), make("span", alert.title), make("span", mark, "mark"));
    row.onclick = () => {
      openId = alert.id;
      render();
    };
    const item = make("li");
    item.dataset.level = alert.level;
    item.dataset.closed = alert.closed;
    item.append(row);
    return item;
  });
  $("list-alerts").replaceChildren(...rows);
}

function drawAlert(alert) {
  const unseen = alert.level === "UNKNOWN";
  const watching = state.status === "watching";
  const others = state.alerts.filter((a) => a.id !== alert.id && !a.closed).length;

  $("alert-siren").toggleAttribute("hidden", unseen);
  $("alert-hidden").toggleAttribute("hidden", !unseen);
  $("alert-label").textContent = alert.label;
  $("alert-title").textContent = alert.title;
  $("alert-note").textContent = alert.note;
  $("alert-note").hidden = !alert.note;
  $("alert-advice").textContent = alert.advice;
  $("alert-time").textContent = when(alert);
  $("others").textContent = `다른 알림 ${others}건 보기`;
  $("others").hidden = !others;
  $("pick-again").hidden = !state.cups;

  $("mine").textContent = unseen ? "알림 닫기" : "제가 한 거예요";
  $("mine").hidden = alert.closed;
  $("alert-return").hidden = !watching || alert.closed;
  $("to-list").hidden = watching && !alert.closed;
}

const PHOTOS_NOTE =
  "이 사진만으로는 무엇을 넣었는지, 누구의 잘못인지 알 수 없어요. 확실하지 않아도 신고할 수 있어요.";
let drawnPhotos = "";
function drawPhotos(alert) {
  $("photos").hidden = !alert?.photos;
  const times = alert?.photos ?? []; // 얼굴이 찍혔으면 비어 있다
  for (const id of ["shots", "photos-until", "photos-delete"]) $(id).hidden = !times.length;
  $("alert").classList.toggle("with-photos", times.length > 0);
  $("photos-note").textContent = times.length ? PHOTOS_NOTE : "얼굴이 찍혀서 사진은 보여 드리지 않아요.";
  $("photos-until").textContent = state.ended_at
    ? `누르면 크게 보여요. ${clock(state.ended_at + state.photo_minutes * 60)}에 지워져요.`
    : `누르면 크게 보여요. 돌아온 뒤 ${state.photo_minutes}분까지 볼 수 있어요.`;

  const key = times.length ? `${alert.id}: ${times}` : "";
  if (key === drawnPhotos) return; // 소식이 올 때마다 사진을 다시 받지 않게, 바뀐 때만 새로 넣는다
  drawnPhotos = key;
  shrink();
  $("photos-retry").hidden = true;
  const shots = times.map((ms, i) => shot(`/api/alerts/${alert.id}/photos/${i + 1}`, ms));
  $("shots").replaceChildren(...shots);
  if (!shots.length) return;
  Promise.all(shots.map((button) => button.firstChild.decode())).then(
    () => document.hidden || call("POST", `/api/alerts/${alert.id}/photos/seen`).catch(() => {}),
    () => {
      if (key === drawnPhotos) $("photos-retry").hidden = false;
    },
  );
}

function shot(address, ms) {
  const button = make("button");
  const image = make("img");
  image.alt = "";
  image.onerror = () => (image.style.opacity = 0); // 깨진 그림 표시 대신 빈칸으로 둔다
  image.src = address;
  const seconds = (Math.abs(ms) / 1000).toFixed(1);
  button.append(image, make("span", seconds === "0.0" ? "동작이 잡힌 순간" : `${seconds}초 ${ms < 0 ? "전" : "뒤"}`));
  button.onclick = () => (document.body.classList.contains("zoomed") ? history.back() : enlarge(button));
  return button;
}

// 사진을 누르면 화면에 가득 차고, 옆으로 밀면 다음 사진이 나온다. 휴대폰의 뒤로 가기로도 닫힌다.
function enlarge(button) {
  history.pushState(null, "");
  document.body.classList.add("zoomed");
  $("shots").scrollLeft = button.offsetLeft;
}
const shrink = () => document.body.classList.remove("zoomed");

function drawAnswer() {
  const { alert, question, result } = help;
  $("answer-about").textContent = `${alert.title} · ${clock(alert.at)}`;
  $("answer-title").textContent = question;

  const answered = result?.status === "answered";
  $("answer-loading").hidden = Boolean(result);
  $("answer-card").hidden = !result;
  $("retry").hidden = result?.status !== "failed";
  $("answer-fake").hidden = !(answered && result.fake);
  $("answer-sources").hidden = $("answer-quotes").hidden = !answered;
  $("answer-quotes").open = false;
  if (!result) return;

  $("answer-text").textContent = {
    answered: result.text,
    not_found: "문서에서 확인할 수 없어요. 급하면 112나 119에 바로 연락하세요.",
    failed: "지금은 답변을 가져오지 못했어요. 급하면 112나 119에 바로 연락하세요.",
  }[result.status];
  const sources = result.sources ?? [];
  $("answer-steps").replaceChildren(...(result.steps ?? []).map((step) => make("li", step)));
  // 한 문서에서 문단을 여러 개 찾아도 출처는 한 줄로 보여 준다
  const documents = new Map(sources.map((source) => [source.doc_id, source]));
  $("answer-sources").replaceChildren(...[...documents.values()].map(sourceLine));
  $("quotes").replaceChildren(...sources.map(quoteLine));
}

function drawReport() {
  const reporting = help.type === "report";
  const urgent = help.type === "drank" || (reporting && drank === "yes") || SYMPTOMS.test(help.question);
  $("emergency").hidden = !urgent;
  document.querySelector(".calls").classList.toggle("urgent", urgent);
  $("report").hidden = !reporting;
  if (!reporting) return;

  const [place, rest] = [$("report-place").value.trim(), reportText()];
  const text = `${place || "(가게 이름)"}입니다. ${rest}`;
  if ($("report-text").textContent !== text) {
    // 가게 이름을 적기 전에는 그 자리가 빈칸인 것이 보이게 한다
    $("report-text").replaceChildren(make("span", place || "(가게 이름)", place ? "" : "blank"), `입니다. ${rest}`);
  }
  const written = sentences.get(help.alert.id);
  $("report-by").textContent =
    written === null ? "카메라가 본 것을 AI가 자세히 쓰고 있어요." : written ? "카메라가 본 것을 AI가 쓴 문장이에요. 사실과 다르면 고쳐서 말하세요." : "";
  for (const button of document.querySelectorAll("[data-drank]")) {
    button.setAttribute("aria-pressed", button.dataset.drank === drank);
  }
}

// 가게 이름 뒤에 이어 말할 문장. NPU를 기다리는 동안이나 쓰지 못했을 때는 알림에 딸려 온 문장을 쓴다.
function reportText() {
  const { id, at, report } = help.alert;
  const photos = state.alerts.find((alert) => alert.id === id)?.photos?.length;
  const drink = { yes: "이미 마셨", no: "아직 마시지 않았" }[drank];
  const rest = drink ? `${drink}${photos ? "고 사진이 있습니다." : "습니다."}` : photos ? "사진이 있습니다." : "";
  return `${spoken(at)} 자리를 비운 사이 ${sentences.get(id) || report} ${rest}`.trim();
}

function sourceLine(source) {
  const link = make("a");
  link.href = source.url;
  link.target = "_blank";
  link.rel = "noreferrer";
  const name = make("span");
  name.append(make("b", `출처: ${source.org}`), `${source.title} ${source.page}`.trim());
  link.append(name, icon("i-open"));
  return link;
}

function quoteLine(source) {
  const quote = make("blockquote", source.quote);
  quote.append(make("small", source.summary ? `${source.org} · 요약본` : source.org));
  return quote;
}

function icon(id) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  svg.appendChild(document.createElementNS(svg.namespaceURI, "use")).setAttribute("href", `#${id}`);
  return svg;
}

function make(tag, text = "", className = "") {
  const element = document.createElement(tag);
  element.textContent = text; // 글자로만 넣는다. 답변에 태그가 섞여 있어도 실행되지 않는다
  element.className = className;
  return element;
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 4000);
}

// ── 누르기 ────────────────────────────────────────

function onTap(id, action) {
  $(id).onclick = async () => {
    $(id).disabled = true;
    try {
      await action();
    } catch (error) {
      toast(reason(error, "연결이 끊겼어요. 잠시 뒤 다시 눌러 주세요."));
    } finally {
      $(id).disabled = false;
    }
  };
}

const leave = async () => receive(await call("POST", `${api}/guard`));
const comeBack = async () => receive(await call("DELETE", `${api}/guard`));
onTap("leave", leave);
onTap("leave-again", leave);
onTap("return", comeBack);
onTap("alert-return", comeBack);
onTap("pick-return", comeBack);
onTap("pick-ok", async () => receive(await call("POST", `${api}/cups/${state.cups.asked}/${mine}`)));

onTap("mine", async () => {
  const id = openId;
  await call("POST", `/api/alerts/${id}/close`);
  state.alerts.find((alert) => alert.id === id).closed = true;
  openId = state.status === "watching" ? mostUrgent() : null;
  render();
});

addEventListener("popstate", shrink);
$("shots-close").onclick = () => history.back();
$("photos-retry").onclick = () => {
  drawnPhotos = "";
  render();
};
onTap("photos-delete", async () => {
  if (!confirm("사진 6장을 지울까요? 지우면 다시 볼 수 없어요.")) return;
  const id = openId;
  await call("DELETE", `/api/alerts/${id}/photos`);
  state.alerts.find((alert) => alert.id === id).photos = null;
  render();
  toast("사진을 지웠어요.");
});

const openList = () => {
  openId = null;
  render();
};
$("others").onclick = openList;
$("to-list").onclick = openList;
$("pick-again").onclick = openList; // 고르기를 기다리는 동안에는 목록 대신 고르는 화면이 뜬다

async function ask(type, question) {
  const asked = { alert: help?.alert ?? state.alerts.find((alert) => alert.id === openId), type, question, result: null };
  help = asked;
  if (type === "report" && !asked.alert.gap) writeReport(asked.alert.id);
  drawAnswer();
  render();
  try {
    asked.result = await call("POST", "/api/chat", { alert_id: asked.alert.id, help_type: type, question }, 30000);
  } catch {
    asked.result = { status: "failed" };
  }
  if (help === asked) drawAnswer();
}

async function writeReport(id) {
  if (sentences.get(id) || sentences.get(id) === null) return; // 이미 썼거나 쓰는 중이다
  sentences.set(id, null);
  const answer = await call("POST", `/api/alerts/${id}/report`, undefined, 10000).catch(() => null);
  sentences.set(id, answer?.sentence ?? "");
  if (help) drawReport();
}
$("report-place").oninput = drawReport;
for (const button of document.querySelectorAll("[data-drank]")) {
  button.onclick = () => {
    drank = button.dataset.drank;
    drawReport();
  };
}
$("report-copy").onclick = async () => {
  const place = $("report-place").value.trim();
  await copy(`${place && `${place}입니다. `}${reportText()}`);
  toast(place ? "복사했어요. 문자에 붙여 넣어 112로 보낼 수 있어요." : "복사했어요. 가게 이름도 꼭 함께 알려 주세요.");
};

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // 같은 와이파이 주소(http)에서는 브라우저가 위의 방법을 막는다
    const box = make("textarea", text);
    document.body.append(box);
    box.select();
    document.execCommand("copy");
    box.remove();
  }
}

for (const button of document.querySelectorAll("[data-help]")) {
  button.onclick = () => ask(button.dataset.help, button.innerText.trim().replace(/\s+/g, " "));
}
$("ask").onsubmit = (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (!question) return;
  $("question").value = "";
  $("question").blur(); // 키보드를 내린다
  ask("free", question);
};
$("retry").onclick = () => ask(help.type, help.question);

function leaveAnswer(nextId) {
  openId = nextId;
  help = newer = null;
  render();
}
$("home").onclick = () => leaveAnswer(newer ? mostUrgent() : openId);
$("newer").onclick = () => leaveAnswer(newer.id);

for (const button of document.querySelectorAll("[data-call]")) {
  button.onclick = () => {
    const number = button.dataset.call;
    if (state.real_calls) location.href = `tel:${number}`;
    else toast(`시연 모드라 ${number}에 전화를 걸지 않았어요.`);
  };
}

// ── 시작 ──────────────────────────────────────────

function wake() {
  heardAt = Date.now(); // 답이 오기도 전에 ‘연결이 끊겼어요’가 뜨지 않게
  connect();
}
addEventListener("pageshow", wake);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) wake(); // 잠갔다 열면 놓친 알림을 바로 불러온다
});
setInterval(() => {
  $("offline").hidden = Date.now() - heardAt < 8000;
  if (state && !$("list").hidden) drawTimes();
}, 1000);
poll();
