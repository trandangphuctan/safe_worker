import sys, time
sys.path.insert(0, "D:/DA1/demo_safe_worker")
from unittest import mock
from streamlit.testing.v1 import AppTest
import frontend.shared_admin as sa
from frontend import api_client as ac

EVENT = {"event": "scan_confirmed", "worker_id": 1, "scan_id": "abc", "registered": True,
         "face_status": "REGISTERED", "completed_at": "2026-12-02T16:00:00"}
def fake_render(**kw):
    if kw.get("key", "").startswith("face_id_wizard"):
        return dict(EVENT)
    return None

ok, data, _ = ac.login_admin("hr_demo", "hr123")
tok = data["access_token"]
ok2, me, _ = ac.get_current_admin_info(tok)

at = AppTest.from_file("D:/DA1/demo_safe_worker/_tmp_wizard_page.py")
at.session_state["admin_user"] = me
at.session_state["admin_token"] = tok

with mock.patch.object(sa, "render_face_scan_3d", side_effect=fake_render):
    at.run(timeout=180)
    at.segmented_control[0].set_value("new").run(timeout=180)

    CODE = "NXT" + str(int(time.time()) % 100000)
    txt = {t.label: t for t in at.text_input}
    txt["Mã công nhân *"].set_value(CODE)
    txt["Họ và tên *"].set_value("Công Nhân Tiếp Theo")
    txt["Số điện thoại"].set_value("0901234567")
    at.run(timeout=180)
    [b for b in at.button if "LƯU VÀ TIẾP TỤC" in b.label][0].click().run(timeout=180)
    at.checkbox[0].check().run(timeout=180)
    [b for b in at.button if "Ghi nhận đồng ý" in b.label][0].click().run(timeout=180)

    print("step:", at.session_state.get("reg_wizard", {}).get("step"))
    nxt = [b for b in at.button if "TIẾP THEO" in b.label]
    print("next btn:", len(nxt))
    nxt[0].click().run(timeout=180)
    print("exceptions:", len(at.exception), [str(e.value)[:200] for e in at.exception])
    print("after NEXT wizard:", at.session_state.get("reg_wizard"))
    print("after NEXT seg:", [s.value for s in at.segmented_control])
    print("step1 fields visible:", [t.label for t in at.text_input])
    print("CODE:", CODE)
