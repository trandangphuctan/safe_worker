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

    [b for b in at.button if "LƯU VÀ TIẾP TỤC" in b.label][0].click().run(timeout=180)
    print("STEP2 step:", at.session_state.get("reg_wizard", {}).get("step"))
    print("STEP2 infos:", [i.value[:120] for i in at.info])
    print("STEP2 buttons:", [b.label for b in at.button])

    # Cho đồng ý sinh trắc học: tick checkbox trước, rồi mới bấm nút
    print("checkboxes:", [c.label for c in at.checkbox])
    if at.checkbox:
        at.checkbox[0].check().run(timeout=180)
    consent = [b for b in at.button if "Ghi nhận đồng ý" in b.label]
    print("consent btn:", len(consent), "disabled:", [b.disabled for b in consent])
    if consent:
        consent[0].click().run(timeout=180)
    print("AFTER CONSENT exceptions:", len(at.exception), [str(e.value)[:400] for e in at.exception])
    print("AFTER CONSENT step:", at.session_state.get("reg_wizard", {}).get("step"))
    md = " ".join(m.value for m in at.markdown)
    print("AFTER CONSENT errors:", [e.value[:200] for e in at.error])
    print("AFTER CONSENT success screen:", "sw-success" in md)
    print("AFTER CONSENT buttons:", [b.label for b in at.button])
    print("consent state:", at.session_state.get("reg_wizard"))

    # Bấm HOÀN TẤT
    done = [b for b in at.button if "HOÀN TẤT" in b.label and "TIẾP THEO" not in b.label]
    if done:
        done[0].click().run(timeout=180)
        print("AFTER DONE step:", at.session_state.get("reg_wizard"))
        print("AFTER DONE seg:", [s.value for s in at.segmented_control])
    print("CODE:", CODE)
