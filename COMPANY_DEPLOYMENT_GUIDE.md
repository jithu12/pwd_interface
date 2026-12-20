# Accessibility Hub — Company Deployment & Configuration Guide

Everything you need to change, configure, and set up to move **Accessibility Hub** from local development into your company environment.

> **Important:** Never copy the local `.env` file, dummy passwords (`demo123`), test SMTP credentials (Ethereal), or personal test email addresses into production.

---

## Quick Checklist

- [ ] Provision a PostgreSQL database and dedicated non-superuser DB account
- [ ] Create production `.env` with company `SECRET_KEY`, DB, SMTP, and recipient emails
- [ ] Update hardcoded support email addresses (`accessibility-support@sg.com`) and login placeholder (`you@sg.com`)
- [ ] Review office names if your company has offices other than **Bengaluru** and **Chennai**
- [ ] Run Alembic database migrations (`flask db upgrade`)
- [ ] Seed the 5 RBAC roles, permissions, optional communication phrases, and your first real **Admin** user
- [ ] Configure persistent storage for uploaded videos and blog images
- [ ] Run behind a production WSGI server (**Gunicorn** / **Waitress**) + reverse proxy (**Nginx** / **IIS**) with HTTPS
- [ ] Verify SMTP sending for all 3 interpreter emails + check `/healthz` and `/admin/email-outbox`

---

## 1. Environment Variables (`.env`)

Create a fresh `.env` file in the project root (or inject these as OS / Kubernetes / CI secrets).

```ini
# ---- Flask Core ----
FLASK_APP=app
FLASK_ENV=production
# Generate with: python -c "import secrets; print(secrets.token_hex(32))"
SECRET_KEY=<STRONG_64_CHAR_RANDOM_SECRET>
APP_TIMEZONE=Asia/Kolkata
# MUST be False in production
DEMO_ROLE_SWITCH=False

# ---- Database (PostgreSQL) ----
DB_HOST=<company-postgres-host>
DB_PORT=5432
DB_NAME=accessibility_hub
DB_USER=a11y_hub_app
DB_PASSWORD=<STRONG_DB_PASSWORD>

# ---- Company SMTP Server ----
# IMPORTANT: Do NOT use "mailpit" in production (app/config.py blocks non-localhost hosts in mailpit mode).
MAIL_MODE=production
SMTP_HOST=<smtp.yourcompany.com>
SMTP_PORT=587
SMTP_USE_TLS=true
SMTP_USE_SSL=false
SMTP_USERNAME=<smtp-service-account-or-blank>
SMTP_PASSWORD=<smtp-password-or-blank>
MAIL_FROM_ADDRESS=accessibility-hub@<yourcompany.com>
MAIL_FROM_NAME="Accessibility Hub"

# ---- Workflow Recipient Emails ----
# Internal team notified when a new interpreter request is submitted
INTERPRETER_COORDINATION_TO=interpreter-coordination@<yourcompany.com>

# Single external interpreter vendor (used for both Bengaluru & Chennai)
VSHESH_TO=<vendor-booking-email>
# Optional comma-separated CC list for V-Shesh emails
VSHESH_CC=

# Office-specific Security gate-pass recipients (VSHESH_TO is auto-CC'd on offline gate-pass emails)
SECURITY_BENGALURU_TO=security-bengaluru@<yourcompany.com>
SECURITY_CHENNAI_TO=security-chennai@<yourcompany.com>

# ---- Business Rules ----
INTERPRETER_MIN_NOTICE_DAYS=4
```

### SMTP Configuration Notes
| Scenario | Settings |
|---|---|
| **STARTTLS (standard, port 587)** | `SMTP_PORT=587`, `SMTP_USE_TLS=true`, `SMTP_USE_SSL=false` |
| **Implicit SSL/TLS (port 465)** | `SMTP_PORT=465`, `SMTP_USE_TLS=false`, `SMTP_USE_SSL=true` |
| **Internal anonymous relay (port 25)** | `SMTP_PORT=25`, `SMTP_USE_TLS=false`, `SMTP_USE_SSL=false`, leave `SMTP_USERNAME` & `SMTP_PASSWORD` empty |

> **Code behavior to know:**
> - `app/config.py` enforces a safety guard when `MAIL_MODE=mailpit` (it refuses non-localhost hosts or credentials). Use `MAIL_MODE=production` (or `smtp`) for your company server.
> - `app/services/email_service.py` uses Python's `smtplib` with a 15-second timeout and records every attempt in the `email_outbox` table.
> - If your company SMTP uses a **private internal CA certificate**, install the CA cert in the server OS trust store (or set `SSL_CERT_FILE`) so `ssl.create_default_context()` trusts it.
> - No outbound internet? Note that `app/templates/base.html` loads **Inter / JetBrains Mono** (Google Fonts), **Bootstrap Icons** (`cdn.jsdelivr.net`), and **HTMX** (`unpkg.com`) from CDNs. If your corporate network blocks external CDNs, download and self-host those files under `app/static/`.

---

## 2. Hardcoded Emails, Labels & Code References to Change

Search and update these company-specific strings before launch:

### Support Email (`accessibility-support@sg.com`) & Placeholder (`you@sg.com`)
| File | Line(s) | What's there |
|---|---:|---|
| `app/templates/auth/login.html` | 349 | `placeholder="you@sg.com"` |
| `app/templates/auth/login.html` | 389, 401 | `mailto:accessibility-support@sg.com` (Forgot password / Contact support) |
| `app/templates/employee/about.html` | 140 | `mailto:accessibility-support@sg.com` |
| `app/templates/errors/error.html` | 213, 215 | `mailto:accessibility-support@sg.com` |
| `app/templates/knowledge/guide_empty.html` | 80 | `mailto:accessibility-support@sg.com` |

### Branding ("SG" / "Accessibility Hub")
If you want to change the **SG** badge/wording to your company initials/name, check:
- `app/templates/base.html` (`logo-mark` = `SG`, `logo-text` = `Accessibility Hub`, footer)
- `app/templates/auth/login.html` (`logo-mark` = `SG`)
- `app/templates/emails/_base.html` (email header badge `SG`)
- `app/templates/preferences/card.html` (`SG Hub` badge)
- `app/templates/employee/about.html` (`SG Accessibility Hub` + author credit)

### Office Locations (Currently: `bengaluru` & `chennai`)
If your company uses different office locations, update:
1. `app/models/interpreter.py` — `SGOffice` enum (`BENGALURU`, `CHENNAI`) + create a new Alembic migration
2. `app/config.py` — `InterpreterConfig` fields (`security_*_to`)
3. `app/services/email_service.py` — `get_security_email_for_office()`
4. `app/interpreter/forms.py` — `sg_office` dropdown choices
5. `app/templates/admin/user_form.html` & `app/templates/admin/team_form.html` — office dropdowns
6. `app/templates/interpreter/detail.html` — `email_labels` dict (`security_gatepass_*`)

### External Vendor ("V-Shesh")
If your company uses a different interpreter agency, update the label text in:
- `app/templates/emails/interpreter_vshesh_request.html` / `.txt`
- `app/templates/emails/interpreter_gatepass_request.html` / `.txt`
- `app/templates/interpreter/detail.html` (`Send to V-Shesh` button & approval modal labels)
- `app/templates/base.html` (`Interpreter / V-Shesh Videos` sidebar label)
- `app/interpreter/routes.py` (flash messages & email subjects)

---

## 3. PostgreSQL Database Setup

### Step 3.1 — Create Database & Dedicated User
Connect to PostgreSQL as an admin (`psql -U postgres`) and run:

```sql
CREATE USER a11y_hub_app WITH PASSWORD '<STRONG_DB_PASSWORD>';
CREATE DATABASE accessibility_hub OWNER a11y_hub_app ENCODING 'UTF8';
GRANT ALL PRIVILEGES ON DATABASE accessibility_hub TO a11y_hub_app;
```

### Step 3.2 — Install Python Dependencies
```bash
python -m venv venv
# Windows: venv\Scripts\activate
# Linux/macOS: source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### Step 3.3 — Run All Alembic Migrations
All 6 migrations in `migrations/versions/` will create every table, enum, constraint, and index:

1. `5b07c5a624ec_initial_migration.py`
2. `c0c11323b06e_add_assignee_id_and_assigned_at_to_.py`
3. `2b2b788b2a2b_add_media_table_for_video_uploads.py`
4. `2d17abb5a405_add_video_category_field_to_media_model.py`
5. `4e16189aafeb_add_blog_posts_and_blog_likes_tables.py`
6. `7adb1e592421_add_buddy_assignments_table.py`

Run:
```bash
# Windows PowerShell
$env:FLASK_APP="run.py"
flask db upgrade

# Linux/macOS
FLASK_APP=run.py flask db upgrade
```

### Step 3.4 — Seed Roles, Permissions & First Admin Account

You have **two options**:

#### Option A: Clean Production Bootstrap Script (Recommended — zero dummy data)
Save as `seed_prod.py`, run once, then delete or move out of the web root:

```python
import getpass
from app import create_app
from app.extensions import db
from app.models import Role, Permission, User, UserRole
from app.models.role_permission import Team

ROLE_PERMISSIONS = {
    "admin": [
        "accommodation:approve_decline", "accommodation:coordinate", "accommodation:view_own",
        "admin:audit:view", "admin:email:manage", "admin:email:view",
        "admin:roles:assign", "admin:roles:manage", "admin:teams:manage",
        "admin:users:manage", "admin:users:view", "admin:view",
        "analytics:view", "content:manage",
        "interpreter:assign", "interpreter:coordinate", "interpreter:dispatch_vshesh",
        "interpreter:revert", "interpreter:send_security_gatepass", "interpreter:soft_delete",
        "interpreter:verify_security_approval", "interpreter:verify_vshesh_approval", "interpreter:view_own",
        "issue:assign", "issue:coordinate", "issue:resolve", "issue:triage", "issue:view_own",
        "media:manage", "media:upload", "media:view",
    ],
    "coordinator": [
        "accommodation:approve_decline", "accommodation:coordinate", "accommodation:view_own",
        "content:manage",
        "interpreter:assign", "interpreter:coordinate", "interpreter:dispatch_vshesh",
        "interpreter:revert", "interpreter:send_security_gatepass", "interpreter:soft_delete",
        "interpreter:verify_security_approval", "interpreter:verify_vshesh_approval", "interpreter:view_own",
        "issue:assign", "issue:coordinate", "issue:resolve", "issue:triage", "issue:view_own",
        "media:manage", "media:upload", "media:view",
    ],
    "manager": [
        "accommodation:approve_decline", "accommodation:submit_on_behalf",
        "interpreter:submit_on_behalf", "interpreter:view_own", "issue:view_own",
        "manager:approve_accommodation", "manager:view_team", "preference:manage_own",
    ],
    "buddy": [
        "accommodation:submit_on_behalf", "accommodation:view_own",
        "interpreter:submit_on_behalf", "interpreter:view_own",
        "issue:report", "issue:view_own", "issue:vote",
        "media:view", "preference:manage_own", "preference:share",
    ],
    "employee": [
        "accommodation:submit_self", "accommodation:view_own",
        "interpreter:submit_self", "interpreter:view_own",
        "issue:report", "issue:view_own", "issue:vote",
        "preference:manage_own", "preference:share",
    ],
}

app = create_app()
with app.app_context():
    # 1. Create Permissions
    perm_objs = {}
    all_perms = sorted({p for plist in ROLE_PERMISSIONS.values() for p in plist})
    for pname in all_perms:
        perm = Permission.query.filter_by(name=pname).first()
        if not perm:
            perm = Permission(name=pname, category=pname.split(":")[0])
            db.session.add(perm)
        perm_objs[pname] = perm
    db.session.flush()

    # 2. Create Roles & attach Permissions
    role_objs = {}
    for rname, plist in ROLE_PERMISSIONS.items():
        role = Role.query.filter_by(name=rname).first()
        if not role:
            role = Role(name=rname, is_system=True, is_active=True)
            db.session.add(role)
        role.permissions = [perm_objs[p] for p in plist]
        role_objs[rname] = role
    db.session.flush()

    # 3. Ensure default "Accessibility Team" exists (required as request owner team)
    if not Team.query.filter_by(name="Accessibility Team").first():
        db.session.add(Team(name="Accessibility Team", sg_office="bengaluru"))

    # 4. Create initial Admin user interactively
    admin_email = input("Initial Admin email: ").strip().lower()
    admin_name = input("Initial Admin display name: ").strip()
    admin_pw = getpass.getpass("Initial Admin password: ")

    admin_user = User.query.filter_by(email=admin_email).first()
    if not admin_user:
        admin_user = User(email=admin_email, display_name=admin_name, is_active=True)
        admin_user.set_password(admin_pw)
        db.session.add(admin_user)
        db.session.flush()
        db.session.add(UserRole(user_id=admin_user.id, role_id=role_objs["admin"].id))

    db.session.commit()
    print("Production bootstrap complete!")
```

> **Note:** `"Accessibility Team"` is queried by name in `app/interpreter/routes.py`, `app/accommodation/routes.py`, and `app/issues/routes.py` as the default `owner_team_id` — make sure it exists!

#### Option B: Copy Only Lookup Data from Dev DB (no dummy accounts/requests)
If you want to carry over `roles`, `permissions`, `role_permissions`, and `phrase_templates`:
```bash
pg_dump -h 127.0.0.1 -U postgres -d pwd --data-only \
  -t roles -t permissions -t role_permissions -t phrase_templates \
  > seed_lookup.sql

psql -h <company-db-host> -U a11y_hub_app -d accessibility_hub -f seed_lookup.sql
```
*(Then create your real Admin user and `"Accessibility Team"`.)*

### Step 3.5 — Create Real Users, Teams & Buddies in the Admin UI
Once logged in as your Admin:
1. **Admin Panel → Teams** (`/admin/teams`): Create your real teams, assign each team's **Manager**, and check its **Team Members**.
2. **Admin Panel → Users** (`/admin/users`): Create employee, manager, buddy, and coordinator accounts (assign roles: `employee`, `manager`, `buddy`, `coordinator`, `admin`).
3. **Admin Panel → Buddy Assignments** (`/admin/buddies`): Pair each **Buddy** with the employees they support.
4. **Content → Manage Phrases / Guides / Blog Posts**: Add your real communication phrases, guides, and announcements.
5. **Media → Upload Video**: Upload real training/ISL videos (and mark them **Published** so all users can view them).

---

## 4. File Uploads & Persistent Storage

Uploaded files are stored on disk under `instance/` (or a custom `MEDIA_ROOT` configured on `app.config`):
- **Videos** (`mp4`, `webm`, `ogg`, max **500 MB**): `instance/media/uploads/`
- **Community Blog Cover Images** (`jpg`, `jpeg`, `png`, `webp`, `gif`, max **10 MB**): `instance/media/blog/`

Checklist:
- Ensure the app service account has **read/write** permission on `instance/`.
- If deploying with Docker/Kubernetes, mount a **persistent volume** at `instance/`.
- Include `instance/` in your regular backup schedule alongside PostgreSQL backups.

---

## 5. Running in Production (Do Not Use `run.py`)

`run.py` runs Flask's development server with `debug=True` — **never** use that in production.

### Linux — Gunicorn
```bash
pip install gunicorn
gunicorn -w 4 -b 127.0.0.1:8000 --timeout 120 "app:create_app()"
```

### Windows Server — Waitress
```powershell
pip install waitress
waitress-serve --host=127.0.0.1 --port=8000 --call app:create_app
```

### Reverse Proxy (Nginx Example)
Required so HTTPS, large video uploads (**500 MB**), and `Range` video seeking work smoothly:

```nginx
server {
    listen 443 ssl http2;
    server_name accessibility.<yourcompany.com>;

    client_max_body_size 510M;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 180s;
    }

    location /static/ {
        alias /path/to/pwd_interface/app/static/;
        expires 7d;
    }
}
```

---

## 6. Security Hardening Checklist

- [ ] Strong unique `SECRET_KEY` (never `CHANGE_ME_IN_PRODUCTION...`)
- [ ] `FLASK_ENV=production` and `debug=False`
- [ ] `DEMO_ROLE_SWITCH=False`
- [ ] **No dummy accounts** (`demo123`) in production DB
- [ ] **HTTPS enforced** at the load balancer / reverse proxy
- [ ] Add secure cookie flags in `app/__init__.py` when running over HTTPS:
  ```python
  SESSION_COOKIE_SECURE=True,
  SESSION_COOKIE_HTTPONLY=True,
  SESSION_COOKIE_SAMESITE="Lax",
  REMEMBER_COOKIE_SECURE=True,
  REMEMBER_COOKIE_HTTPONLY=True,
  ```
- [ ] PostgreSQL port `5432` restricted to app server subnet only
- [ ] `.env` added to `.gitignore` and file permissions locked down (`chmod 600 .env`)
- [ ] `instance/` directory excluded from public web server listing
- [ ] Optional: configure **SSO / LDAP / Azure AD** in `app/auth/routes.py` if your company requires corporate single sign-on

---

## 7. Post-Deployment Verification

1. **Health check:** `GET https://accessibility.<yourcompany.com>/healthz` → `{"status": "ok"}`
2. **Auth & RBAC:** Confirm unauthenticated requests redirect to `/auth/login`, employees cannot access `/admin/`, `/operations/`, or `/manager/`, and coordinators cannot access `/admin/`.
3. **Interpreter Email End-to-End Test:**
   - Submit an **offline Bengaluru** interpreter request → verify internal email arrives at `INTERPRETER_COORDINATION_TO`.
   - Click **Send to V-Shesh** → verify email arrives at `VSHESH_TO` and status moves to `submitted`.
   - Click **Mark Approved** (manual ref) → click **Send Gate-Pass Request** → verify `TO: SECURITY_BENGALURU_TO`, `CC: VSHESH_TO`, and status moves to `gate_pass_pending`.
   - Repeat for **offline Chennai** → verify `TO: SECURITY_CHENNAI_TO`.
   - Repeat for **online** → verify Security step is skipped and **Mark Assigned** appears directly after **Mark Approved**.
   - Check **Admin → Email Outbox** (`/admin/email-outbox`) to confirm all emails show `sent`.
4. **Media & Uploads:** Upload a short `.mp4`, publish it, log in as an **Employee**, and verify video playback + seeking work.
5. **Community Feed:** Create a blog post with a cover image as Coordinator/Admin and verify Employees see it on `/community/`.
6. **Backups:** Schedule daily `pg_dump` backups of PostgreSQL + incremental backups of `instance/media/`.
