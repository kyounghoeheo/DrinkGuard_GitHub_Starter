import argparse
import tkinter as tk

from .ui import Dashboard


def main():
    parser = argparse.ArgumentParser(description="DrinkGuard 실시간 인식")
    parser.add_argument(
        "--demo", action="store_true", help="카메라 없이 모의 입력 사용"
    )
    parser.add_argument("--camera", type=int, default=0, choices=range(6))
    parser.add_argument("--size", type=int, default=512, choices=(320, 416, 512, 640))
    parser.add_argument("--npu", action="store_true", help="Send approved cup crops to Furiosa")
    parser.add_argument("--model", choices=("gemma", "exaone"), default="gemma")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    root = tk.Tk()
    worker = server = None
    try:
        if args.npu:
            from tkinter import messagebox
            from ai.client import credential, Failure, MODELS
            name = "EXAONE 4.5 (fast)" if args.model == "exaone" else "Gemma 4"
            from ai.events import serve
            from ai.worker import Worker
            root.withdraw()
            if not messagebox.askokcancel(
                f"DrinkGuard · Furiosa NPU · {name}",
                "자리 비움 중 사건마다 컵 주변 사진 6장을 퓨리오사 서버에 전송합니다. "
                "사진은 저장하지 않고 판독 내용과 시간은 PC에 자동 저장합니다. "
                "얼굴이나 개인정보가 나오지 않는 승인된 시연 환경에서만 사용하세요. "
                "자동 얼굴 검사는 일부 얼굴을 놓칠 수 있습니다. 계속할까요?", parent=root):
                return
            try:
                credential()
                worker = Worker(model=MODELS[args.model])
                server = serve(worker, args.port)
            except (Failure, OSError) as exc:
                messagebox.showerror("NPU 시작 실패", str(exc), parent=root)
                return
            root.deiconify()
        Dashboard(root, args.demo, args.camera, args.size, worker=worker)
        if worker:
            root.title(f"DrinkGuard v4 | Furiosa {name} | 127.0.0.1:{server.server_port}")
        root.mainloop()
    finally:
        if worker:
            worker.close()
        if server:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
