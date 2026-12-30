// 조작판. 카메라가 없어도 장면을 보내 보고, 남은 기록을 확인한다.

const $ = (id) => document.getElementById(id);
let status = null;

const WRITERS = {
  npu: "NPU",
  fallback: "NPU 답 대신 문단 그대로",
  offline: "키가 없어 문단 그대로",
  fake: "임시 답변",
  real: "",
};
const COLUMNS = {
  sessions: [
    ["번호", (r) => r.id],
    ["시작", (r) => r.started_at.slice(0, 19)],
    ["끝", (r) => r.ended_at?.slice(11, 19) ?? "감시 중"],
  ],
  events: [
    ["시각", (r) => r.at.slice(11, 19)],
    ["등급", (r) => r.level],
    ["손님에게 보인 말", (r) => r.title],
    ["판단 근거", (r) => r.detail],
    ["보낸 곳", (r) => ({ camera: "카메라", fake: "조작판", server: "서버" })[r.source]],
    ["알림까지", (r) => (r.level === "L0" ? "알림 없음" : r.delay_s === null ? "아직" : `${r.delay_s}초`)],
    ["사진까지", (r) => (r.photo_s === null ? "" : `${r.photo_s}초`)],
    ["손님이 닫음", (r) => (r.closed_at ? r.closed_at.slice(11, 19) : "")],
  ],
  chats: [
    ["시각", (r) => r.at.slice(11, 19)],
    ["버튼 또는 질문", (r) => r.question],
    ["결과", (r) => ({ answered: "답변함", not_found: "문서에 없음", failed: "실패" })[r.status]],
    ["답변", (r) => r.answer || r.error],
    ["출처", (r) => r.sources],
    ["걸린 시간", (r) => `${(r.total_ms / 1000).toFixed(1)}초`],
    ["누가 쓴 답", (r) => WRITERS[r.rag] + (r.rag === "fallback" ? ` (${r.error})` : "")],
  ],
  npu_calls: [
    ["시각", (r) => r.at.slice(11, 19)],
    ["단계", (r) => r.step],
    ["모델", (r) => r.model],
    ["결과", (r) => (r.ok ? "성공" : r.error)],
    ["걸린 시간", (r) => `${r.total_ms}ms`],
    ["토큰(입력/출력)", (r) => `${r.input_tokens ?? "-"} / ${r.output_tokens ?? "-"}`],
  ],
};

async function post(path) {
  const response = await fetch(`/api/dev/T1/${path}`, { method: "POST" });
  const answer = response.status === 204 ? {} : await response.json();
  await refresh();
  return answer;
}

for (const button of document.querySelectorAll("[data-scene]")) {
  button.onclick = async () => {
    const answer = await post(`scene/${button.dataset.scene}`);
    const name = button.firstChild.textContent;
    if (answer.detail) $("said").textContent = answer.detail;
    else if (!answer.recorded) $("said").textContent = "감시 중이 아니라서 기록하지 않았어요. 휴대폰에서 ‘자리 비움’을 먼저 눌러 주세요.";
    else $("said").textContent = `${name}: ${answer.level ? `${answer.level}로 기록했어요.` : "신호를 보냈어요."}`;
  };
}
$("camera").onclick = () => post(`camera/${status.camera_on ? "off" : "on"}`);
$("end").onclick = () => post("end");

async function refresh() {
  status = await (await fetch("/api/dev/T1/status")).json();
  const camera = status.camera === "real" ? "노트북 카메라" : "조작판이 대신함";
  $("mode").textContent = [
    status.watching ? "감시 중" : "감시 중 아님",
    `카메라: ${camera} (${status.camera_on ? "연결됨" : "끊김"})`,
    `RAG: ${status.rag === "real" ? "실제 답변" : "임시 답변"}`,
    `NPU 키: ${status.npu_key ? "있음" : "없음"}`,
  ].join(" · ");
  $("url").textContent = status.phone_url ?? "인터넷 주소(만드는 중)";
  $("camera").textContent = status.camera_on ? "카메라 끄기" : "카메라 켜기";
  $("camera").hidden = status.camera === "real";
  for (const name in COLUMNS) draw($(name), COLUMNS[name], status[name]);
}

function draw(table, columns, rows) {
  const line = (tag, texts) => {
    const tr = document.createElement("tr");
    for (const text of texts) tr.appendChild(document.createElement(tag)).textContent = text;
    return tr;
  };
  table.replaceChildren(
    line("th", columns.map(([name]) => name)),
    ...(rows.length ? rows.map((row) => line("td", columns.map(([, value]) => value(row)))) : [line("td", ["아직 없음"])]),
  );
}

async function loop() {
  await refresh().catch(() => ($("mode").textContent = "서버가 꺼져 있어요. uv run run.py로 켜 주세요."));
  setTimeout(loop, 1000);
}
loop();
