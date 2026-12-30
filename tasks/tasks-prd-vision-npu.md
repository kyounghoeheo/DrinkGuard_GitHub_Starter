# 비전과 NPU 작업 목록

[요구사항 V1~V5](prd-vision-npu.md) · [연결 규격](../docs/contracts.md)

체크는 통합본의 구현 및 모의 시험 확인을 뜻한다. 실제 장비 평가는 아래에 따로 둔다.

- [x] V1 · 컵 고정, 수동 보정, 세션 전환을 구현한다. `vision/detectors.py`, `vision/state.py`, `edge/guard.py` → `vision/tests/test_vision.py`, `tests/test_guard.py`
- [x] V2 · 손, 용기, 이동 신호를 구분한다. `vision/actions.py`, `vision/position.py` → `vision/tests/test_actions.py`, `vision/tests/test_v4.py`
- [x] V3 · 여섯 장과 오프셋을 전달한다. `vision/packet.py`, `edge/signals.py` → `tests/test_signals.py`, `vision/handoff/check.py`
- [x] V4 · 전송 전 검사와 판독 응답 검증을 연결한다. `server/vlm.py`, `ai/api.py`, `ai/prompt.py`, `ai/schema.py` → `tests/test_vlm.py`, `vision/tests/test_ai.py`
- [x] V5 · 재시도와 관찰 중단 동작을 검증한다. `server/camera.py`, `server/rules.py` → `tests/test_camera.py`, `tests/test_contracts.py`
- [ ] V6 · 실제 카메라에서 잔 고정 실패, 일반 손동작과 붓기 혼동, 컵 이동·이탈을 구분해 [실험 기록지](../vision/handoff/실험기록지.csv)에 측정한다.
- [ ] V7 · 카메라와 휴대폰을 연결한 뒤 [서버 작업 6.0](tasks-prd-server-web.md)의 지연과 오경보를 함께 측정한다.
  - [12월 30일 실기기 시험](../docs/시연20번_12월30일/README.md)에서 머그컵에 사탕을 넣은 10회의 알림 시간 중앙값은 3.8초였고, 빈손 통과 10회에는 알림이 없었다. 별도로 사탕을 꺼내거나 컵을 기울일 때 L2가 5건 발생했다. 입구 가림은 추가 시험 1회만 확인했다.

## 재현

```powershell
uv run --locked python -m vision.handoff.check
uv run --locked pytest -q vision/tests tests/test_signals.py tests/test_guard.py tests/test_vlm.py tests/test_contracts.py
```

합성 사례 7건 중 6건만 정상 묶음으로 전달된다. 미완료 1건의 미전송도 확인한다. 실제 모델의 성능 수치는 별도 장비 시험에서만 기록한다.
