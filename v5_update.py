# =====================================================================
# V5 UPDATE
#  1) Medical Certificate = kapareho na ng Word form (OP-SLSU-JGE-AFA-HSU-3.0F1)
#  2) "Action Taken" na blank/lagayan ng nurse sa dulo ng bawat appointment
#  3) Client Satisfaction Measurement form (SP-SLSU-8.0F1): sasagutan ng user
#     pagkatapos mag-book ng appointment; records nasa nurse panel sa ilalim ng Medical Records
# =====================================================================

# ---------- DATABASE ----------
_init_db_v5_prev = init_db


def init_db():
    _init_db_v5_prev()
    conn = get_db()
    if not conn:
        return
    cur = conn.cursor()
    cur.execute("ALTER TABLE appointments ADD COLUMN IF NOT EXISTS action_taken TEXT")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS csm_responses (
            id SERIAL PRIMARY KEY,
            appointment_id INTEGER UNIQUE,
            user_id INTEGER NOT NULL,
            client_type TEXT, sex TEXT, age INTEGER, region TEXT, service TEXT,
            cc1 TEXT, cc2 TEXT, cc3 TEXT,
            sqd TEXT DEFAULT '{}',
            suggestions TEXT, email TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # para hindi pilitin sumagot ang mga lumang appointment bago ang update na ito
    cur.execute("CREATE TABLE IF NOT EXISTS csm_settings (k TEXT PRIMARY KEY, v TIMESTAMP)")
    cur.execute("INSERT INTO csm_settings (k, v) VALUES ('started_at', NOW()) ON CONFLICT (k) DO NOTHING")
    conn.commit()
    cur.close()


# ---------- BACKEND: Action Taken ----------
_rows_to_list_v5_prev = appointment_rows_to_list


def appointment_rows_to_list(rows):
    out = _rows_to_list_v5_prev(rows)
    if not out:
        return out
    conn = get_db()
    actions = {}
    if conn:
        cur = conn.cursor()
        try:
            cur.execute("SELECT id, action_taken FROM appointments WHERE id = ANY(%s)",
                        ([o["id"] for o in out],))
            actions = dict(cur.fetchall())
        except Exception:
            conn.rollback()
        finally:
            cur.close()
    for o in out:
        o["actionTaken"] = actions.get(o["id"]) or ""
    return out


def apt_action_v1(apt_id):
    data = request.get_json(silent=True) or {}
    text = str(data.get("action") or "").strip()[:1000]
    conn = get_db()
    if not conn:
        return jsonify(error="Database connection failed."), 500
    cur = conn.cursor()
    try:
        cur.execute("UPDATE appointments SET action_taken = %s WHERE id = %s", (text or None, apt_id))
        if cur.rowcount == 0:
            return jsonify(error="Appointment not found."), 404
        conn.commit()
        return jsonify(message="Saved."), 200
    except Exception as e:
        conn.rollback()
        return jsonify(error=str(e)), 500
    finally:
        cur.close()


app.add_url_rule("/api/appointments/<int:apt_id>/action", "apt_action",
                 nurse_required(apt_action_v1), methods=["POST"])


# ---------- BACKEND: Client Satisfaction Measurement ----------
CSM_CLIENT_TYPES = ("Citizen", "Business", "Government")


def csm_pending_v1():
    if g.user["role"] == "nurse":
        return jsonify(pending=[], profile={}), 200
    conn = get_db()
    if not conn:
        return jsonify(error="Database connection failed."), 500
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT a.id, a.date, a.time, a.type
            FROM appointments a
            WHERE a.user_id = %s AND a.status <> 'rejected'
              AND a.created_at >= COALESCE((SELECT v FROM csm_settings WHERE k = 'started_at'), NOW())
              AND NOT EXISTS (SELECT 1 FROM csm_responses c WHERE c.appointment_id = a.id)
            ORDER BY a.created_at ASC, a.id ASC
        """, (g.user["id"],))
        pending = [{"appointmentId": r[0], "date": r[1], "time": r[2], "type": r[3]} for r in cur.fetchall()]
        cur.execute("SELECT birthday, gender FROM users WHERE id = %s", (g.user["id"],))
        u = cur.fetchone() or (None, None)
        age = ""
        try:
            if u[0]:
                age = calc_age(datetime.strptime(u[0], "%Y-%m-%d").date())
        except ValueError:
            pass
        return jsonify(pending=pending, profile={"age": age, "sex": u[1] or ""}), 200
    except Exception as e:
        return jsonify(error=str(e)), 500
    finally:
        cur.close()


def csm_submit_v1():
    if g.user["role"] == "nurse":
        return jsonify(error="Not allowed."), 403
    d = request.get_json(silent=True) or {}
    try:
        apt_id = int(d.get("appointmentId"))
    except (TypeError, ValueError):
        return jsonify(error="Invalid appointment."), 400

    client_type = str(d.get("clientType") or "").strip()
    sex = str(d.get("sex") or "").strip()
    region = str(d.get("region") or "").strip()[:120]
    service = str(d.get("service") or "").strip()[:200]
    cc1 = str(d.get("cc1") or "").strip()
    cc2 = str(d.get("cc2") or "").strip()
    cc3 = str(d.get("cc3") or "").strip()
    suggestions = str(d.get("suggestions") or "").strip()[:1000]
    email = str(d.get("email") or "").strip()[:150]

    if client_type not in CSM_CLIENT_TYPES:
        return jsonify(error="Please select your client type."), 400
    if sex not in ("Male", "Female"):
        return jsonify(error="Please select your sex."), 400
    try:
        age = int(d.get("age"))
    except (TypeError, ValueError):
        return jsonify(error="Please enter a valid age."), 400
    if age < 5 or age > 120:
        return jsonify(error="Please enter a valid age."), 400
    if not region:
        return jsonify(error="Please enter your region of residence."), 400
    if cc1 not in ("1", "2", "3", "4"):
        return jsonify(error="Please answer CC1."), 400
    if cc1 == "4":
        cc2, cc3 = "5", "4"   # N/A
    else:
        if cc2 not in ("1", "2", "3", "4", "5"):
            return jsonify(error="Please answer CC2."), 400
        if cc3 not in ("1", "2", "3", "4"):
            return jsonify(error="Please answer CC3."), 400
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify(error="Invalid email address."), 400

    raw = d.get("sqd") if isinstance(d.get("sqd"), dict) else {}
    sqd = {}
    for i in range(9):
        v = str(raw.get(str(i), "")).strip().upper()
        if v not in ("1", "2", "3", "4", "5", "NA"):
            return jsonify(error="Please answer all of SQD0 to SQD8."), 400
        sqd[str(i)] = v

    conn = get_db()
    if not conn:
        return jsonify(error="Database connection failed."), 500
    cur = conn.cursor()
    try:
        cur.execute("SELECT user_id FROM appointments WHERE id = %s", (apt_id,))
        row = cur.fetchone()
        if not row or row[0] != g.user["id"]:
            return jsonify(error="Appointment not found."), 404
        cur.execute("""
            INSERT INTO csm_responses (appointment_id, user_id, client_type, sex, age, region, service,
                                       cc1, cc2, cc3, sqd, suggestions, email)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (apt_id, g.user["id"], client_type, sex, age, region, service,
              cc1, cc2, cc3, json.dumps(sqd), suggestions, email))
        conn.commit()
        return jsonify(message="Thank you for your feedback!"), 201
    except Exception as e:
        conn.rollback()
        if "unique" in str(e).lower() or "duplicate key" in str(e).lower():
            return jsonify(error="You already answered this survey."), 409
        return jsonify(error=str(e)), 500
    finally:
        cur.close()


def csm_list_v1():
    conn = get_db()
    if not conn:
        return jsonify(error="Database connection failed."), 500
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT c.id, u.name, u.role, c.client_type, c.sex, c.age, c.region, c.service,
                   c.cc1, c.cc2, c.cc3, c.sqd, c.suggestions, c.email,
                   to_char(c.created_at AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Manila', 'Mon DD, YYYY'),
                   a.date, a.time
            FROM csm_responses c
            LEFT JOIN users u ON u.id = c.user_id
            LEFT JOIN appointments a ON a.id = c.appointment_id
            ORDER BY c.created_at DESC, c.id DESC
        """)
        out = []
        for r in cur.fetchall():
            try:
                sq = json.loads(r[11] or "{}")
            except ValueError:
                sq = {}
            out.append({
                "id": r[0], "controlNo": "CSM-%04d" % r[0], "name": r[1] or "—", "role": r[2] or "",
                "clientType": r[3], "sex": r[4], "age": r[5], "region": r[6], "service": r[7],
                "cc1": r[8], "cc2": r[9], "cc3": r[10], "sqd": sq,
                "suggestions": r[12] or "", "email": r[13] or "",
                "submittedAt": r[14], "aptDate": r[15], "aptTime": r[16],
            })
        return jsonify(responses=out), 200
    except Exception as e:
        return jsonify(error=str(e)), 500
    finally:
        cur.close()


app.add_url_rule("/api/csm/pending", "csm_pending", login_required(csm_pending_v1), methods=["GET"])
app.add_url_rule("/api/csm", "csm_submit", login_required(csm_submit_v1), methods=["POST"])
app.add_url_rule("/api/csm/all", "csm_list", nurse_required(csm_list_v1), methods=["GET"])


# ---------- FRONTEND: MEDICAL CERTIFICATE (kapareho ng Word form) ----------
# blangko na linya para sa pirma (walang nakasulat na pangalan, gaya ng Word form)
_hrep('<b contenteditable="true" spellcheck="false">KRISTA KEITH C. GUERRA, RN, CHRA</b>',
      '<span class="cf md" contenteditable="true" spellcheck="false" style="min-width:240px"></span>')

# "Mr/Ms." sa request (dating "Msr")
_hrep('<span class="opt" data-v="Msr">Msr</span>', '<span class="opt" data-v="Mr">Mr</span>')
_hrep("(male ? 'Msr' : '')", "(male ? 'Mr' : '')")

# Data Privacy Notice + footer code gaya ng Word form
_CERT_PRIV = (
    "DATA PRIVACY NOTICE: This form is owned and managed by SLSU-JGE&#39;s Health Services Unit (HSU) and may collect "
    "your personal information which includes your full name and email address. The Info Unit shall process your "
    "personal information solely for the purpose mentioned herein, in compliance with the Data Privacy Act of 2012 "
    "(&quot;Act&quot;), its Implementing Rules and Regulations, its issuances and releases, and this Privacy Notice. "
    "The Info Unit shall retain your personal information as long as necessary and shall be stored in secured storage "
    "locations with only authorized personnel having access to it. As a respondent, we understand and uphold your "
    "rights under the Act. For any concerns or inquiries, please send an email to nursekrista_slsujge@slsu.edu.ph"
)
_hrep('<div class="cert-foot">OP-SLSU-JGE-AFA-HSU-3.0.F1<br>Effective: 11/23/2026</div>',
      '<div style="position:absolute;left:24px;right:24px;bottom:66px;font-family:Arial,Helvetica,sans-serif;'
      'font-size:7px;line-height:1.3;font-weight:600;text-align:justify">' + _CERT_PRIV + '</div>'
      '<div class="cert-foot" style="font-weight:400;font-size:12px">OP-SLSU-JGE-AFA-HSU-3.0F1, Rev. 1<br>'
      'Effective: 11/23/2026</div>')

# ---------- FRONTEND: ACTION TAKEN column ----------
_hrep('<th class="py-3 px-3 font-semibold text-center">Action</th>',
      '<th class="py-3 px-3 font-semibold text-center">Action</th>'
      '<th class="py-3 px-3 font-semibold whitespace-nowrap">Action Taken</th>')
_hrep('<th class="py-3 px-3 font-semibold text-center whitespace-nowrap">Action</th>',
      '<th class="py-3 px-3 font-semibold text-center whitespace-nowrap">Action</th>'
      '<th class="py-3 px-3 font-semibold whitespace-nowrap">Action Taken</th>')
_hrep_all('colspan="9"', 'colspan="10"')

_ACT_CELL = ('<td class="py-2 px-2"><input type="text" class="nx-act" value="${esc(a.actionTaken)}" '
             'placeholder="Action taken..." onkeydown="if(event.keyCode==13)this.blur()" '
             'onchange="nxSaveAction(${a.id}, this)"></td>')
HTML_CONTENT, _n = re.subn(
    r'(fa-trash"></i>\s*</button>\s*</td>)(\s*</tr>)',
    lambda m: m.group(1) + _ACT_CELL + m.group(2),
    HTML_CONTENT)
if _n != 2:
    raise RuntimeError("V5 update: action cell rows not found (%d)" % _n)

_hrep('<th class="text-center">Actions</th>',
      '<th class="text-center">Actions</th><th>Action Taken</th>')
_hrep('''<i class="fa-solid fa-print"></i></button></td>' +''',
      '''<i class="fa-solid fa-print"></i></button></td>' +
                '<td><input type="text" class="nx-act" value="' + esc(a.actionTaken) + '" placeholder="Action taken..." onkeydown="if(event.keyCode==13)this.blur()" onchange="nxSaveAction(' + a.id + ', this)"></td>' +''')

# ---------- FRONTEND: SCRIPT (Action Taken + Client Satisfaction) ----------
_V5_EXTRA = r'''
<style>
.nx-act{width:100%;min-width:190px;padding:6px 8px;border:1px solid #d1d5db;border-radius:8px;font-size:13px;background:#fff}
.nx-act:focus{outline:none;border-color:#3b82f6;box-shadow:0 0 0 3px rgba(59,130,246,.2)}
.nx-act.saved{border-color:#16a34a;background:#f0fdf4}
.nx-act.err{border-color:#dc2626}
.csmp{font-family:Arial,Helvetica,sans-serif;font-size:11px;color:#111;line-height:1.4;background:#fff;padding:14px 18px}
.csmp .abox{border:1px solid #111;padding:4px 8px;width:240px;margin-left:auto;font-size:9px;font-weight:700;line-height:1.3}
.csmp .hd{text-align:center;margin:6px 0 8px}
.csmp .hd img{height:38px;vertical-align:middle;margin-right:6px}
.csmp .hd b{font-size:13px}
.csmp .hd div{font-size:10px;font-weight:700}
.csmp .row{display:flex;flex-wrap:wrap;gap:4px 16px;margin:4px 0}
.csmp .u{border-bottom:1px solid #111;padding:0 6px;display:inline-block;min-width:70px}
.csmp .cb{display:inline-block;width:11px;height:11px;border:1px solid #111;text-align:center;line-height:10px;font-size:10px;font-weight:700;margin-right:4px;vertical-align:-1px}
.csmp .op{display:flex;align-items:flex-start;gap:2px;margin:1px 0}
.csmp .cc{display:flex;gap:10px;margin:6px 0}.csmp .cc>b{width:28px;flex-shrink:0}.csmp .cc>div{flex:1}
.csmp .two{display:grid;grid-template-columns:1fr 1fr;gap:0 14px}
.csmp table{width:100%;border-collapse:collapse;margin-top:6px}
.csmp th,.csmp td{border:1px solid #111;padding:3px 4px;font-size:9.5px}
.csmp td.c,.csmp th.c{text-align:center;width:11%}
.csmp .sg{border-bottom:1px solid #111;min-height:16px;margin:4px 0;white-space:pre-wrap}
.csmp .ft{font-size:9px;font-weight:700;margin-top:10px}
@media(max-width:700px){.csmp .two{grid-template-columns:1fr}}
</style>

<script>
(function () {
    const $ = id => document.getElementById(id);
    const LOGO = '__CSM_LOGO__';

    // ===== ACTION TAKEN (nurse) =====
    window.nxSaveAction = async function (id, el) {
        const v = el.value.trim();
        try {
            await api('/api/appointments/' + id + '/action', { method: 'POST', body: JSON.stringify({ action: v }) });
            if (typeof aptCache !== 'undefined' && aptCache[id]) aptCache[id].actionTaken = v;
            el.classList.remove('err'); el.classList.add('saved');
            setTimeout(() => el.classList.remove('saved'), 1200);
        } catch (e) {
            el.classList.add('err');
            alert(e.message);
        }
    };

    // ===== CLIENT SATISFACTION MEASUREMENT =====
    const CC1 = ["I know what a CC is and I saw this office's CC.",
                 "I know what a CC is, but I did NOT see this office's CC.",
                 "I learned of the CC only when I saw this office's CC.",
                 "I do not know what a CC is and I did not see one in this office. (Answer 'N/A' on CC2 and CC3)"];
    const CC2 = ['Easy to see', 'Somewhat easy to see', 'Difficult to see', 'Not visible at all', 'N/A'];
    const CC3 = ['Helped very much', 'Somewhat helped', 'Did not help', 'N/A'];
    const SQD = ['I am satisfied with the service that I availed.',
                 'I spent a reasonable amount of time for my transaction.',
                 "The office followed the transaction's requirements and steps based on the information provided.",
                 'The steps (including payment) I needed to do for my transaction were easy and simple.',
                 'I easily found information about my transaction from the office or its website.',
                 'I paid a reasonable amount of fees for my transaction.',
                 'I feel the office was fair to everyone, or "walang palakasan", during my transaction.',
                 'I was treated courteously by the staff, and (if asked for help) the staff was helpful.',
                 'I got what I needed from the government office, or (if denied) denial of request was sufficiently explained to me.'];
    const FACES = [['\u{1F61E}', 'Strongly Disagree'], ['\u{1F641}', 'Disagree'], ['\u{1F610}', 'Neither Agree nor Disagree'],
                   ['\u{1F642}', 'Agree'], ['\u{1F604}', 'Strongly Agree']];
    const INTRO = 'This Client Satisfaction Measurement (CSM) tracks the customer experience of government offices. Your feedback on your recently concluded transaction will help this office provide a better service. Personal information shared will be kept confidential and you always have the option to not answer this form.';
    const INSTR1 = "Check mark (\u2713) your answer to the Citizen's Charter (CC) questions. The Citizen's Charter is an official document that reflects the services of a government agency/office including its requirements, fees, and processing times among others.";
    const INSTR2 = 'For SQD 0-8, please put a check mark (\u2713) on the column that best corresponds to your answer.';

    let pending = [], profile = {}, busy = false;

    // ---------- Form ng user ----------
    function formHTML(p) {
        const today = new Date().toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' });
        const rad = (n, v, t) => '<label class="flex items-start gap-2 py-0.5 cursor-pointer text-sm"><input type="radio" name="' + n + '" value="' + v + '" class="mt-1"><span>' + t + '</span></label>';
        const grp = (n, arr) => arr.map((t, i) => rad(n, String(i + 1), '<b>' + (i + 1) + '.</b> ' + esc(t))).join('');
        const inp = 'w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm';
        const svc = 'School Clinic \u2013 ' + (p.type || 'Appointment') + ' (' + (p.date || '') + ' ' + (p.time || '') + ')';
        const faceHead = FACES.map(f => '<th class="p-2 text-center text-xs" style="min-width:70px"><div style="font-size:26px;line-height:1.1">' + f[0] + '</div>' + f[1] + '</th>').join('');
        const rows = SQD.map((q, i) => '<tr class="border-t border-gray-200"><td class="p-2 text-xs sm:text-sm"><b>SQD' + i + '.</b> ' + esc(q) + '</td>' +
            ['1', '2', '3', '4', '5', 'NA'].map(v => '<td class="text-center"><input type="radio" name="csm_sqd' + i + '" value="' + v + '"></td>').join('') + '</tr>').join('');
        return '' +
            '<div class="text-right"><div class="inline-block border border-black px-2 py-1 text-left" style="font-size:9px;font-weight:700;line-height:1.3">ANTI-RED TAPE AUTHORITY<br>Client Satisfaction Measurement Form<br>PSA Approved No. s ARTA-2242-3<br>Expires on 31 July 2022</div></div>' +
            '<div class="text-center my-3"><img src="' + LOGO + '" alt="" style="height:44px;display:inline-block;vertical-align:middle;margin-right:8px"><span class="font-bold" style="font-size:16px">SOUTHERN LUZON STATE UNIVERSITY</span><div class="font-bold text-xs">HELP US SERVE YOU BETTER!</div></div>' +
            '<p class="text-sm text-gray-700 mb-4">' + esc(INTRO) + '</p>' +
            '<div class="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-3">' +
                '<div class="sm:col-span-2 text-sm"><b>Client type:</b> ' +
                    ['Citizen', 'Business', 'Government'].map(v => '<label class="inline-flex items-center gap-1 mr-4 cursor-pointer"><input type="radio" name="csm_ct" value="' + v + '"> ' + v + (v === 'Government' ? ' (Employee or another agency)' : '') + '</label>').join('') + '</div>' +
                '<div><label class="block text-xs font-semibold text-gray-600 mb-1">Date</label><input class="' + inp + ' bg-gray-100" readonly value="' + esc(today) + '"></div>' +
                '<div class="text-sm"><b>Sex:</b> ' +
                    ['Male', 'Female'].map(v => '<label class="inline-flex items-center gap-1 mr-4 cursor-pointer"><input type="radio" name="csm_sex" value="' + v + '"' + (profile.sex === v ? ' checked' : '') + '> ' + v + '</label>').join('') + '</div>' +
                '<div><label class="block text-xs font-semibold text-gray-600 mb-1">Age</label><input type="number" id="csm_age" min="5" max="120" class="' + inp + '" value="' + esc(profile.age) + '"></div>' +
                '<div><label class="block text-xs font-semibold text-gray-600 mb-1">Region of residence</label><input type="text" id="csm_region" class="' + inp + '" placeholder="e.g. Region IV-A (CALABARZON)"></div>' +
                '<div class="sm:col-span-2"><label class="block text-xs font-semibold text-gray-600 mb-1">Service Availed</label><input type="text" id="csm_service" class="' + inp + ' bg-gray-100" readonly value="' + esc(svc) + '"></div>' +
            '</div>' +
            '<div class="text-xs text-gray-600 border-t border-gray-300 pt-3 mb-3"><b>INSTRUCTIONS:</b> ' + esc(INSTR1) + '</div>' +
            '<div class="mb-3"><div class="font-semibold text-sm mb-1">CC1 &nbsp;Which of the following best describes your awareness of a CC?</div>' + grp('csm_cc1', CC1) + '</div>' +
            '<div class="mb-3" id="csm_cc2box"><div class="font-semibold text-sm mb-1">CC2 &nbsp;If aware of CC (answered 1-3 in CC1), would you say that the CC of this office was...?</div>' + grp('csm_cc2', CC2) + '</div>' +
            '<div class="mb-4" id="csm_cc3box"><div class="font-semibold text-sm mb-1">CC3 &nbsp;If aware of CC (answered codes 1-3 in CC1), how much did the CC help you in your transaction?</div>' + grp('csm_cc3', CC3) + '</div>' +
            '<div class="text-xs text-gray-600 mb-2"><b>INSTRUCTIONS:</b> ' + esc(INSTR2) + '</div>' +
            '<div class="overflow-x-auto border border-gray-300 rounded-lg mb-4"><table class="w-full text-sm" style="min-width:640px"><thead class="bg-gray-50"><tr><th class="p-2"></th>' + faceHead +
                '<th class="p-2 text-center text-xs" style="min-width:60px"><div style="font-size:18px;line-height:1.6">N/A</div>Not Applicable</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
            '<div class="mb-3"><label class="block text-sm font-semibold text-gray-700 mb-1">Suggestions on how we can further improve our services (optional):</label><textarea id="csm_sug" rows="3" maxlength="1000" class="' + inp + '"></textarea></div>' +
            '<div class="mb-2"><label class="block text-sm font-semibold text-gray-700 mb-1">Email address (optional):</label><input type="email" id="csm_email" class="' + inp + '"></div>' +
            '<p class="text-center font-bold text-xs mt-4">THANK YOU!</p>' +
            '<p class="font-bold text-gray-600 mt-3" style="font-size:10px">SP-SLSU-8.0F1, rev. 0<br>Effective: 08/07/2023</p>';
    }

    const val = n => { const e = document.querySelector('input[name="' + n + '"]:checked'); return e ? e.value : ''; };

    function showForm(p) {
        if ($('csmModal')) return;
        const m = document.createElement('div');
        m.id = 'csmModal';
        m.className = 'fixed inset-0 overflow-auto bg-black/60 p-3 sm:p-6';
        m.style.zIndex = '70';
        m.innerHTML =
            '<div class="max-w-3xl mx-auto bg-white rounded-2xl shadow-2xl p-4 sm:p-6">' +
            '<div class="mb-4 p-3 rounded-lg bg-blue-50 text-blue-800 text-sm"><i class="fa-solid fa-circle-info mr-1"></i>Please answer this short Client Satisfaction survey about your clinic appointment before you continue.</div>' +
            formHTML(p) +
            '<p id="csmMsg" class="mt-3 text-sm font-medium"></p>' +
            '<div class="flex flex-wrap justify-end gap-2 mt-4">' +
                '<button id="csmLogout" class="px-4 py-2 bg-red-50 hover:bg-red-100 text-red-600 rounded-lg text-sm font-medium"><i class="fa-solid fa-right-from-bracket mr-1"></i>Log Out</button>' +
                '<button id="csmSubmit" class="px-5 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-semibold"><i class="fa-solid fa-paper-plane mr-1"></i>Submit</button>' +
            '</div></div>';
        document.body.appendChild(m);
        m.scrollTop = 0;
        const sync = () => {
            const na = val('csm_cc1') === '4';
            ['csm_cc2box', 'csm_cc3box'].forEach(id => {
                $(id).style.opacity = na ? '.45' : '';
                $(id).querySelectorAll('input').forEach(i => { i.disabled = na; if (na) i.checked = false; });
            });
        };
        m.querySelectorAll('input[name="csm_cc1"]').forEach(i => i.addEventListener('change', sync));
        $('csmLogout').addEventListener('click', () => logoutSystem());
        $('csmSubmit').addEventListener('click', () => submitForm(p));
    }

    async function submitForm(p) {
        const msg = $('csmMsg');
        msg.className = 'mt-3 text-sm font-medium text-orange-600';
        const data = {
            appointmentId: p.appointmentId, clientType: val('csm_ct'), sex: val('csm_sex'),
            age: $('csm_age').value.trim(), region: $('csm_region').value.trim(), service: $('csm_service').value,
            cc1: val('csm_cc1'), cc2: val('csm_cc2'), cc3: val('csm_cc3'),
            suggestions: $('csm_sug').value.trim(), email: $('csm_email').value.trim(), sqd: {}
        };
        if (!data.clientType) { msg.textContent = 'Please select your client type.'; return; }
        if (!data.sex) { msg.textContent = 'Please select your sex.'; return; }
        if (!data.age) { msg.textContent = 'Please enter your age.'; return; }
        if (!data.region) { msg.textContent = 'Please enter your region of residence.'; return; }
        if (!data.cc1) { msg.textContent = 'Please answer CC1.'; return; }
        if (data.cc1 !== '4' && (!data.cc2 || !data.cc3)) { msg.textContent = 'Please answer CC2 and CC3.'; return; }
        for (let i = 0; i < 9; i++) {
            const v = val('csm_sqd' + i);
            if (!v) { msg.textContent = 'Please answer SQD' + i + '.'; return; }
            data.sqd[i] = v;
        }
        const btn = $('csmSubmit');
        btn.disabled = true; btn.classList.add('opacity-60', 'cursor-not-allowed');
        try {
            await api('/api/csm', { method: 'POST', body: JSON.stringify(data) });
            $('csmModal').remove();
            alert('Thank you for your feedback!');
            busy = false;
            check();
        } catch (e) {
            msg.className = 'mt-3 text-sm font-medium text-red-600';
            msg.textContent = e.message;
            btn.disabled = false; btn.classList.remove('opacity-60', 'cursor-not-allowed');
        }
    }

    async function check() {
        if (busy || $('csmModal')) return;
        if (typeof currentUser === 'undefined' || !currentUser || currentUser.role === 'nurse') return;
        busy = true;
        try {
            const d = await api('/api/csm/pending');
            pending = d.pending || []; profile = d.profile || {};
            if (pending.length) showForm(pending[0]);
        } catch (e) { /* ignore */ }
        busy = false;
    }

    // ---------- Slip (para sa nurse view at print) ----------
    function slipHTML(r) {
        const ck = on => '<span class="cb">' + (on ? '&#10003;' : '&nbsp;') + '</span>';
        const op = (on, t) => '<div class="op">' + ck(on) + '<span>' + esc(t) + '</span></div>';
        const list = (arr, sel) => arr.map((t, i) => op(String(sel) === String(i + 1), (i + 1) + '. ' + t)).join('');
        const s = r.sqd || {};
        const th = FACES.map(f => '<th class="c"><div style="font-size:16px">' + f[0] + '</div>' + f[1] + '</th>').join('') + '<th class="c">N/A<br>Not Applicable</th>';
        const rows = SQD.map((q, i) => '<tr><td>SQD' + i + '. ' + esc(q) + '</td>' +
            ['1', '2', '3', '4', '5', 'NA'].map(v => '<td class="c">' + (String(s[i]) === v ? '&#10003;' : '') + '</td>').join('') + '</tr>').join('');
        return '<div class="csmp">' +
            '<div class="abox">ANTI-RED TAPE AUTHORITY<br>Client Satisfaction Measurement Form<br>PSA Approved No. s ARTA-2242-3<br>Expires on 31 July 2022</div>' +
            '<div class="row"><span>Control No: <span class="u">' + esc(r.controlNo) + '</span></span></div>' +
            '<div class="hd"><img src="' + LOGO + '" alt=""><b>SOUTHERN LUZON STATE UNIVERSITY</b><div>HELP US SERVE YOU BETTER!</div></div>' +
            '<p>' + esc(INTRO) + '</p>' +
            '<div class="row"><span>Client type: ' + ['Citizen', 'Business', 'Government'].map(v => ck(r.clientType === v) + v).join(' &nbsp; ') + '</span></div>' +
            '<div class="row"><span>Date: <span class="u">' + esc(r.submittedAt) + '</span></span><span>Sex: ' + ck(r.sex === 'Male') + 'Male ' + ck(r.sex === 'Female') + 'Female</span><span>Age: <span class="u">' + esc(r.age) + '</span></span></div>' +
            '<div class="row"><span>Region of residence: <span class="u">' + esc(r.region) + '</span></span><span>Service Availed: <span class="u">' + esc(r.service) + '</span></span></div>' +
            '<hr style="border:0;border-top:1px solid #111;margin:8px 0">' +
            '<p style="font-size:9.5px"><b>INSTRUCTIONS:</b> ' + esc(INSTR1) + '</p>' +
            '<div class="cc"><b>CC1</b><div>Which of the following best describes your awareness of a CC?' + list(CC1, r.cc1) + '</div></div>' +
            '<div class="cc"><b>CC2</b><div>If aware of CC (answered 1-3 in CC1), would you say that the CC of this office was...?<div class="two"><div>' + list(CC2.slice(0, 3), r.cc2) + '</div><div>' +
                CC2.slice(3).map((t, i) => op(String(r.cc2) === String(i + 4), (i + 4) + '. ' + t)).join('') + '</div></div></div></div>' +
            '<div class="cc"><b>CC3</b><div>If aware of CC (answered codes 1-3 in CC1), how much did the CC help you in your transaction?<div class="two"><div>' + list(CC3.slice(0, 2), r.cc3) + '</div><div>' +
                CC3.slice(2).map((t, i) => op(String(r.cc3) === String(i + 3), (i + 3) + '. ' + t)).join('') + '</div></div></div></div>' +
            '<p style="font-size:9.5px"><b>INSTRUCTIONS:</b> ' + esc(INSTR2) + '</p>' +
            '<table><thead><tr><th></th>' + th + '</tr></thead><tbody>' + rows + '</tbody></table>' +
            '<p style="margin:8px 0 2px">Suggestions on how we can further improve our services (optional):</p><div class="sg">' + esc(r.suggestions) + '</div>' +
            '<p style="margin:8px 0 2px">Email address (optional): <span class="u" style="min-width:220px">' + esc(r.email) + '</span></p>' +
            '<p style="text-align:center;font-weight:700;margin-top:8px">THANK YOU!</p>' +
            '<div class="ft">SP-SLSU-8.0F1, rev. 0<br>Effective: 08/07/2023</div></div>';
    }

    // ---------- Nurse panel: Client Satisfaction records ----------
    let records = [];
    const avgOf = r => {
        const n = Object.values(r.sqd || {}).map(Number).filter(x => x >= 1 && x <= 5);
        return n.length ? n.reduce((a, b) => a + b, 0) / n.length : null;
    };

    function buildNurse() {
        const nav = document.querySelector('#nurseSidebar nav');
        const main = document.querySelector('#nurseDashboard main');
        if (!nav || !main || $('navCsm')) return;
        const a = document.createElement('a');
        a.href = '#'; a.id = 'navCsm';
        a.className = 'sidebar-link flex items-center gap-3 px-4 py-3 rounded-lg text-blue-100';
        a.innerHTML = '<i class="fa-solid fa-face-smile w-5 text-center"></i> Client Satisfaction';
        a.addEventListener('click', e => { e.preventDefault(); showNurseTab('csm'); });
        ($('navMedrec') || $('navCert') || $('navAppointments')).insertAdjacentElement('afterend', a);
        const v = document.createElement('div');
        v.id = 'nurseViewCsm'; v.className = 'hidden fade-in';
        main.appendChild(v);
    }

    async function loadCsm() {
        const box = $('nurseViewCsm');
        box.innerHTML = '<div class="dashboard-card p-6 text-gray-400">Loading...</div>';
        try {
            records = (await api('/api/csm/all')).responses;
            renderCsm();
        } catch (e) {
            box.innerHTML = '<div class="dashboard-card p-6 text-red-500">' + esc(e.message) + '</div>';
        }
    }
    window.csmReload = loadCsm;

    function renderCsm() {
        const all = records.map(avgOf).filter(x => x !== null);
        const overall = all.length ? (all.reduce((a, b) => a + b, 0) / all.length) : null;
        const sq0 = records.map(r => Number((r.sqd || {})[0])).filter(x => x >= 1 && x <= 5);
        const pct = sq0.length ? Math.round(sq0.filter(x => x >= 4).length / sq0.length * 100) : null;
        const kpi = (icon, bg, color, label, v) =>
            '<div class="nx-kpi"><div class="ico" style="background:' + bg + ';color:' + color + '"><i class="fa-solid ' + icon + '"></i></div><div><div class="lbl">' + label + '</div><div class="val">' + v + '</div></div></div>';
        const sqdAvg = SQD.map((q, i) => {
            const n = records.map(r => Number((r.sqd || {})[i])).filter(x => x >= 1 && x <= 5);
            const av = n.length ? n.reduce((a, b) => a + b, 0) / n.length : 0;
            return '<div class="mb-2"><div class="flex justify-between text-xs text-gray-600"><span><b>SQD' + i + '</b> ' + esc(q) + '</span><b>' + (n.length ? av.toFixed(2) : '—') + '</b></div>' +
                '<div style="height:8px;background:#e2e8f0;border-radius:99px;overflow:hidden"><div style="height:8px;width:' + (av / 5 * 100) + '%;background:linear-gradient(90deg,#60a5fa,#2563eb)"></div></div></div>';
        }).join('');
        const rows = records.map((r, i) => {
            const av = avgOf(r);
            return '<tr><td class="text-center">' + (i + 1) + '</td><td class="font-semibold text-gray-700">' + esc(r.controlNo) + '</td>' +
                '<td><div class="flex items-center gap-3"><div class="nx-avatar">' + esc(r.name.trim().charAt(0).toUpperCase()) + '</div><div><div class="font-semibold text-gray-800">' + esc(r.name) + '</div><div class="text-xs text-gray-500">' + esc(r.role) + '</div></div></div></td>' +
                '<td class="max-w-xs text-gray-600"><div class="truncate" title="' + esc(r.service) + '">' + esc(r.service) + '</div></td>' +
                '<td>' + esc(r.submittedAt) + '</td>' +
                '<td class="text-center"><span class="nx-pill" style="background:#dbeafe;color:#1e40af">' + (av === null ? 'N/A' : av.toFixed(2) + ' / 5') + '</span></td>' +
                '<td class="text-center whitespace-nowrap"><button onclick="csmView(' + r.id + ')" class="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-xs font-semibold"><i class="fa-solid fa-eye mr-1"></i>View</button></td></tr>';
        }).join('');
        $('nurseViewCsm').innerHTML =
            '<div class="nx-hero mb-6 flex flex-col md:flex-row md:items-center justify-between gap-4">' +
                '<div><div class="nx-chip mb-3"><i class="fa-solid fa-face-smile"></i> Health Services Unit</div>' +
                '<h2 class="text-2xl font-bold">Client Satisfaction Records</h2>' +
                '<p class="text-sm mt-1">Answers of clients to the Client Satisfaction Measurement form after their appointment.</p></div>' +
                '<button onclick="csmReload()" class="bg-white/15 hover:bg-white/25 border border-white/30 text-white px-4 py-2 rounded-lg text-sm font-semibold self-start md:self-auto"><i class="fa-solid fa-rotate mr-2"></i>Refresh</button>' +
            '</div>' +
            '<div class="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">' +
                kpi('fa-clipboard-list', '#dbeafe', '#1d4ed8', 'Total Responses', records.length) +
                kpi('fa-star', '#fef3c7', '#b45309', 'Average Rating', overall === null ? '—' : overall.toFixed(2) + ' / 5') +
                kpi('fa-thumbs-up', '#dcfce7', '#15803d', 'Satisfied (SQD0)', pct === null ? '—' : pct + '%') +
            '</div>' +
            '<div class="grid lg:grid-cols-5 gap-6">' +
                '<div class="dashboard-card p-4 sm:p-6 lg:col-span-3" style="min-width:0"><h3 class="text-lg font-bold text-gray-800 mb-4"><i class="fa-solid fa-table-list text-blue-600 mr-2"></i>Responses</h3>' +
                    '<div class="overflow-x-auto rounded-xl border border-gray-200"><table class="nx-table w-full text-sm min-w-max"><thead><tr><th class="text-center">#</th><th>Control No.</th><th>Client</th><th>Service Availed</th><th>Date</th><th class="text-center">Average</th><th class="text-center">Action</th></tr></thead><tbody>' +
                    (rows || '<tr><td colspan="7"><div class="nx-empty"><i class="fa-regular fa-face-smile"></i><p class="font-semibold text-gray-600">No responses yet</p></div></td></tr>') +
                    '</tbody></table></div></div>' +
                '<div class="dashboard-card p-4 sm:p-6 lg:col-span-2" style="min-width:0"><h3 class="text-lg font-bold text-gray-800 mb-4"><i class="fa-solid fa-chart-simple text-blue-600 mr-2"></i>Average per Question</h3>' + sqdAvg + '</div>' +
            '</div>';
    }

    window.csmView = function (id) {
        const r = records.find(x => x.id === id);
        if (!r) return;
        let m = $('csmView');
        if (!m) {
            m = document.createElement('div');
            m.id = 'csmView';
            m.className = 'hidden fixed inset-0 overflow-auto bg-black/50 p-3 sm:p-6';
            m.style.zIndex = '60';
            m.addEventListener('click', e => { if (e.target === m) m.classList.add('hidden'); });
            document.addEventListener('keydown', e => { if (e.key === 'Escape') m.classList.add('hidden'); });
            document.body.appendChild(m);
        }
        m.innerHTML = '<div class="max-w-3xl mx-auto bg-white rounded-2xl shadow-2xl p-4">' +
            '<div class="flex justify-end gap-2 mb-3">' +
                '<button onclick="csmPrint(' + id + ')" class="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-semibold"><i class="fa-solid fa-print mr-1"></i>Print</button>' +
                '<button onclick="document.getElementById(\'csmView\').classList.add(\'hidden\')" class="px-4 py-2 bg-gray-100 hover:bg-gray-200 text-gray-700 rounded-lg text-sm font-medium">Close</button></div>' +
            '<div class="overflow-x-auto border border-gray-200 rounded-lg">' + slipHTML(r) + '</div></div>';
        m.classList.remove('hidden');
        m.scrollTop = 0;
    };

    window.csmPrint = function (id) {
        const r = records.find(x => x.id === id);
        if (!r) return;
        const css = Array.from(document.querySelectorAll('style')).map(s => s.textContent).filter(t => t.indexOf('.csmp') >= 0).join('');
        const w = window.open('', '_blank', 'width=900,height=1100');
        if (!w) { alert('Please allow pop-ups to print.'); return; }
        w.document.write('<html><head><title>Client Satisfaction ' + esc(r.controlNo) + '</title><style>' + css +
            '@page{size:8.5in 11in;margin:.4in}html,body{margin:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}</style></head><body>' + slipHTML(r) + '</body></html>');
        w.document.close(); w.focus();
        setTimeout(() => w.print(), 500);
    };

    function hook() {
        const prev = window.showNurseTab;
        window.showNurseTab = function (tab) {
            const v = $('nurseViewCsm'), nv = $('navCsm');
            if (v) v.classList.add('hidden');
            if (nv) nv.classList.remove('active');
            if (tab === 'csm') {
                ['nurseViewDashboard', 'nurseViewAppointments', 'nurseViewHistory', 'nurseViewToday', 'nurseViewMonthly', 'nurseViewCert', 'nurseViewMedrec']
                    .forEach(id => $(id) && $(id).classList.add('hidden'));
                ['navDashboard', 'navHistory', 'navAppointments', 'navToday', 'navMonthly', 'navCert', 'navMedrec']
                    .forEach(id => $(id) && $(id).classList.remove('active'));
                v.classList.remove('hidden');
                nv.classList.add('active');
                loadCsm();
                const sb = $('nurseSidebar');
                if (window.innerWidth < 768 && sb && !sb.classList.contains('-translate-x-full')) toggleNurseSidebar();
            } else {
                prev(tab);
            }
        };

        // pagkatapos mag-book ng appointment -> lalabas ang survey
        const so = window.submitAppointment;
        window.submitAppointment = async function () {
            const r = await so.apply(this, arguments);
            setTimeout(check, 300);
            return r;
        };

        // pagka-login ng user, kung may hindi pa nasasagutan -> lalabas ulit
        const od = window.openDashboard;
        window.openDashboard = function () {
            od.apply(this, arguments);
            setTimeout(check, 700);
        };

        const lo = window.logoutSystem;
        window.logoutSystem = async function () {
            const r = await lo.apply(this, arguments);
            if (typeof currentUser !== 'undefined' && !currentUser) {
                const m = $('csmModal'); if (m) m.remove();
                busy = false;
            }
            return r;
        };
    }

    document.addEventListener('DOMContentLoaded', () => { buildNurse(); hook(); });
})();
</script>
'''

_V5_EXTRA = _V5_EXTRA.replace("__CSM_LOGO__", _LOGOS["L"])
_hrep("\n</body>\n</html>", _V5_EXTRA + "\n</body>\n</html>")

