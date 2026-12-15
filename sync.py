from playwright.sync_api import sync_playwright
import requests
from icalendar import Calendar
from datetime import datetime, timedelta, date, timezone
import time
import os

USER_ID = "alex.kim"
USER_PW = "790405"
ICAL_URL = "https://calendar.google.com/calendar/ical/baf6cf7a0759ad75dd0fc053b7aa290258e3151f4b8e4d7c02783d88c879e92c%40group.calendar.google.com/private-6538be901e8bce62e50fcfc066055567/basic.ics"

SYNCED_FILE = "synced_events.txt"
KST = timezone(timedelta(hours=9))

def get_synced_uids():
    if not os.path.exists(SYNCED_FILE):
        return set()
    with open(SYNCED_FILE, "r", encoding="utf-8") as f:
        return set(line.strip() for line in f if line.strip())

def save_synced_uid(uid):
    with open(SYNCED_FILE, "a", encoding="utf-8") as f:
        f.write(uid + "\n")

def fetch_new_events():
    print("구글 'ACI 업무' 캘린더에서 새 일정을 확인하는 중...")
    resp = requests.get(f"{ICAL_URL}?nocache={int(time.time())}")
    cal = Calendar.from_ical(resp.content)
    synced_uids = get_synced_uids()
    new_events = []
    today_str = datetime.now(KST).strftime("%Y-%m-%d")

    for component in cal.walk():
        if component.name == "VEVENT":
            uid = str(component.get("uid"))
            if uid in synced_uids:
                continue

            summary = str(component.get("summary", "업무 일정"))
            title = summary if summary.startswith("<김정호>") else f"<김정호> {summary}"

            dtstart = component.get("dtstart").dt
            dtend_prop = component.get("dtend")
            dtend = dtend_prop.dt if dtend_prop else None

            if isinstance(dtstart, date) and not isinstance(dtstart, datetime):
                is_all_day = True
                start_date = dtstart.strftime("%Y-%m-%d")
                if dtend and isinstance(dtend, date) and not isinstance(dtend, datetime):
                    actual_end = max(dtstart, dtend - timedelta(days=1))
                    end_date = actual_end.strftime("%Y-%m-%d")
                else:
                    end_date = start_date
                start_time, end_time = "09:00", "18:00"
            else:
                is_all_day = False
                if dtstart.tzinfo is not None:
                    dtstart = dtstart.astimezone(KST)
                start_date = dtstart.strftime("%Y-%m-%d")
                start_time = dtstart.strftime("%H:%M")

                if dtend:
                    if dtend.tzinfo is not None:
                        dtend = dtend.astimezone(KST)
                    if (dtend - dtstart) <= timedelta(hours=1):
                        dtend = dtstart + timedelta(hours=2)
                else:
                    dtend = dtstart + timedelta(hours=2)
                end_date = dtend.strftime("%Y-%m-%d")
                end_time = dtend.strftime("%H:%M")

            if end_date >= today_str:
                new_events.append({
                    "uid": uid,
                    "title": title,
                    "is_all_day": is_all_day,
                    "start_date": start_date,
                    "start_time": start_time,
                    "end_date": end_date,
                    "end_time": end_time
                })
    return new_events

def click_calendar_menu(context):
    for pg in reversed(context.pages):
        for f in pg.frames:
            try:
                cals = f.locator("text=캘린더")
                for i in range(cals.count()):
                    el = cals.nth(i)
                    if el.is_visible():
                        tag = el.evaluate("e => e.tagName")
                        if tag in ("TH", "TD"):
                            continue
                        try:
                            el.click(timeout=5000)
                        except Exception:
                            el.click(force=True)
                            el.evaluate("e => (e.closest('a, li, button') || e).click()")
                        print(f"   -> 상단 '캘린더' 메뉴 클릭 성공! (태그: {tag})")
                        return True
            except Exception:
                pass
    return False

def register_to_groupware(events):
    if not events:
        print("현재 새로 등록할 일정이 없습니다!")
        return

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1920, "height": 1080})
        page = context.new_page()
        context.on("page", lambda pg: pg.on("dialog", lambda d: d.accept()))
        page.on("dialog", lambda d: d.accept())

        print("1. 회사 그룹웨어 로그인 중...")
        for nav_try in range(2):
            try:
                page.goto("http://gw.acichemical.com/gw/sub/common/login/cmmLogin.do", timeout=90000, wait_until="domcontentloaded")
                break
            except Exception as e:
                if nav_try == 1:
                    raise e
                time.sleep(3)

        page.fill("#cmmLogin_userId", USER_ID)
        page.fill("input[type='password']", USER_PW)
        page.press("input[type='password']", "Enter")

        for _ in range(20):
            time.sleep(2)
            curr = context.pages[-1]
            if "cmmLogin" in curr.url:
                try:
                    ok_btns = curr.locator("button:visible, a:visible, input[type='button']:visible")
                    for idx in range(ok_btns.count()):
                        txt = (ok_btns.nth(idx).inner_text() or ok_btns.nth(idx).get_attribute("value") or "").strip()
                        if txt in ("확인", "예", "OK"):
                            ok_btns.nth(idx).click(timeout=2000)
                except Exception:
                    pass
            else:
                try:
                    if "캘린더" in curr.evaluate("() => document.body ? document.body.innerText : ''"):
                        break
                except Exception:
                    pass

        print("2. 상단 '캘린더' 메뉴 클릭...")
        for _ in range(10):
            if click_calendar_menu(context):
                break
            time.sleep(2)

        for wait_idx in range(15):
            time.sleep(2)
            ready = False
            for pg in context.pages:
                for f in pg.frames:
                    try:
                        btns = f.locator("text=일정추가")
                        if any(btns.nth(i).is_visible() for i in range(btns.count())):
                            ready = True
                            break
                    except Exception:
                        pass
                if ready:
                    break
            if ready:
                break
            if wait_idx == 6:
                click_calendar_menu(context)

        for ev in events:
            print(f"👉 일정 등록 시작: {ev['title']} ({ev['start_date']})")
            clicked_add = False
            for _ in range(7):
                for pg in context.pages:
                    for f in pg.frames:
                        try:
                            btns = f.locator("text=일정추가")
                            for i in range(btns.count() - 1, -1, -1):
                                if btns.nth(i).is_visible():
                                    try:
                                        btns.nth(i).click(timeout=3000)
                                    except Exception:
                                        btns.nth(i).click(force=True)
                                    clicked_add = True
                                    print("   -> '일정추가' 버튼 클릭 성공!")
                                    break
                        except Exception:
                            pass
                        if clicked_add:
                            break
                    if clicked_add:
                        break
                if clicked_add:
                    break
                time.sleep(2)

            popup_target = None
            for _ in range(10):
                time.sleep(1)
                for pg in context.pages:
                    for f in pg.frames:
                        try:
                            if f.locator("#scdEventForm_eventSubject, input[placeholder*='이벤트 제목']").count() > 0:
                                popup_target = f
                                break
                        except Exception:
                            pass
                    if popup_target:
                        break
                if popup_target:
                    break

            if not popup_target:
                print("❌ 팝업창을 찾지 못했습니다.")
                continue

            popup_target.locator("#scdEventForm_eventSubject, input[placeholder*='이벤트 제목']").first.fill(ev["title"])
            time.sleep(0.5)

            all_day_cb = popup_target.locator("tr:has-text('기간') input[type='checkbox']").first
            date_inputs = popup_target.locator("tr:has-text('기간') input[type='text']")

            if ev.get("is_all_day"):
                if not all_day_cb.is_checked():
                    all_day_cb.check()
                time.sleep(0.5)
                vis = [date_inputs.nth(i) for i in range(date_inputs.count()) if date_inputs.nth(i).is_visible()]
                if len(vis) >= 4:
                    vis[0].fill(ev["start_date"])
                    vis[2].fill(ev["end_date"])
                elif len(vis) >= 2:
                    vis[0].fill(ev["start_date"])
                    vis[1].fill(ev["end_date"])
            else:
                if all_day_cb.is_checked():
                    all_day_cb.uncheck()
                time.sleep(0.5)
                if date_inputs.count() >= 4:
                    date_inputs.nth(0).fill(ev["start_date"])
                    date_inputs.nth(1).fill(ev["start_time"])
                    date_inputs.nth(2).fill(ev["end_date"])
                    date_inputs.nth(3).fill(ev["end_time"])

            popup_target.evaluate("""() => {
                const rows = Array.from(document.querySelectorAll('tr'));
                const calRow = rows.find(r => r.innerText && r.innerText.includes('캘린더') && r.offsetParent !== null);
                if (!calRow) return;
                const sel = calRow.querySelector('select');
                if (sel) {
                    const opt = Array.from(sel.options).find(o => o.text.includes('ACI-KOREA'));
                    if (opt) { sel.value = opt.value; sel.dispatchEvent(new Event('change', { bubbles: true })); }
                }
                const trigger = calRow.querySelector('.select_box, .combobox, .btn_drop, button, a, div, span');
                if (trigger) trigger.click();
                const aciItem = Array.from(calRow.querySelectorAll('li, label, a, span')).find(el => el.textContent && el.textContent.trim() === 'ACI-KOREA');
                if (aciItem) aciItem.click();
                Array.from(calRow.querySelectorAll('input[type="checkbox"], input[type="radio"]')).forEach(cb => {
                    const pt = cb.parentElement ? cb.parentElement.textContent : '';
                    if (pt.includes('내 캘린더') && cb.checked) cb.click();
                    if (pt.includes('ACI-KOREA') && !cb.checked) cb.click();
                });
            }""")
            time.sleep(1)

            popup_target.locator("#scdEventForm_eventSubject, input[placeholder*='이벤트 제목']").first.click()
            time.sleep(0.5)

            popup_target.evaluate("""() => {
                const saveBtns = Array.from(document.querySelectorAll('button, a, input[type="button"], span')).filter(el => {
                    const txt = (el.textContent || el.value || '').trim();
                    return txt === '저장' && el.offsetParent !== null;
                });
                if (saveBtns.length > 0) saveBtns[saveBtns.length - 1].click();
            }""")

            save_synced_uid(ev["uid"])
            print("✅ 등록 완료!")
            time.sleep(4)

        time.sleep(3)
        browser.close()

if __name__ == "__main__":
    new_ev = fetch_new_events()
    register_to_groupware(new_ev)
