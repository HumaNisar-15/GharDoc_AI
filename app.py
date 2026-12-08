"""GharDoc AI - Scan, Diagnose, and Fix!

Run locally:  streamlit run app.py
The Gemini key is read from st.secrets / environment (GEMINI_API_KEY) and never reaches the browser.
"""
import hashlib
import io
import os
from datetime import date, datetime

import streamlit as st
from PIL import Image

import ai_engine
import authentication
import config
import content
import database
import diagnosis
import pdf_report
import pricing
import product_database
import risk_rules
import ui
from i18n import is_rtl, pick, t, t as translate
from product_localization import localize_product, localize_calc
import logging

ROOT = os.path.dirname(os.path.abspath(__file__))
database.init_db()

st.set_page_config(page_title="GharDoc AI - Scan, Diagnose, and Fix!",
                   page_icon=Image.open(os.path.join(ROOT, "assets", "logo.png")),
                   layout="centered", initial_sidebar_state="collapsed")

ss = st.session_state
ss.setdefault("lang", config.DEFAULT_LANG)
ss.setdefault("page", "home")
ss.setdefault("prev", "home")
ss.setdefault("history", [])
ss.setdefault("user", None)
ss.setdefault("city", "Lahore")
LANG = ss["lang"]
RTL = is_rtl(LANG)
IMG_TYPES = ["jpg", "jpeg", "png", "webp"]

# Bottom navigation tabs and the material icon used for each.
NAV = [("home", "home"), ("history", "history"), ("rates", "payments"), ("safety", "health_and_safety"), ("more", "apps")]
NAV_KEYS = [k for k, _ in NAV]
# Secondary screens: (icon, title key, description key, icon tone). Their bottom-nav parent is in PARENT.
TOOLS = {
    "quote": ("request_quote", "tool_quote", "tool_quote_d", ""),
    "tracker": ("straighten", "tool_track", "tool_track_d", "cyan"),
    "materials": ("inventory_2", "tool_mat", "tool_mat_d", "pink"),
    "seasonal": ("partly_cloudy_day", "tool_season", "tool_season_d", "amber"),
    "settings": ("settings", "tool_settings", "tool_settings_d", ""),
}
PARENT = {"quote": "more", "tracker": "more", "seasonal": "more", "settings": "more", "materials": "rates"}
MENU = [("home", "home", "nav_home"), ("history", "history", "nav_history"), ("rates", "payments", "tool_rates"),
        ("materials", "inventory_2", "tool_mat"), ("safety", "health_and_safety", "tool_safety"),
        ("quote", "request_quote", "tool_quote"), ("tracker", "straighten", "tool_track"),
        ("seasonal", "partly_cloudy_day", "tool_season"), ("settings", "settings", "tool_settings")]


# ------------------------------------------------------------------ navigation helpers
def go(page):
    """Button callback: switch screen and remember where we came from (for the back button)."""
    if page == "materials":
        ss["rates_tab"] = "materials"
        page = "rates"
    elif page == "rates":
        ss["rates_tab"] = "rates"
    if page != ss["page"]:
        ss["prev"] = ss["page"]
    ss["page"] = page


def back_button():
    target = PARENT.get(ss["page"], "home")
    st.button(t("back"), key="back_" + ss["page"], type="tertiary", on_click=go, args=(target,),
              icon=":material/arrow_forward:" if RTL else ":material/arrow_back:")


def nav_index():
    page = PARENT.get(ss["page"], ss["page"])
    return NAV_KEYS.index(page) if page in NAV_KEYS else 0


@st.cache_data
def rates(city=None):
    return pricing.load_rates(city=city)


def current_city():
    if ss.get("user") and ss["user"].get("city"):
        return ss["user"]["city"]
    return ss.get("city") or "Lahore"


# ------------------------------------------------------------------ shared widgets
def photo_input(key, many=True):
    """Gallery / camera picker. Photos are kept in session state so they survive screen changes."""
    store, ver = key + "_store", key + "_v"
    ss.setdefault(store, [])
    ss.setdefault(ver, 0)
    cap = config.MAX_SCAN_PHOTOS if many else 1
    labels = {"gallery": ":material/photo_library: " + t("gallery"), "camera": ":material/photo_camera: " + t("camera")}
    with st.container(key="seg_" + key):
        src = st.radio(t("how_add"), ["gallery", "camera"], horizontal=True, key=key + "_src", label_visibility="collapsed",
                       format_func=labels.get)
    new = []
    if src == "gallery":
        fs = st.file_uploader(t("pick_photos"), type=IMG_TYPES, accept_multiple_files=many,
                              key="%s_up%d" % (key, ss[ver]), label_visibility="collapsed")
        new = list(fs or []) if many else ([fs] if fs else [])
    else:
        f = st.camera_input(t("take_photo"), key="%s_cam%d" % (key, ss[ver]), label_visibility="collapsed")
        new = [f] if f else []
    for f in new:
        b = f.getvalue()
        h = hashlib.md5(b).hexdigest()
        if any(h == x[0] for x in ss[store]):
            continue
        if many and len(ss[store]) >= cap:
            continue
        try:
            thumb = ai_engine.make_thumb(b, 200)
        except Exception:  # noqa: BLE001 - unreadable image file
            st.warning(t("err_parse"))
            continue
        ss[store] = (ss[store] + [(h, b, thumb)]) if many else [(h, b, thumb)]
    photos = ss[store]
    if photos:
        ui.render(ui.thumbs([x[2] for x in photos]))
        c1, c2 = st.columns([3, 2], vertical_alignment="center")
        if many:
            c1.caption(t("photos_count") % (len(photos), cap))
        if c2.button(t("clear_photos"), key=key + "_clr", type="tertiary", icon=":material/delete:"):
            ss[store] = []
            ss[ver] += 1
            st.rerun()
    elif many:
        st.caption(t("photo_hint"))
    return [x[1] for x in photos]


def show_ai_error(e):
    ui.render(ui.note(t("err_" + e.code), "danger", "cloud_off", t("err_title")))


def disclaimer():
    ui.render(ui.note(t("disc_text"), "warn", "gavel", t("disc_title")))


def tool_tile(page, col=None):
    ic, title, sub, tone = TOOLS[page]
    target = col or st
    with target.container(key="tile_" + page):
        ui.render(ui.tile(ic, t(title), t(sub), tone))
        st.button(t(title), key="open_" + page, on_click=go, args=(page,))


def tool_row(page):
    ic, title, sub, tone = TOOLS[page]
    with st.container(key="row_" + page):
        ui.render(ui.row(ic, t(title), t(sub), RTL, tone))
        st.button(t(title), key="openrow_" + page, on_click=go, args=(page,))


# ------------------------------------------------------------------ diagnosis result
def cost_block(s):
    report_lang = s.get("lang", LANG)
    def t(key):
        return translate(key, report_lang)
    city = s.get("city") or current_city()
    cost = s.get("cost") or diagnosis.build_cost_breakdown(
        s["d"]["work_ids"], city=city, area_sqft=s.get("qty", 0), lang=LANG
    )
    rows = []
    for e in cost.get("verified_labour", []):
        total = ""
        if e["total_min"] is not None:
            total = "<small>%s: Rs %s – %s</small>" % (ui.esc(t("total")), "{:,}".format(int(e["total_min"])),
                                                       "{:,}".format(int(e["total_max"])))
        rows.append('<div class="gd-cost-row"><div><b>%s</b><small>%s · %s</small></div><div class="gd-amt">Rs %s – %s%s</div></div>'
                    % (ui.esc(e["kaam"]), ui.esc(e["unit"]), ui.esc(e["shehar"]),
                       "{:,}".format(int(e["min"])), "{:,}".format(int(e["max"])), total))
    for w in cost.get("unverified_labour", []):
        rows.append('<div class="gd-cost-row"><div><b>%s</b><small>%s</small></div><div>%s</div></div>'
                    % (ui.esc(w["kaam"]), ui.esc(w["unit"]), ui.badge("muted", t("rate_unverified"), "schedule")))

    pcalc = cost.get("product_calc")
    if pcalc and pcalc.get("calculable"):
        qty_txt = "%s – %s kg (%d – %d x %s)" % (
            pcalc["total_kg_min"], pcalc["total_kg_max"], pcalc["packs_min"], pcalc["packs_max"], pcalc["pack_label"]
        )
        price_txt = ("Rs %s" % "{:,}".format(int(pcalc["unit_price_pkr"]))) if pcalc.get("unit_price_pkr") else t("not_available")
        rows.append('<div class="gd-cost-row"><div><b>%s (%s)</b><small>%s</small></div><div class="gd-amt">%s</div></div>'
                    % (ui.esc(pcalc["product_name"]), ui.esc(t("prod_price")), ui.esc(qty_txt), ui.esc(price_txt)))

    if cost.get("confirmed_total_min") is not None:
        rows.append('<div class="gd-cost-row"><div><b>%s</b></div><div class="gd-amt">Rs %s – %s</div></div>'
                    % (ui.esc(t("confirmed_total")), "{:,}".format(int(cost["confirmed_total_min"])),
                       "{:,}".format(int(cost["confirmed_total_max"]))))

    for missing in cost.get("missing_prices", []):
        rows.append('<div class="gd-cost-row"><div><b>%s</b></div><div>%s</div></div>'
                    % (ui.esc(missing["kaam"]), ui.esc(t("missing_price"))))
    if not cost.get("city_has_verified_rates"):
        body = '<p class="gd-text" style="margin-top:10px">%s</p>' % ui.esc(t("city_no_rates"))
    elif rows:
        body = "".join(rows)
    else:
        body = '<p class="gd-text" style="margin-top:10px">%s</p>' % ui.esc(t("no_price"))
    ui.render(ui.card(ui.head("payments", "%s (%s)" % (t("est_cost"), city), "", "") + '<div style="margin-top:6px">%s</div>' % body))
    if not cost.get("is_complete", False):
        ui.render(ui.note(t("incomplete_estimate"), "warn", "info"))
    if cost.get("unverified_labour"):
        st.caption(t("unverified_explanation"))
    if cost.get("missing_quantities"):
        st.caption(t("quantity_missing"))


def feedback_block(diag_id, key):
    user = ss.get("user")
    with st.expander(t("fb_title"), icon=":material/rate_review:"):
        if not user or not diag_id:
            st.caption(t("fb_login_req"))
            return
        c1, c2 = st.columns(2)
        r_all = c1.slider(t("fb_overall"), 1, 5, 5, key="fb_all_" + key)
        r_help = c2.slider(t("fb_helpful"), 1, 5, 5, key="fb_help_" + key)
        c3, c4 = st.columns(2)
        r_prod = c3.slider(t("fb_products"), 1, 5, 5, key="fb_prod_" + key)
        r_cost = c4.slider(t("fb_cost"), 1, 5, 5, key="fb_cost_" + key)
        cmts = st.text_area(t("fb_comments"), key="fb_cmt_" + key, height=70)
        if st.button(t("fb_submit"), key="fb_btn_" + key, icon=":material/send:"):
            database.save_feedback(diag_id, user["id"], r_all, r_help, r_prod, r_cost, cmts)
            st.success(t("fb_saved"))


def show_result(s, ts, key, photo_bytes=None, diag_id=None):
    report_lang = s.get("lang", LANG)
    def t(key):
        return translate(key, report_lang)
    d, level = s["d"], s["level"]
    if not d["is_wall_photo"]:
        ui.render(ui.note(t("not_wall"), "warn", "image_not_supported"))
        return
    lvl_icon = {"green": "verified", "yellow": "error", "red": "dangerous"}[level]
    top = ('<div class="gd-res-top"><span class="gd-eyebrow">%s%s</span>%s</div>'
           % (ui.icon("auto_awesome"), ui.esc(t("res_title")), ui.badge(level, t("lv_" + level), lvl_icon)))
    issue_key = "iss_" + d["issue_type"]
    body = '<h3 class="gd-res-title">%s</h3>' % ui.esc(t(issue_key))
    body += '<div class="gd-label">%s · %s: %d%%</div>' % (ui.esc(t("severity")), ui.esc(t("confidence_lbl")), int(round(d.get("confidence", 0) * 100)))
    body += ui.meter(level, risk_rules.LEVELS, [t("lvs_" + x) for x in risk_rules.LEVELS])
    if d.get("urgency"):
        body += '<div class="gd-label">%s</div><p class="gd-text">%s</p>' % (ui.esc(t("urgency_lbl")), ui.esc(d["urgency"]))
    if d["reason"]:
        body += '<div class="gd-label">%s</div><p class="gd-text">%s</p>' % (ui.esc(t("description")), ui.esc(d["reason"]))
    ui.render(ui.card(top + body, "gd-result " + level))

    if s["reasons"]:
        tone = {"green": "ok", "yellow": "warn", "red": "danger"}[level]
        ui.render(ui.note_list([t(r) for r in s["reasons"]], tone, "shield", t("why_level")))
    if s["need_more"]:
        ui.render(ui.note(t("more_photos"), "info", "add_a_photo"))

    if d.get("visible_observations"):
        ui.render(ui.card(ui.head("visibility", t("visible_obs"), "", "") + ui.bullet_list(d["visible_observations"], ic="check_circle")))
    if d["probable_causes"]:
        ui.render(ui.card(ui.head("troubleshoot", t("likely_causes"), "", "cyan") + ui.bullet_list(d["probable_causes"], ic="arrow_right")))
    if d.get("risks_if_ignored"):
        ui.render(ui.card(ui.head("warning", t("risks_ignored"), "", "amber") + ui.bullet_list(d["risks_if_ignored"], "red", "report")))

    diy = d["diy_ok"] and level == "green"
    fix = ui.head("construction", t("rec_fixes"))
    fix += '<div style="margin-top:10px">%s</div>' % ui.badge("green" if diy else "yellow", t("diy_yes") if diy else t("diy_no"),
                                                              "handyman" if diy else "engineering")
    if d.get("repair_method"):
        fix += '<p class="gd-text" style="margin-top:8px"><b>%s:</b> %s</p>' % (ui.esc(t("repair_method")), ui.esc(d["repair_method"]))
    if d["recommended_fixes"]:
        fix += ui.bullet_list(d["recommended_fixes"], "steps")
    fix += ('<div class="gd-who">%s<div><small>%s</small><b>%s</b></div></div>'
            % (ui.icon("person_search"), ui.esc(t("who_to_call")), ui.esc(t("w_" + d["worker_type"]))))
    ui.render(ui.card(fix))

    rec_prods = s.get("recommended_products") or []
    if rec_prods:
        p_items = ["%s (p. %s): %s" % (p["name"], ", ".join(str(x) for x in p.get("pages", [])), p["reason"]) for p in rec_prods]
        ui.render(ui.card(ui.head("inventory_2", t("rec_products"), "", "pink") + ui.bullet_list(p_items, ic="verified")))

    cost_block(s)

    if d.get("safety_precautions"):
        ui.render(ui.card(ui.head("health_and_safety", t("safety_prec"), "", "red") + ui.bullet_list(d["safety_precautions"], "red", "shield")))
    if d["questions"]:
        ui.render(ui.card(ui.head("forum", t("ask_worker"), "", "pink") + ui.bullet_list(d["questions"], "q", "help")))

    disclaimer()

    rec_for_pdf = {
        "report_id": s.get("report_id", diagnosis.generate_report_id()),
        "created_at": ts,
        "city": s.get("city") or current_city(),
        "d": d,
        "level": level,
        "recommended_products": rec_prods,
        "cost": s.get("cost") or {},
    }
    report_lang = s.get("lang", LANG)
    if report_lang != LANG:
        st.caption(translate("report_language_note", LANG))
    try:
        pdf_bytes = pdf_report.generate_pdf_bytes(rec_for_pdf, lang=report_lang, photo_bytes=photo_bytes)
        st.download_button(t("download_pdf"), pdf_bytes,
                           file_name="%s_%s.pdf" % (rec_for_pdf["report_id"], report_lang),
                           mime="application/pdf", key="dl_pdf_" + key, icon=":material/picture_as_pdf:")
    except Exception:
        logging.exception("PDF generation failed")
        ui.render(ui.note(t("pdf_error"), "danger", "error"))
    if key == "home" and ss.get("user") and not diag_id:
        if st.button(t("save_report"), key="save_report", icon=":material/save:"):
            try:
                thumb = ai_engine.make_thumb(photo_bytes) if photo_bytes else None
                saved_id = database.save_diagnosis(ss["user"]["id"], s["report_id"], s.get("city", current_city()),
                                                  report_lang, photo_bytes, thumb, s,
                                                  cost_dict=s.get("cost"),
                                                  product_calc_dict=(s.get("cost") or {}).get("product_calc"))
                ss["scan"] = (s, ts, photo_bytes, saved_id)
                st.rerun()
            except Exception:
                logging.exception("Saving report failed")
                ui.render(ui.note(t("save_error"), "danger", "error"))
    elif diag_id:
        st.caption(t("report_saved"))
    feedback_block(diag_id, key)
    st.caption("%s: %s" % (t("model_used"), s["model"]))


# ------------------------------------------------------------------ pages
def page_home():
    ui.render(ui.hero(t("tagline"), t("robot_alt")))
    with st.container(key="scancard"):
        ui.render(ui.head("document_scanner", t("scan_title"), t("scan_sub"), "solid"))
        imgs = photo_input("scan", many=True)
        if "note" not in ss:
            ss["note"] = ss.get("note_val", "")
        if "qty_in" not in ss:
            ss["qty_in"] = int(ss.get("qty_val", 0))
        note = st.text_area(t("tell_more"), key="note", placeholder=t("tell_more_ph"), height=90)
        ss["note_val"] = note
        with st.expander(t("area_exp"), icon=":material/square_foot:"):
            qty = st.number_input(t("sq_ft"), min_value=0, step=10, key="qty_in")
            ss["qty_val"] = qty
        clicked = st.button(t("diagnose_btn"), type="primary", key="go_scan", icon=":material/auto_awesome:")
        slot = st.empty()
    if clicked:
        if not imgs:
            ui.render(ui.note(t("add_one_photo"), "warn", "add_photo_alternate"))
        elif not ai_engine.is_configured():
            show_ai_error(ai_engine.AIUnavailable("no_key"))
        else:
            try:
                with slot.container():
                    ui.render(ui.scanbox(t("scanning"), t("scanning_sub")))
                prepped = [ai_engine.prepare_image(io.BytesIO(b)) for b in imgs]
                s = diagnosis.run_diagnosis(prepped, note, city=current_city(), area_sqft=qty, lang=LANG)
                ts = datetime.now().strftime("%d %b %Y, %I:%M %p")
                thumb = ai_engine.make_thumb(imgs[0])
                diag_id = None
                # Saving is an explicit choice. A storage error must not discard a diagnosis.
                ss["scan"] = (s, ts, imgs[0], diag_id)
                if s["d"]["is_wall_photo"] and not ss.get("user"):
                    ss["history"].insert(0, {"ts": ts, "thumb": thumb, "photo": imgs[0], "scan": s, "id": None})
            except ai_engine.AIUnavailable as e:
                show_ai_error(e)
            except Exception as e:  # noqa: BLE001
                logging.exception("Operation failed")
                ui.render(ui.note(t("err_generic"), "danger", "error"))
            finally:
                slot.empty()
    if ss.get("scan"):
        s, ts, pbytes, diag_id = ss["scan"]
        show_result(s, ts, "home", photo_bytes=pbytes, diag_id=diag_id)
    ui.render(ui.section(t("quick_tools")))
    with st.container(key="tilegrid"):
        for pair in (("quote", "tracker"), ("materials", "seasonal")):
            cols = st.columns(2)
            for col, page in zip(cols, pair):
                with col:
                    tool_tile(page)


def page_history():
    ui.render(ui.page_header(t("hist_title"), t("hist_note_saved") if ss.get("user") else t("hist_note_guest")))
    user = ss.get("user")
    if user:
        db_rows = database.list_diagnoses(user["id"])
        if not db_rows:
            ui.render(ui.empty("history", t("hist_empty"), t("hist_note")))
            st.button(t("start_scan"), type="primary", key="hist_start", on_click=go, args=("home",), icon=":material/document_scanner:")
            return
        for i, h in enumerate(db_rows):
            s = h["scan"]
            d, level = s["d"], s["level"]
            thumb_uri = ui.bytes_uri(h["thumb"]) if h["thumb"] else ""
            summary = ('<div class="gd-hist"><img src="%s" alt=""><div><b>%s</b><div style="margin:6px 0 4px">%s</div>'
                       '<small style="color:var(--muted)">%s · %s</small></div></div>'
                       % (thumb_uri, ui.esc(t("iss_" + d["issue_type"])), ui.badge(level, t("lv_" + level)),
                          ui.esc(h["created_at"]), ui.esc(h["city"])))
            with st.container(key="card_h%d" % i):
                ui.render(summary)
                with st.expander(t("view_details"), icon=":material/description:"):
                    pbytes = None
                    if h.get("photo_path") and os.path.exists(h["photo_path"]):
                        with open(h["photo_path"], "rb") as pf:
                            pbytes = pf.read()
                    show_result(s, h["created_at"], "h%d" % h["id"], photo_bytes=pbytes, diag_id=h["id"])
        if st.button(t("hist_clear"), key="hclr", icon=":material/delete_sweep:"):
            database.delete_user_history(user["id"])
            ss.pop("scan", None)
            st.rerun()
        return

    ui.render(ui.note(t("login_for_history"), "info", "person"))
    hs = ss["history"]
    if not hs:
        ui.render(ui.empty("history", t("hist_empty"), t("hist_note")))
        st.button(t("start_scan"), type="primary", key="hist_start", on_click=go, args=("home",), icon=":material/document_scanner:")
        return
    for i, h in enumerate(hs):
        s = h["scan"]
        d, level = s["d"], s["level"]
        summary = ('<div class="gd-hist"><img src="%s" alt=""><div><b>%s</b><div style="margin:6px 0 4px">%s</div>'
                   '<small style="color:var(--muted)">%s</small></div></div>'
                   % (ui.bytes_uri(h["thumb"]), ui.esc(t("iss_" + d["issue_type"])), ui.badge(level, t("lv_" + level)), ui.esc(h["ts"])))
        with st.container(key="card_h%d" % i):
            ui.render(summary)
            with st.expander(t("view_details"), icon=":material/description:"):
                show_result(s, h["ts"], "h%d" % i, photo_bytes=h.get("photo"))
    if st.button(t("hist_clear"), key="hclr", icon=":material/delete_sweep:"):
        ss["history"] = []
        ss.pop("scan", None)
        st.rerun()


def page_rates():
    ui.render(ui.page_header(t("rates_title"), t("rates_sub")))
    ss.setdefault("rates_tab", "rates")
    with st.container(key="seg_rates"):
        labels = {"rates": ":material/payments: " + t("tab_rates"), "materials": ":material/inventory_2: " + t("tab_materials")}
        tab = st.radio(t("rates_title"), ["rates", "materials"], horizontal=True, key="rates_tab", label_visibility="collapsed",
                       format_func=labels.get)
    if tab == "rates":
        default_city = current_city()
        c_idx = pricing.SUPPORTED_CITIES.index(default_city) if default_city in pricing.SUPPORTED_CITIES else 0
        sel_city = st.selectbox(t("select_city"), pricing.SUPPORTED_CITIES, index=c_idx, key="rates_city")
        df = rates(city=sel_city)
        if df.empty:
            ui.render(ui.note(t("city_no_rates"), "warn", "location_city"))
            return
        p_ids = set(pricing.priced(df, verified_only=True)["id"])
        rows = []
        for r in df.itertuples():
            name_tr = pricing.translate_rate_name(r.id, r.kaam, LANG)
            unit_tr = pricing.translate_unit(r.unit, LANG)
            if r.id in p_ids:
                price = '<span class="gd-amt">Rs %s – %s</span>' % ("{:,}".format(int(r.min_rs)), "{:,}".format(int(r.max_rs)))
                status_badge = ui.badge("green", t("rate_verified"))
            else:
                price = ui.badge("muted", t("rate_unverified"))
                status_badge = ""
            meta = ui.esc(unit_tr) + (" · %s" % ui.esc(r.shehar) if isinstance(r.shehar, str) and r.shehar else "")
            rows.append('<div class="gd-rate"><span class="id">%s</span><div class="nm"><b>%s</b><small>%s</small></div><div style="text-align:right">%s<div>%s</div></div></div>'
                        % (ui.esc(r.id), ui.esc(name_tr), meta, price, status_badge))
        head = ui.head("payments", "%s (%s)" % (t("rates_list"), sel_city), t("rates_count") % (len(df), len(p_ids)))
        ui.render(ui.card(head + '<div style="margin-top:8px">%s</div>' % "".join(rows)))
        st.caption(t("rates_note"))
    else:
        ui.render(ui.section(t("ultra_products")))
        prices = product_database.load_product_prices()
        for raw_prod in product_database.load_products():
            prod = localize_product(raw_prod, LANG)
            pages_str = ", ".join(str(p) for p in prod["catalogue_pages"])
            with st.expander("%s — %s" % (prod["name"], prod["subtitle"]), icon=":material/inventory_2:"):
                st.write(prod["description"])
                st.markdown("**%s:** %s" % (t("cat_pages"), pages_str))
                st.markdown("**%s:** %s" % (t("cat_apps"), "; ".join(prod["applications"])))
                st.markdown("**%s:** %s" % (t("cat_surfaces"), ", ".join(prod["suitable_surfaces"])))
                st.markdown("**%s:** %s" % (t("cat_coverage"), prod["coverage_text"]))
                pinfo = prices.get(prod["id"], {})
                p_disp = ("Rs %s" % "{:,}".format(int(pinfo["price_pkr"]))) if pinfo.get("price_pkr") else t("not_available")
                st.markdown("**%s:** %s" % (t("prod_price"), p_disp))
                st.markdown("**%s:** %s" % (t("cat_mixing"), prod["mixing_instructions"]))
                st.markdown("**%s:** %s" % (t("cat_method"), prod["application_method"]))
                st.markdown("**%s:** %s" % (t("cat_prec"), prod["precautions_limitations"]))
                st.markdown("**%s:** %s" % (t("cat_storage"), prod["storage_shelf_life"]))
                st.markdown("**%s:**" % t("cat_specs"))
                for spec, value in prod.get("technical_specs", {}).items():
                    st.write("%s: %s" % (spec, value))
                if prod.get("data_flags"):
                    for flag in prod["data_flags"]:
                        ui.render(ui.note(flag, "warn", "report", t("data_conflict")))

        ui.render(ui.section(t("other_materials")))
        ui.render(ui.note(t("mat_note"), "info", "info"))
        for name, use in content.MATERIALS:
            ui.render(ui.card(ui.head("inventory_2", pick(name), pick(use), "pink")))


def page_safety():
    ui.render(ui.page_header(t("safety_title"), t("safety_sub")))
    ui.render(ui.section(t("emg_numbers")))
    nums = "".join('<a class="gd-num%s" href="tel:%s">%s<div><b>%s</b><small>%s</small></div></a>'
                   % (" first" if i == 0 else "", n, ui.icon("call"), n, ui.esc(pick(label)))
                   for i, (label, n) in enumerate(content.NUMBERS))
    ui.render('<div class="gd-nums rise">%s</div>' % nums)
    st.caption(t("emg_note"))
    ui.render(ui.section(t("what_to_do")))
    for ic, title, steps in content.SAFETY:
        with st.expander(pick(title), icon=":material/%s:" % ic):
            ui.render(ui.bullet_list(pick(steps), "steps"))


def page_more():
    ui.render(ui.page_header(t("more_title"), t("more_sub")))
    for page in ("quote", "tracker", "materials", "seasonal", "settings"):
        tool_row(page)


def page_quote():
    back_button()
    ui.render(ui.page_header(t("quote_title"), t("quote_sub")))

    # 1. Product Quantity & Cost Calculator (Ultra Chemicals)
    with st.container(key="card_calc"):
        ui.render(ui.head("calculate", t("calc_title"), t("calc_sub"), "cyan"))
        prods = product_database.load_products()
        prod_map = {p["name"]: p for p in prods}
        sel_name = st.selectbox(t("select_product"), list(prod_map.keys()), key="calc_prod")
        sel_prod = prod_map[sel_name]
        c1, c2 = st.columns(2)
        area = c1.number_input(t("area_sqft"), min_value=0.0, value=100.0, step=10.0, key="calc_area")
        coats = c2.number_input(
            t("num_coats"),
            min_value=1,
            max_value=4,
            value=int(sel_prod.get("recommended_coats") or 1),
            disabled=not sel_prod.get("supports_coats", False),
            key="calc_coats",
        )
        if st.button(t("calc_btn"), type="primary", key="go_calc", icon=":material/calculate:"):
            res = localize_calc(product_database.calculate_quantity(sel_prod["id"], area, coats=coats), LANG)
            if not res.get("calculable"):
                ui.render(ui.note("%s %s" % (t("calc_disabled"), res.get("basis", "")), "warn", "info"))
            else:
                price_disp = ("Rs %s" % "{:,}".format(int(res["unit_price_pkr"]))) if res.get("unit_price_pkr") else t("not_available")
                mat_disp = (
                    "Rs %s – %s" % ("{:,}".format(int(res["material_cost_min"])), "{:,}".format(int(res["material_cost_max"])))
                    if res.get("material_cost_min") is not None
                    else t("not_available")
                )
                rows = [
                    '<div class="gd-cost-row"><div><b>%s</b></div><div class="gd-amt">%d – %d x %s</div></div>'
                    % (ui.esc(t("packs_needed")), res["packs_min"], res["packs_max"], ui.esc(res["pack_label"])),
                    '<div class="gd-cost-row"><div><b>%s</b></div><div class="gd-amt">%s – %s kg</div></div>'
                    % (ui.esc(t("total_qty")), res["total_kg_min"], res["total_kg_max"]),
                    '<div class="gd-cost-row"><div><b>%s</b></div><div class="gd-amt">%s</div></div>'
                    % (ui.esc(t("prod_price")), ui.esc(price_disp)),
                    '<div class="gd-cost-row"><div><b>%s</b></div><div class="gd-amt">%s</div></div>'
                    % (ui.esc(t("mat_cost")), ui.esc(mat_disp)),
                ]
                ui.render(ui.card("".join(rows) + '<p class="gd-text" style="margin-top:8px"><small><b>%s:</b> %s</small></p>' % (ui.esc(t("calc_basis")), ui.esc(res["basis"]))))

    # 2. Contractor Quote Checker (City-wise verified rates)
    default_city = current_city()
    c_idx = pricing.SUPPORTED_CITIES.index(default_city) if default_city in pricing.SUPPORTED_CITIES else 0
    sel_city = st.selectbox(t("select_city"), pricing.SUPPORTED_CITIES, index=c_idx, key="quote_city")
    p = pricing.priced(rates(city=sel_city), verified_only=True)
    if p.empty:
        ui.render(ui.note(t("city_no_rates"), "warn", "location_city"))
        disclaimer()
        return
    with st.container(key="card_quote"):
        opts = {
            "%s - %s (%s)" % (r.id, pricing.translate_rate_name(r.id, r.kaam, LANG), pricing.translate_unit(r.unit, LANG)): r.id
            for r in p.itertuples()
        }
        label = st.selectbox(t("work"), list(opts.keys()))
        c1, c2 = st.columns(2)
        q_qty = c1.number_input(t("quantity"), min_value=0.0, value=1.0, step=1.0)
        quote = c2.number_input(t("quote_amount"), min_value=0, value=0, step=500)
        go_q = st.button(t("check_quote"), type="primary", key="go_quote", icon=":material/fact_check:")
    if go_q:
        res = pricing.quote_check(opts[label], q_qty, quote, rates(city=sel_city))
        if not res or quote <= 0:
            ui.render(ui.note(t("quote_missing"), "warn", "edit"))
        else:
            tone = {"green": "ok", "yellow": "warn", "red": "danger"}[res["color"]]
            ui.render(ui.note("%s: Rs %s – %s" % (t("fair_range"), "{:,}".format(int(res["low"])), "{:,}".format(int(res["high"]))),
                              tone, "price_check", t("qv_" + res["verdict"])))
    disclaimer()


def page_tracker():
    back_button()
    ui.render(ui.page_header(t("track_title"), t("track_sub")))
    ui.render(ui.note(t("track_tip"), "info", "tips_and_updates"))
    with st.container(key="card_old"):
        ui.render(ui.head("history", t("older"), "", "cyan"))
        old = photo_input("old", many=False)
        old_d = st.date_input(t("date_older"), value=date.today(), key="old_d")
    with st.container(key="card_new"):
        ui.render(ui.head("update", t("newer")))
        new = photo_input("new", many=False)
        new_d = st.date_input(t("date_newer"), value=date.today(), key="new_d")
    clicked = st.button(t("compare"), type="primary", key="go_track", icon=":material/compare:")
    slot = st.empty()
    if clicked:
        if not old or not new:
            ui.render(ui.note(t("add_both"), "warn", "add_photo_alternate"))
        elif new_d <= old_d:
            ui.render(ui.note(t("track_dates_invalid"), "warn", "event"))
        elif not ai_engine.is_configured():
            show_ai_error(ai_engine.AIUnavailable("no_key"))
        else:
            try:
                with slot.container():
                    ui.render(ui.scanbox(t("comparing"), t("track_sub")))
                r, _ = ai_engine.track(ai_engine.prepare_image(io.BytesIO(old[0])), ai_engine.prepare_image(io.BytesIO(new[0])),
                                       str(old_d), str(new_d), LANG)
                ss["track"] = r
            except ai_engine.AIUnavailable as e:
                show_ai_error(e)
            except Exception as e:  # noqa: BLE001
                logging.exception("Operation failed")
                ui.render(ui.note(t("err_generic"), "danger", "error"))
            finally:
                slot.empty()
    r = ss.get("track")
    if r:
        tone = {"bigger": "danger", "same": "ok", "smaller": "ok", "unclear": "warn"}[r["change"]]
        ic = {"bigger": "trending_up", "same": "trending_flat", "smaller": "trending_down", "unclear": "help"}[r["change"]]
        ui.render(ui.note(r["explanation"], tone, ic, t("ch_" + r["change"])))
        advice = r["advice"] + (" " + t("ch_bigger_advice") if r["change"] == "bigger" else "")
        if advice.strip():
            ui.render(ui.note(advice.strip(), "info", "lightbulb"))
    disclaimer()


def page_seasonal():
    back_button()
    ui.render(ui.page_header(t("season_title"), t("season_sub")))
    keys = [("monsoon", "rainy"), ("summer", "sunny"), ("winter", "ac_unit")]
    tabs = st.tabs([":material/%s: %s" % (ic, t(k)) for k, ic in keys])
    for tab, (key, _) in zip(tabs, keys):
        with tab:
            items = content.SEASONS[key]
            done = sum(1 for i in range(len(items)) if ss.get("chk_%s_%d" % (key, i)))
            st.progress(done / len(items), text="%d / %d %s" % (done, len(items), t("progress")))
            for i, it in enumerate(items):
                st.checkbox(pick(it), key="chk_%s_%d" % (key, i))


def set_lang():
    ss["lang"] = ss["lang_widget"]
    if ss.get("user"):
        ss["user"] = authentication.update_profile(
            ss["user"]["id"], ss["user"]["full_name"], ss["user"]["city"], preferred_lang=ss["lang"]
        )


def logout_user():
    """Clear private widget values before the next screen is rendered."""
    ss["user"] = None
    for private_key in list(ss):
        if (private_key.endswith("_store") or private_key.startswith(("fb_", "prof_", "su_", "li_", "rc_"))
                or private_key in ("scan", "track", "history", "new_recovery_code", "note", "note_val", "qty_in", "qty_val", "cpw", "npw")):
            del ss[private_key]
    ss["history"] = []


def page_settings():
    back_button()
    ui.render(ui.page_header(t("settings_title")))
    with st.container(key="card_lang"):
        ui.render(ui.head("translate", t("language"), t("language_sub"), "solid"))
        ss["lang_widget"] = ss["lang"]
        with st.container(key="langpick"):
            st.radio(t("language"), list(config.LANGUAGES), key="lang_widget", label_visibility="collapsed",
                     format_func=config.LANGUAGES.get, on_change=set_lang)

    with st.container(key="card_profile"):
        ui.render(ui.head("person", t("account_title"), "", "cyan"))
        user = ss.get("user")
        if ss.get("new_recovery_code"):
            ui.render(ui.note("%s %s" % (t("recovery_save_msg"), ss["new_recovery_code"]), "warn", "key"))
        if user:
            st.caption("%s: **%s** (%s)" % (t("logged_in_as"), user["username"], user["email"]))
            p_name = st.text_input(t("name"), value=user.get("full_name", ""), key="prof_name")
            c_idx = pricing.SUPPORTED_CITIES.index(user["city"]) if user.get("city") in pricing.SUPPORTED_CITIES else 0
            p_city = st.selectbox(t("select_city"), pricing.SUPPORTED_CITIES, index=c_idx, key="prof_city")
            c1, c2 = st.columns(2)
            if c1.button(t("save_profile"), type="primary", key="btn_save_prof", icon=":material/save:"):
                ss["user"] = authentication.update_profile(user["id"], p_name, p_city, preferred_lang=ss["lang"])
                ss["city"] = p_city
                st.success(t("profile_saved"))
            c2.button(t("logout_btn"), key="btn_logout", icon=":material/logout:", on_click=logout_user)
            with st.expander(t("change_pw_btn"), icon=":material/lock_reset:"):
                cpw = st.text_input(t("curr_password"), type="password", key="cpw")
                npw = st.text_input(t("new_password"), type="password", key="npw")
                if st.button(t("change_pw_btn"), key="btn_chpw"):
                    ok, msg_key = authentication.change_password(user["id"], cpw, npw)
                    if ok:
                        st.success(t(msg_key))
                    else:
                        st.error(t(msg_key))
        else:
            t_in, t_up, t_rec = st.tabs([t("tab_login"), t("tab_signup"), t("tab_recover")])
            with t_in:
                li_id = st.text_input(t("username") + " / " + t("email"), key="li_id")
                li_pw = st.text_input(t("password"), type="password", key="li_pw")
                if st.button(t("login_btn"), type="primary", key="btn_login"):
                    ok, res = authentication.login(li_id, li_pw)
                    if ok:
                        ss["user"] = res
                        ss["city"] = res["city"]
                        ss["lang"] = res.get("preferred_lang", LANG)
                        for private_key in ("scan", "track", "prof_name", "prof_city"):
                            ss.pop(private_key, None)
                        ss.pop("new_recovery_code", None)
                        st.rerun()
                    else:
                        st.error(t(res))
            with t_up:
                su_user = st.text_input(t("username"), key="su_user")
                su_email = st.text_input(t("email"), key="su_email")
                su_name = st.text_input(t("name"), key="su_name")
                su_city = st.selectbox(t("select_city"), pricing.SUPPORTED_CITIES, key="su_city")
                su_pw = st.text_input(t("password"), type="password", key="su_pw")
                if st.button(t("signup_btn"), type="primary", key="btn_signup"):
                    ok, res = authentication.signup(su_user, su_email, su_pw, su_name, su_city, preferred_lang=ss["lang"])
                    if ok:
                        ss["user"] = res["user"]
                        ss["city"] = res["user"]["city"]
                        ss["new_recovery_code"] = res["recovery_code"]
                        st.rerun()
                    else:
                        st.error(t(res))
            with t_rec:
                rc_id = st.text_input(t("username") + " / " + t("email"), key="rc_id")
                rc_code = st.text_input(t("recovery_code"), key="rc_code")
                rc_pw = st.text_input(t("new_password"), type="password", key="rc_pw")
                if st.button(t("recover_btn"), type="primary", key="btn_recover"):
                    ok, msg_key = authentication.recover_password(rc_id, rc_code, rc_pw)
                    if ok:
                        st.success(t(msg_key))
                    else:
                        st.error(t(msg_key))

    with st.container(key="card_privacy"):
        ui.render(ui.head("lock", t("privacy_title"), t("privacy"), "pink"))
        ok = ai_engine.is_configured()
        ui.render('<div style="display:flex;align-items:center;justify-content:space-between;gap:8px"><b style="font-size:.9rem">%s</b>%s</div>'
                  % (ui.esc(t("ai_status")), ui.badge("green" if ok else "red", t("ai_ready") if ok else t("ai_missing"),
                                                       "check_circle" if ok else "error")))
        if st.button(t("hist_clear"), key="sclr", icon=":material/delete_sweep:"):
            if ss.get("user"):
                database.delete_user_history(ss["user"]["id"])
            ss["history"] = []
            ss.pop("scan", None)
            st.toast(t("hist_cleared"), icon=":material/check_circle:")


PAGES = {"home": page_home, "history": page_history, "rates": page_rates, "safety": page_safety, "more": page_more,
         "quote": page_quote, "tracker": page_tracker, "seasonal": page_seasonal, "settings": page_settings}


# ------------------------------------------------------------------ layout
def top_bar():
    with st.container(key="topbar"):
        c1, c2 = st.columns([6, 1], vertical_alignment="center")
        c1.html(ui.top_brand())
        with c2.popover(t("menu"), icon=":material/menu:", help=t("menu")):
            ui.render('<div class="gd-menu-h">%s</div>' % ui.esc(t("menu_title")))
            for page, ic, key in MENU:
                st.button(t(key), key="menu_" + page, type="tertiary", icon=":material/%s:" % ic, on_click=go, args=(page,))


def bottom_nav():
    with st.container(key="bottomnav"):
        cols = st.columns(len(NAV))
        for col, (key, ic) in zip(cols, NAV):
            with col, st.container(key="nav_" + key):
                st.button(t("nav_" + key), key="navbtn_" + key, icon=":material/%s:" % ic, on_click=go, args=(key,))


if ss["page"] not in PAGES:
    ss["page"] = "home"
ui.inject_css(RTL, nav_index(), t("drop_here"), t("drop_limit"), t("browse"))
top_bar()
PAGES[ss["page"]]()
bottom_nav()
