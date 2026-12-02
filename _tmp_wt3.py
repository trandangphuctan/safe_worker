import sys, time
sys.path.insert(0, "D:/DA1/demo_safe_worker")
from unittest import mock
from streamlit.testing.v1 import AppTest
import frontend.shared_admin as sa
from frontend import api_client as ac

EVENT = {"event": "scan_confirmed", "worker_id": 1, "scan_id": "abc", "registered": True,
         "face_status": "REGISTERED", "completed_at": "2026-12-02T16:00:00"}
def fake_render(**kw):
    if kw.get("key","").startswith("face_id_wizard"):
        return dict(EVENT)
    return None

ok, data, msg = ac.login_admin("hr_demo", "hr123")
tok = data["access_token"]
ok2, me, _ = ac.get_current_admin_info(tok)

at = AppTest.from_file("D:/DA1/demo_safe_worker/_tmp_wizard_page.py")
at.session_state["admin_user"] = me
at.session_state["admin_token"] = tok

with mock.patch.object(sa, "render_face_scan_3d", side_effect=fake_render):
    at.run(timeout=180)
    at.segmented_control[0].set_value("new").run(timeout=180)

    CODE = "WIZ" + str(int(time.time()) % 100000)
    txt = {t.label: t for t in at.text_input}
    txt["Mã công nhân *"].set_value(CODE)
    txt["Họ và tên *"].set_value("Công Nhân Wizard")
    txt["Số điện thoại"].set_value("0901234567")
    at.run(timeout=180)
    print("after fill exceptions:", len(at.exception), [str(e.value)[:200] for e in at.exception])

    # Bấm LƯU VÀ TIẾP TỤC
    btns = [b for b in at.button if "LƯU VÀ TIẾP TỤC" in b.label]
    print("save btn found:", len(btns))
    btns[0].click().run(timeout=180)
    print("after save exceptions:", len(at.exception), [str(e.value)[:300] for e in at.exception])
    md = " ".join(m.value for m in at.markdown)
    print("step2 shown:", "Đăng ký khuôn mặt" in md or "Face ID" in md)
    print("summary block:", "sw-summary" in md)
    print("errors:", [e.value[:150] for e in at.error])
    print("infos:", [i.value[:120] for i in at.info])
    print("buttons now:", [b.label for b in at.button][:8])
    print("session step:", at.session_state.get("reg_wizard"))
