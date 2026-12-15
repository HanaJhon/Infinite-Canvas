# -*- coding: utf-8 -*-
"""新手引导按账号只触发一次（服务端持久化，清缓存/换设备不重复）。"""
import io
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import auth


def read(rel):
    with io.open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def main():
    with tempfile.TemporaryDirectory() as td:
        store = auth.AuthStore(td)
        a = store.create_user("tour_a", "secret123")
        b = store.create_user("tour_b", "secret123")
        assert a.get("tour_done") is False and b.get("tour_done") is False
        assert store.claim_tour_done(a["id"]) is True, "账号首次应触发引导"
        assert store.claim_tour_done(a["id"]) is False, "同账号第二次不能再触发"
        assert store.claim_tour_done(b["id"]) is True, "另一个账号应独立触发一次"
        # 模拟清缓存/换设备后重新走 claim：仍返回 False
        fresh = auth.AuthStore(td)
        assert fresh.claim_tour_done(a["id"]) is False

    js = read("static/js/canvas-tour.js")
    main_py = read("main.py")
    assert "/api/auth/tour/claim" in js, "前端没向服务端占用新手引导"
    assert "removeStoreKey(LS_KEY)" in js, "旧全局记录仍要迁移清理"
    assert '@app.post("/api/auth/tour/claim")' in main_py, "缺服务端一次性 claim 接口"
    assert "claim_tour_done" in main_py and "claim_tour_done" in read("auth.py")
    print("OK tour-once")


if __name__ == "__main__":
    main()
