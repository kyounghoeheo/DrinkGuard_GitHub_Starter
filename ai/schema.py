import json
from .client import Failure

LABELS = {
    "DROP_LIKE": ("L2", "컵 위에서 무언가를 놓는 듯한 동작이 보입니다."),
    "POUR_LIKE": ("L2", "컵 위에서 다른 용기를 기울이는 동작이 보입니다."),
    "TIP": ("L1", "컵 입구에 손끝이 접근했습니다."),
    "COVER": ("L1", "컵 입구가 가려졌습니다."),
    "MOVE": ("L1", "컵이 이동했습니다."),
    "CLEAR": ("L0", "이 장면에서 특별한 동작이 확인되지 않았습니다."),
    "UNOBSERVABLE": ("UNKNOWN", "사진으로 동작을 판단하기 어렵습니다."),
}


def parse(text):
    try:
        data = json.loads(text.removeprefix("```json").removeprefix("```").removesuffix("```").strip())
        # Accept the unambiguous alias only with the matching unknown level.
        if data["action"] == "UNKNOWN" and data["level"] == "UNKNOWN":
            data["action"] = "UNOBSERVABLE"
        level, message = LABELS[data["action"]]
        frames = data["evidence_frames"]
        if (level != data["level"] or not isinstance(frames, list)
                or not all(type(n) is int and 1 <= n <= 6 for n in frames)
                or len(set(frames)) != len(frames)
                or len(frames) < {"UNKNOWN": 0, "L2": 2}.get(level, 1)):
            raise ValueError
        for k in ("reason", "limitation"):
            if not isinstance(data[k], str) or not 1 <= len(data[k].strip()) <= 400:
                raise ValueError
        limit = data["limitation"]
        if level == "L2":
            limit = "실제 투입 여부는 미확인입니다. " + limit
        return dict(action=data["action"], level=level, message=message,
                    reason=data["reason"], evidence_frames=sorted(frames), limitation=limit)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise Failure("invalid_result") from None

