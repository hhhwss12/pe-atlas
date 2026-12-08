"""
한 번의 수집·올리기가 어디까지 왔는지 progress.json 에 적는다(이 PC 에만 둠).
update-now.py 의 진행 화면이 이 파일을 읽어 보여준다. 적다가 실패해도 수집에는 영향을 주지 않는다.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

FILE = Path(__file__).resolve().parent / "progress.json"

STEPS = [
    ("pull", "코드 업데이트 확인"),
    ("town", "마을 데이터 받기"),
    ("nation", "국가 데이터 받기"),
    ("resident", "주민 데이터 받기"),
    ("online", "접속자 목록 받기"),
    ("build", "사이트 파일 만들기"),
    ("auction", "거래소·전략 물자 추적"),
    ("history", "누적 기록 올리기"),
    ("pages", "사이트 올리기"),
]

_state: dict | None = None


def _ms() -> int:
    return int(time.time() * 1000)


def _save() -> None:
    if _state is None:
        return
    try:
        tmp = FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(_state, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass


def start() -> None:
    global _state
    _state = {"started": _ms(), "pid": os.getpid(), "done": False, "ok": None, "error": "",
              "steps": [{"key": k, "label": l, "state": "wait", "t0": None, "t1": None, "note": ""} for k, l in STEPS]}
    _save()


def _find(key: str):
    if _state is None:
        return None
    return next((s for s in _state["steps"] if s["key"] == key), None)


def step(key: str, note: str = "") -> None:
    """key 단계를 시작한다. 진행 중이던 앞 단계는 끝난 것으로, 건너뛴 단계는 '건너뜀'으로 둔다."""
    cur = _find(key)
    if cur is None:
        return
    for s in _state["steps"]:
        if s is cur:
            break
        if s["state"] == "run":
            s["state"], s["t1"] = "ok", _ms()
        elif s["state"] == "wait":
            s["state"] = "skip"
    cur["state"], cur["t0"], cur["note"] = "run", _ms(), note
    _save()


def note(key: str, text: str) -> None:
    s = _find(key)
    if s is not None:
        s["note"] = text
        _save()


def finish(ok: bool, error: str = "") -> None:
    if _state is None:
        return
    for s in _state["steps"]:
        if s["state"] == "run":
            s["state"], s["t1"] = ("ok" if ok else "fail"), _ms()
        elif s["state"] == "wait":
            s["state"] = "skip" if ok else "wait"
    _state.update(done=True, ok=ok, error=error, finished=_ms())
    _save()
