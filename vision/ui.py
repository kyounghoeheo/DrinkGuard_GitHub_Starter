"""Tk dashboard. Only this thread reads or writes widgets."""

import tkinter as tk
from queue import Empty
from time import monotonic
from tkinter import messagebox, ttk

import cv2
from PIL import Image, ImageTk

from .actions import NAMES
from .camera import Stream
from .demo import illustrated, sample
from .geometry import overlay
from .metrics import CASES, Metrics
from .packet import Packets
from .state import COLORS, LABELS, Limits, Monitor, Reading

BG, PANEL, TILE = "#0b111c", "#131f30", "#203147"
INK, MUTED, MINT = "#f1f6ff", "#b3c4d9", "#46e6bd"
MODES = {
    "AUTO": "자동",
    "HOLD": "위치 추정 중",
    "ADJUST": "입구 보정",
    "MANUAL": "수동 고정",
}


def label(parent, text="", size=14, color=INK, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        bg=parent["bg"],
        fg=color,
        anchor="w",
        font=("Malgun Gothic", -size, "bold" if bold else "normal"),
        **kw,
    )


def button(parent, text, command, primary=False):
    return tk.Button(
        parent,
        text=text,
        command=command,
        font=("Malgun Gothic", -13, "bold"),
        bg=MINT if primary else TILE,
        fg=BG if primary else INK,
        activebackground="#80e3d1",
        activeforeground=BG,
        relief="flat",
        bd=0,
        padx=11,
        pady=7,
        cursor="hand2",
    )


def combo(parent, items, width, value=None):
    box = ttk.Combobox(
        parent,
        values=list(items),
        state="readonly",
        width=width,
        font=("Malgun Gothic", -13),
    )
    box.set(str(value if value is not None else next(iter(items))))
    box.pack(side="left", padx=(0, 6), ipady=3)
    return box


def row(parent, pady=4):
    bar = tk.Frame(parent, bg=parent["bg"])
    bar.pack(fill="x", pady=pady)
    return bar


class Dashboard:
    def __init__(self, root, demo=False, camera=0, size=512, out=None, autostart=True, worker=None):
        self.worker = worker
        self.root, self.demo, self.out = root, demo, out
        root.title("DrinkGuard  |  컵과 손 실시간 인식")
        root.configure(bg=BG, padx=18, pady=10)
        root.geometry(
            f"{min(1160, root.winfo_screenwidth() - 32)}x{min(740, root.winfo_screenheight() - 92)}"
        )
        root.minsize(1000, 660)
        self.stream = self.log = self.transform = self.drag = self.tool = None
        self.packets = None
        self.monitor, self.item = Monitor(), Reading()
        self.active = False
        self.prev_shape = None
        self.stats = {}
        self.frame = None
        self.last_event = ""
        self.event_time = -10
        self.private = tk.BooleanVar(value=False)
        self.cover = tk.Frame(root, bg=BG)
        center = tk.Frame(self.cover, bg=BG)
        center.place(relx=0.5, rely=0.5, anchor="center")
        label(center, "DrinkGuard", 32, MINT, True).pack(pady=12)
        label(center, "자리 비움  ·  테이블 시연", 21, INK, True).pack()
        label(center, "영상은 저장하지 않습니다", 14, MUTED).pack(pady=10)
        button(center, "자리 돌아옴", self.toggle, True).pack(pady=20)
        top = row(root, 5)
        label(top, "DrinkGuard", 24, MINT, True).pack(side="left")
        self.arm_button = button(top, "자리 비움", self.toggle, True)
        self.arm_button.pack(side="left", padx=12)
        self.hide = tk.Checkbutton(
            top,
            text="테이블 화면",
            variable=self.private,
            bg=BG,
            fg=INK,
            selectcolor=TILE,
            activebackground=BG,
            activeforeground=MINT,
            font=("Malgun Gothic", -13),
        )
        self.hide.pack(side="left")
        button(top, "종료", self.close).pack(side="right")
        controls = tk.Frame(top, bg=BG)
        controls.pack(side="right", padx=8)
        label(controls, "입력  ", 13, MUTED).pack(side="left")
        self.device = combo(
            controls,
            ["모의 입력"] + [f"카메라 {i}" for i in range(6)],
            10,
            "모의 입력" if demo else f"카메라 {camera}",
        )
        label(controls, "모델 크기  ", 13, MUTED).pack(side="left")
        self.size = combo(controls, [320, 416, 512, 640], 5, size)
        button(controls, "적용 / 재연결", self.start, True).pack(side="left")

        foot = row(root, 4)
        self.banner = label(foot, "", 14, MINT, True)
        self.banner.pack(side="left")
        self.speed = label(foot, "", 14, MUTED)
        self.speed.pack(side="right")
        if worker:
            button(foot, "AI 판독 기록", self.ai_details).pack(side="left", padx=10)

        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, pady=6)
        side = tk.Frame(body, bg=PANEL, padx=16, pady=10, width=284)
        side.pack(side="right", fill="y", padx=(14, 0))
        side.pack_propagate(False)
        label(side, "현재 상태", 13, MUTED, True).pack(fill="x")
        self.status = label(side, "준비 중", 26, MINT, True)
        self.status.pack(fill="x", pady=(0, 6))
        for name in (
            "컵 신뢰도",
            "손 검출",
            "입구까지 거리",
            "입구 가림률",
            "기준 이상 경과",
        ):
            r = row(side, 2)
            label(r, name, 14, MUTED).pack(side="left")
            self.stats[name] = label(r, "—", 15, INK, True)
            self.stats[name].pack(side="right")
        tk.Frame(side, bg=TILE, height=2).pack(fill="x", pady=12)
        label(side, "감지 기준", 15, INK, True).pack(fill="x")
        self.sliders = []
        for title, lo, hi, step, val in [
            ("접근 거리  /  입구 너비 배수", 0.1, 2, 0.1, 0.5),
            ("최소 가림률  /  %", 1, 95, 1, 12),
            ("지속 시간  /  초", 0.1, 2, 0.1, 0.4),
        ]:
            r = row(side, 1)
            label(r, title, 13, MUTED).pack(side="left")
            v = tk.DoubleVar(value=val)
            tk.Label(
                r, textvariable=v, bg=PANEL, fg=MINT, font=("Consolas", -15, "bold")
            ).pack(side="right")
            scale = tk.Scale(
                side,
                from_=lo,
                to=hi,
                resolution=step,
                orient="horizontal",
                showvalue=False,
                variable=v,
                highlightthickness=0,
                bg=MINT,
                activebackground=INK,
                troughcolor=TILE,
                bd=0,
                width=9,
                sliderlength=15,
            )
            scale.pack(fill="x", pady=(0, 8))
            self.sliders.append(scale)
        button(side, "기준값 복원", self.defaults).pack(fill="x", pady=(6, 8))
        self.fast = tk.BooleanVar(value=False)
        tk.Checkbutton(
            side,
            text="짧은 노출 시도 · 재연결 시",
            variable=self.fast,
            bg=TILE,
            fg=INK,
            selectcolor=BG,
            activebackground=TILE,
            activeforeground=MINT,
            font=("Malgun Gothic", -12),
        ).pack(fill="x")
        label(
            side,
            "영상은 저장하지 않습니다.\n가림은 화면에서 겹쳐 보인다는 뜻입니다.",
            12,
            MUTED,
            justify="left",
        ).pack(fill="x")
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", expand=True, fill="both")
        self.canvas = tk.Canvas(
            left, bg="#060b12", highlightthickness=0, width=200, height=160
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.move)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        tools = row(left, 6)
        for name, cmd in [
            ("입구 보정  R", lambda: self.select("rim")),
            ("수동 지정  M", lambda: self.select("cup")),
            ("자동 복귀  A", self.reset),
            ("취소  Esc", self.cancel),
        ]:
            button(tools, name, cmd).pack(side="left", padx=(0, 6))
        self.activity = label(left, "", 14, MUTED, True)
        self.activity.pack(fill="x", pady=(0, 5))
        self.mode = label(tools, "", 13, MINT, True)
        self.mode.pack(side="right")
        test = tk.Frame(left, bg=PANEL, padx=10, pady=8)
        test.pack(fill="x")
        bar = row(test, 2)
        label(bar, "시험  ", 13, MUTED, True).pack(side="left")
        self.cup = combo(bar, ["일회용", "머그컵", "유리잔", "소주잔", "기타"], 8)
        self.light = combo(bar, ["밝음", "어두움"], 6)
        self.scene = combo(bar, CASES, 10)
        self.scene.set("옆 통과")
        self.record = button(bar, "시험 시작", self.trial, True)
        self.record.pack(side="left", padx=(0, 6))
        button(bar, "무효 처리", lambda: self.end(False)).pack(side="left")
        self.note = label(test, "", 13, MUTED, wraplength=625, justify="left")
        self.note.pack(fill="x", pady=(4, 0))
        for key, func in [
            ("r", lambda: self.select("rim")),
            ("m", lambda: self.select("cup")),
            ("a", self.reset),
            ("Escape", self.cancel),
        ]:
            root.bind("<" + key + ">", lambda e, f=func: f())
        root.protocol("WM_DELETE_WINDOW", self.close)
        if autostart:
            self.start()
            self.tick()

    def ai_details(self):
        rows = self.worker.snapshot()["events"]
        blocks = []
        for row in reversed(rows[-4:]):
            local = ", ".join(NAMES.get(x, x) for x in row["local_actions"])
            text = [f'{row["detected_at"][11:19]} UTC  ·  {local}',
                    (row["level"] or "") + " " + row["message"]]
            if row["status"] == "done":
                frames = ", ".join(map(str, row["evidence_frames"])) or "없음"
                text += [row["reason"], "근거 사진 " + frames, row["limitation"]]
            elif row["status"] == "failed":
                text.append("원인 " + row["error"])
            blocks.append(chr(10).join(text))
        messagebox.showinfo("최근 AI 판독 4건", (chr(10)*2).join(blocks)
                            or "아직 감지된 사건이 없습니다.", parent=self.root)

    def unlock(self):
        if self.packets:
            try:
                self.packets.close()
            except OSError as exc:
                self.note.config(text=f"기록 저장 오류 {exc}")
            self.packets = None
            if self.worker:
                self.worker.observe(None, "lost")
        self.cover.place_forget()
        self.canvas.delete("all")
        self.photo = None
        self.hide.config(state="normal")
        self.arm_button.config(text="자리 비움")
        if self.stream:
            self.stream.locked.clear()
        self.monitor = Monitor()
        self.item = Reading()
        self.event_time = -10
        self.last_event = ""
        self.activity.config(
            text="컵과 입구를 확인한 뒤 자리 비움을 누르세요.", fg=MUTED
        )

    def toggle(self):
        if self.log and self.log.case:
            self.note.config(text="먼저 시험을 종료하세요.")
            return
        if self.monitor.locked:
            self.unlock()
            self.note.config(
                text="고정을 해제했습니다. 다시 시작하려면 입구를 확인하세요."
            )
            return
        if (
            not self.active
            or self.frame is None
            or monotonic() - self.last > 1
            or not self.monitor.arm(self.frame, self.item)
        ):
            self.note.config(
                text="컵 위치가 불확실합니다. M으로 컵을 지정하고 R로 입구를 맞추세요."
            )
            return
        self.cancel()
        self.packets = Packets(self.log.folder, self.log.source, worker=self.worker)
        if self.worker:
            self.worker.observe(self.packets.session, "clear")
        self.demo_base = monotonic()
        self.arm_button.config(text="자리 돌아옴")
        self.hide.config(state="disabled")
        self.note.config(
            text="입구를 고정했습니다. 컵이 움직이면 돌아옴을 누르고 다시 지정하세요."
        )
        self.activity.config(text="고정 위치 관찰 중", fg=MINT)
        if self.stream:
            self.stream.locked.set()
        if self.private.get():
            self.canvas.delete("all")
            self.photo = None
            self.cover.place(x=0, y=0, relwidth=1, relheight=1)
            self.cover.lift()

    def defaults(self):
        if self.log and self.log.case:
            return
        for s, v in zip(self.sliders, (0.5, 12, 0.4)):
            s.set(v)

    def limits(self):
        a, b, c = [s.get() for s in self.sliders]
        return Limits(a, int(b), c)

    def shutdown(self):
        self.active = False
        self.frame = None
        self.unlock()
        if self.stream:
            self.stream.close()
            self.stream = None
        if self.log:
            try:
                self.end(False)
                self.log.close()
            except OSError as exc:
                self.note.config(text=f"CSV 저장 오류  {exc}")
            finally:
                self.log = None

    def close(self):
        try:
            self.shutdown()
        finally:
            self.root.destroy()

    def message(self, text):
        self.canvas.delete("all")
        self.photo = None
        self.transform = None
        self.canvas.create_text(
            24,
            30,
            text=text,
            fill=INK,
            anchor="nw",
            width=575,
            font=("Malgun Gothic", -16, "bold"),
        )

    def start(self):
        self.shutdown()
        self.reset()
        self.item = Reading()
        self.demo = self.device.get() == "모의 입력"
        source = "SIMULATED" if self.demo else "CAM" + self.device.get().split()[-1]
        size = int(self.size.get())
        try:
            self.log = Metrics(source, size, **({"root": self.out} if self.out else {}))
            if self.worker:
                self.worker.record(self.log.folder, dict(status="preview", source=source))
        except OSError as exc:
            self.fail(
                f"기록 폴더를 만들 수 없습니다. 쓰기 가능한 폴더에서 실행하세요. {exc}"
            )
            return
        self.banner.config(
            text="모의 입력   •   모델 평가 제외"
            if self.demo
            else f"{source}   •   영상 저장 안 함"
        )
        self.note.config(
            text="시험 조건을 고른 뒤 시작하고, 동작이 끝나면 시험 종료를 누르세요."
        )
        self.status.config(text="준비 중", fg=MUTED)
        self.message("입력 준비 중…")
        self.speed.config(text="")
        self.mode.config(text="")
        for widget in self.stats.values():
            widget.config(text="—")
        self.active = True
        self.started = self.last = monotonic()
        self.received = False
        if not self.demo:
            self.stream = Stream(int(source[3:]), size, self.fast.get())

    def tick(self):
        try:
            if self.active:
                now = monotonic()
                if self.demo:
                    self.show(
                        now,
                        *sample(
                            now
                            - (self.demo_base if self.monitor.locked else self.started),
                            bool(self.monitor.locked),
                        ),
                    )
                elif self.stream.error:
                    self.fail(self.stream.error)
                else:
                    try:
                        data = self.stream.results.get_nowait()
                    except Empty:
                        if not self.received:
                            self.message(self.stream.status)
                        if now - self.last > (3 if self.received else 45):
                            self.fail(
                                "입력 대기 시간이 초과됐습니다. 적용 / 재연결을 누르세요."
                            )
                    else:
                        self.show(*data)
        except Exception as exc:  # noqa: BLE001 - release resources before retry
            import traceback

            traceback.print_exc()
            self.fail(str(exc))
        if self.worker and self.worker.save_error:
            self.note.config(text=self.worker.save_error)
        self.root.after(33 if self.demo or not self.active else 4, self.tick)

    def fail(self, text):
        self.shutdown()
        self.item = Reading()
        self.status.config(text="관찰 불가", fg=MUTED)
        self.speed.config(text="")
        self.mode.config(text="")
        for widget in self.stats.values():
            widget.config(text="—")
        self.message(
            text
            + "\n\n장치 번호를 바꾸거나 모의 입력을 선택한 뒤 적용 / 재연결을 누르세요."
        )

    def show(self, t, frame, cups, hands, objects=(), timing=(0.0, None, None)):
        ui_start = monotonic()
        self.last, self.received = monotonic(), True
        if not self.demo and self.last - t > 2:
            self.fail("영상 처리가 2초 이상 지연됐습니다. 모델 크기를 줄여 보세요.")
            return
        h, w = frame.shape[:2]
        if self.prev_shape != (w, h):
            if self.prev_shape is not None:
                self.end(False)
                self.unlock()
            self.reset()
            self.prev_shape = (w, h)
        limits = self.limits()
        self.frame = frame
        self.item, common = self.monitor.step(
            frame.shape,
            cups,
            hands,
            t,
            limits,
            frame,
            objects,
            self.demo or timing[1] is not None,
        )
        self.item.capture_fps, self.item.yolo_ms, self.item.hand_ms = timing
        if self.stream:
            self.item.exposure = self.stream.exposure
            warn = " · 입력 낮음" if 0 < timing[0] < 11 else ""
            self.banner.config(
                text=f"{self.log.source} · 저장 안 함 · {self.stream.exposure}{warn}"
            )
        it = self.item
        if it.actions:
            self.last_event = "  ·  ".join(NAMES[k] for k in reversed(it.actions))
            self.event_time = t
        if self.monitor.locked:
            input_frame = illustrated(frame, hands, t - self.demo_base) if self.demo and self.worker else frame
            self.packets.update(t, input_frame, it, bool(hands))
            age = t - self.event_time
            text = (
                f"최근 동작   {self.last_event}   ·   {age:.1f}초 전"
                if self.last_event and age < 3
                else "자리 비움 · " + (it.stage or "관찰 불가")
            )
            text += "  |  " + (
                "6장 수집 중"
                if self.packets.pending is not None
                else f"6장 완료 {self.packets.ready}건 · 품질 확인 {self.packets.review}"
            )
            if self.worker:
                events = self.worker.snapshot()["events"]
                if events and events[-1]["session_id"] == self.packets.session:
                    latest = events[-1]
                    text = " · ".join(filter(None, ("NPU", latest["level"], latest["message"])))
            self.activity.config(text=text, fg="#ffbd70" if age < 2 else MUTED)
        color = COLORS[it.state]
        bgr = tuple(bytes.fromhex(color[1:])[::-1])
        if not (self.monitor.locked and self.private.get()):
            self.render(frame, hands, it, common, bgr, w, h)
        self.status.config(
            text="재확인 중"
            if it.mode == "HOLD" or (it.score is not None and it.score < 0.30)
            else LABELS[it.state],
            fg=color,
        )
        self.mode.config(
            text=it.reason
            or ("자리 비움 · 위치 고정" if self.monitor.locked else MODES[it.mode]),
            fg=color,
        )
        values = [
            "—" if it.score is None else f"{it.score:.0%}",
            f"{len(hands)}개",
            "—" if it.gap is None else f"{it.gap:.2f} 배",
            "—" if it.state == "UNKNOWN" else f"{it.area:.1f} %",
            f"{it.elapsed:.2f} 초",
        ]
        for widget, value in zip(self.stats.values(), values):
            widget.config(text=value)
        now = monotonic()
        it.ui_ms = 1000 * (now - ui_start)
        ms = 1000 * (now - t)
        self.log.update(it, bool(hands), len(cups) == 1, ms, frame.shape, limits, now)
        self.speed.config(
            text=f"{w} × {h}    입력 {it.capture_fps:.1f}    처리 {self.log.fps:.1f} FPS    {ms:.0f} ms"
        )

    def render(self, frame, hands, it, common, bgr, w, h):
        out = overlay(frame, hands, it.box, it.rim, common, bgr)
        cw, ch = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        scale = min(cw / w, ch / h)
        ww, hh = max(1, int(w * scale)), max(1, int(h * scale))
        x, y = (cw - ww) // 2, (ch - hh) // 2
        self.transform = x, y, ww, hh, w, h
        im = cv2.cvtColor(cv2.resize(out, (ww, hh)), cv2.COLOR_BGR2RGB)
        self.photo = ImageTk.PhotoImage(Image.fromarray(im))
        self.canvas.delete("all")
        self.canvas.create_image(x, y, image=self.photo, anchor="nw")
        if self.drag:
            self.draw_rect()

    def select(self, tool):
        if self.monitor.locked:
            self.note.config(text="자리 돌아옴 후에 영역을 바꿀 수 있습니다.")
            return
        if not self.active or not self.transform or self.log.case:
            return
        if tool == "rim" and not self.item.box:
            self.note.config(text="컵이 없습니다. 먼저 수동 지정을 선택하세요.")
            return
        self.drag = None
        self.tool = tool
        self.canvas.config(cursor="crosshair")
        self.note.config(
            text="컵 전체를 드래그하세요. 이후 입구 보정으로 입구를 지정할 수 있습니다."
            if tool == "cup"
            else "컵 입구를 감싸는 사각형을 드래그하세요."
        )

    def cancel(self):
        self.drag = self.tool = None
        self.canvas.config(cursor="")
        self.canvas.delete("drag")
        if not (self.log and self.log.case):
            self.note.config(
                text="영역 선택을 마쳤습니다. 자동 복귀로 보정을 초기화할 수 있습니다."
            )

    def reset(self):
        if self.monitor.locked or (self.log and self.log.case):
            return
        self.monitor = Monitor()
        self.item = Reading()
        self.cancel()

    def press(self, e):
        if self.tool and self.transform:
            self.drag = [e.x, e.y, e.x, e.y]

    def draw_rect(self):
        self.canvas.delete("drag")
        self.canvas.create_rectangle(
            *self.drag, outline=MINT, width=2, dash=(6, 4), tags="drag"
        )

    def move(self, e):
        if self.drag:
            self.drag[2:] = e.x, e.y
            self.draw_rect()

    def release(self, e):
        if not self.drag or not self.transform:
            return
        ox, oy, ww, hh, w, h = self.transform
        x, r = sorted(
            max(0, min(w, round((p - ox) * w / ww))) for p in (self.drag[0], e.x)
        )
        y, b = sorted(
            max(0, min(h, round((p - oy) * h / hh))) for p in (self.drag[1], e.y)
        )
        self.drag = None
        if r - x < 12 or b - y < 5:
            self.note.config(text="영역이 너무 작습니다. 다시 드래그하세요.")
            return
        box = x, y, r, b
        if self.tool == "cup":
            self.monitor.fix(box)
            self.item = Reading()
        elif self.item.box:
            self.monitor.correct(self.item.box, box)
            self.item = Reading()
        else:
            self.note.config(text="컵이 보이지 않습니다. 수동 지정을 사용하세요.")
            return
        self.cancel()

    def trial(self):
        if not self.active or not self.received:
            return
        if self.log.case:
            self.end(True)
            return
        self.cancel()
        if CASES[self.scene.get()] in NAMES and not self.monitor.locked:
            self.note.config(
                text="동작 시험은 먼저 자리 비움을 눌러 위치를 고정하세요."
            )
            return
        if self.scene.get() == "컵만" and (
            self.monitor.locked or self.item.mode in ("MANUAL", "ADJUST")
        ):
            self.note.config(text="컵 자동 인식 시험은 자동 복귀 후 진행하세요.")
            return
        self.monitor.restart()
        self.last_event = ""
        self.event_time = -10
        self.log.begin(
            self.scene.get(),
            self.cup.get(),
            self.light.get(),
            self.monitor.locked[2] if self.monitor.locked else self.item.mode,
            self.limits(),
        )
        for widget in self.sliders + [self.cup, self.light, self.scene]:
            widget.config(state="disabled")
        self.record.config(text="시험 종료")
        self.note.config(
            text=f"기록 중  ·  {self.scene.get()}   |   동작 후 종료하세요. 절차 실수는 무효 처리하세요."
        )

    def end(self, valid):
        if not self.log or not self.log.case:
            return
        position = None
        if valid and self.log.case["scene"] in ("컵만", "손만"):
            position = messagebox.askyesno(
                "위치 확인",
                "종료 직전 화면에서 실제 대상에 자동 검출 표시가 정확히 겹쳤나요?",
                parent=self.root,
            )
        result = self.log.finish(valid, position)
        for widget in self.sliders:
            widget.config(state="normal")
        for widget in [self.cup, self.light, self.scene]:
            widget.config(state="readonly")
        self.record.config(text="시험 시작")
        names = {
            "PASS": "성공",
            "FALSE_ALARM": "오경보",
            "MISS": "누락",
            "UNVERIFIED": "판정 보류",
            "INVALID": "무효",
        }
        self.note.config(
            text=f"{names.get(result, result)}   ·   outputs/{self.log.folder.name}/trials.csv"
        )
