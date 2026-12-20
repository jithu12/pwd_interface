# Issue Reporting Blueprint Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a complete issue reporting blueprint with forms, routes, and templates for accessibility barrier reports, following the established patterns from accommodation and interpreter blueprints.

**Architecture:** Flask blueprint with WTForms for validation, SQLAlchemy models already defined (IssueDetail, IssueVote, Request, RequestStatus, RequestEvent, RequestComment). Uses existing RBAC permissions (issue:report, issue:vote, issue:view_own, issue:triage, issue:assign, issue:resolve). Follows the workflow: Reported → Triaged → Assigned → In Progress → Resolved → Verified (can Reopen).

**Tech Stack:** Flask, Flask-WTF/WTForms, SQLAlchemy, Flask-Login, Jinja2 templates, Bootstrap 5

**Spec:** This plan implements the issue reporting blueprint per the computed task requirements.

## Global Constraints

- Use existing models: IssueDetail, Request, RequestStatus (REPORTED, TRIAGED, ASSIGNED, IN_PROGRESS, RESOLVED, VERIFIED, REOPENED), IssueCategory, IssueImpact, IssueVote
- Permissions: issue:report, issue:vote, issue:view_own, issue:triage, issue:assign, issue:resolve
- Workflow: Reported → Triaged → Assigned → In Progress → Resolved → Verified (can Reopen)
- Me-too voting: IssueVote model with unique constraint per user per issue
- Follow existing patterns from accommodation blueprint (forms.py, routes.py, templates)
- Use existing security decorators: require_permission, require_any_permission, can_access_request, log_audit
- Generate public references like "ISS-XXXX"
- Owner team: "Accessibility Team" (same as accommodation)

## Review Focus

1. **Status transition validation** — Users must not be able to skip workflow states (e.g., Reported → Resolved directly). Each transition route must validate current status.
2. **Vote uniqueness** — The unique constraint on (issue_request_id, user_id) must be enforced at both DB and application level; duplicate votes must return clear error.
3. **Permission scoping** — Employees see only their own issues (requester or subject), coordinators see all, managers see team issues. Detail route must enforce can_access_request.
4. **Timeline completeness** — RequestEvent entries must be created for every status change and action, with correct from_status/to_status.
5. **Reopen workflow** — Verified issues can be reopened (back to REOPENED/REPORTED); this must create proper events and reset verification fields.

---

### Task 1: Create WTForms for Issue Reporting

**Files:**
- Create: `app/issues/forms.py`
- Test: `tests/issues/test_forms.py` (if test structure exists)

**Interfaces:**
- Consumes: `app.models.issue.IssueCategory`, `app.models.issue.IssueImpact`
- Produces: `IssueReportForm`, `IssueActionForm`, `TriageAssignForm`, `ResolveForm`, `VoteForm`

- [ ] **Step 1: Write the failing test**

```python
def test_issue_report_form_fields():
    from app.issues.forms import IssueReportForm
    form = IssueReportForm()
    assert hasattr(form, 'category')
    assert hasattr(form, 'affected_system')
    assert hasattr(form, 'description')
    assert hasattr(form, 'impact_level')
    assert hasattr(form, 'workaround')
    # Verify choices populated from enums
    category_choices = [c[0] for c in form.category.choices]
    assert 'video_no_captions' in category_choices
    assert 'website_app_inaccessible' in category_choices

def test_issue_report_form_validation():
    from app.issues.forms import IssueReportForm
    from wtforms.validators import DataRequired
    form = IssueReportForm(data={
        'category': '',  # Required
        'affected_system': '',  # Required
        'description': '',  # Required
        'impact_level': '',  # Required
    })
    assert not form.validate()
    assert form.category.errors
    assert form.affected_system.errors
    assert form.description.errors
    assert form.impact_level.errors

def test_vote_form():
    from app.issues.forms import VoteForm
    form = VoteForm()
    assert hasattr(form, 'csrf_token')
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/issues/test_forms.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'app.issues.forms'"

- [ ] **Step 3: Implement `app/issues/forms.py`**

Create the forms following the accommodation pattern:
- `IssueReportForm`: category (SelectField with IssueCategory choices), affected_system (StringField, required), description (TextAreaField, required), impact_level (SelectField with IssueImpact choices), workaround (TextAreaField, optional)
- `IssueActionForm`: base class with action_note (TextAreaField, optional)
- `TriageAssignForm`: extends IssueActionForm, adds assignee_name (StringField, required), team_id (SelectField for team assignment, optional)
- `ResolveForm`: extends IssueActionForm, adds resolution_notes (TextAreaField, required), evidence_ref (StringField, optional)
- `VoteForm`: minimal form with just CSRF token for vote/revoke_vote actions

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/issues/test_forms.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/issues/forms.py
git commit -m "feat(issues): add WTForms for issue reporting and actions"
```

---

### Task 2: Implement Issues Blueprint Routes

**Files:**
- Modify: `app/issues/routes.py` (replace existing minimal implementation)
- Test: `tests/issues/test_routes.py` (if test structure exists)

**Interfaces:**
- Consumes: `app.issues.forms` (all forms), `app.models.issue.IssueDetail`, `app.models.issue.IssueVote`, `app.models.issue.IssueCategory`, `app.models.issue.IssueImpact`, `app.models.request.Request`, `app.models.request.RequestType`, `app.models.request.RequestStatus`, `app.models.request.RequestPriority`, `app.models.request.RequestEvent`, `app.models.request.RequestComment`, `app.models.user.User`, `app.models.role_permission.Team`, `app.security.require_permission`, `app.security.require_any_permission`, `app.security.can_access_request`, `app.security.log_audit`
- Produces: Routes for index, create, detail, triage, assign, start_work, resolve, verify, reopen, vote, revoke_vote

- [ ] **Step 1: Write the failing test**

```python
def test_issues_index_route():
    from app.issues.routes import bp
    assert bp.name == "issues"
    assert bp.url_prefix == "/issues"
    # Route functions exist
    assert hasattr(bp, 'view_functions')
    routes = list(bp.view_functions.keys())
    expected = ['index', 'create', 'detail', 'triage', 'assign', 'start_work', 'resolve', 'verify', 'reopen', 'vote', 'revoke_vote']
    for r in expected:
        assert r in routes, f"Missing route: {r}"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/issues/test_routes.py::test_issues_index_route -v`
Expected: FAIL (routes not implemented yet)

- [ ] **Step 3: Implement `app/issues/routes.py`**

Following the accommodation routes pattern, implement:

1. **Helper functions:**
   - `_get_accessibility_team()` - same as accommodation
   - `_generate_public_ref()` - generates "ISS-XXXX" references
   - `_get_status_actions(req, is_coordinator, is_requester)` - determines available actions based on status and role

2. **Routes:**
   - `GET /` - index: list issues with filters (category, status, impact), role-based visibility
   - `GET/POST /create` - create issue: requires `issue:report`, creates Request + IssueDetail + RequestEvent
   - `GET /<uuid:request_id>` - detail: shows issue detail, timeline (events), votes (count + current user vote), comments, coordinator actions based on status
   - `POST /<uuid:request_id>/triage` - triage: requires `issue:triage`, moves REPORTED → TRIAGED, assigns owner_team
   - `POST /<uuid:request_id>/assign` - assign: requires `issue:assign`, moves TRIAGED → ASSIGNED, sets assignee
   - `POST /<uuid:request_id>/start-work` - start_work: requires `issue:resolve`, moves ASSIGNED → IN_PROGRESS
   - `POST /<uuid:request_id>/resolve` - resolve: requires `issue:resolve`, moves IN_PROGRESS → RESOLVED, sets resolved_by, resolved_at, resolution_notes
   - `POST /<uuid:request_id>/verify` - verify: requires `issue:view_own` (reporter), moves RESOLVED → VERIFIED, sets verified_by, verified_at, verification_confirmed=True
   - `POST /<uuid:request_id>/reopen` - reopen: requires `issue:triage` OR reporter, moves VERIFIED → REOPENED, resets verification fields
   - `POST /<uuid:request_id>/vote` - vote: requires `issue:vote`, creates IssueVote (unique constraint)
   - `POST /<uuid:request_id>/revoke-vote` - revoke_vote: requires `issue:vote`, deletes user's IssueVote

3. **Status transition validation** in each route (e.g., triage only from REPORTED, assign only from TRIAGED, etc.)

4. **Vote count** in detail route: `db.session.query(IssueVote).filter_by(issue_request_id=req.id).count()`

5. **Current user vote check**: `IssueVote.query.filter_by(issue_request_id=req.id, user_id=current_user.id).first()`

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/issues/test_routes.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/issues/routes.py
git commit -m "feat(issues): implement issue reporting blueprint routes"
```

---

### Task 3: Create Issues Index Template

**Files:**
- Modify: `app/templates/issues/index.html` (replace placeholder)
- Test: Visual verification via browser

**Interfaces:**
- Consumes: `requests` list from index route, `IssueCategory` enum for filter dropdown
- Produces: Issue list with category filter, status badges, vote counts, links to detail

- [ ] **Step 1: Write the failing test**

```python
def test_index_template_exists():
    import os
    assert os.path.exists("app/templates/issues/index.html")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/issues/test_templates.py::test_index_template_exists -v`
Expected: FAIL (template not updated)

- [ ] **Step 3: Implement `app/templates/issues/index.html`**

Following accommodation/index.html pattern:
- Extend base.html
- Title: "Accessibility Issues"
- Header with "Report Issue" button (links to create)
- Filter form: category (select with all IssueCategory + "All"), status (select with issue statuses + "All"), impact (select with IssueImpact + "All")
- Table with columns: Reference, Category, Affected System, Impact, Status, Votes, Created, Actions
- Status badges using color coding (reported=info, triaged=warning, assigned=primary, in_progress=primary, resolved=success, verified=success, reopened=danger, declined=danger)
- Vote count badge
- Row click or "View" button links to detail
- Empty state when no issues
- Pagination if needed (follow existing pattern)

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/issues/test_templates.py::test_index_template_exists -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/templates/issues/index.html
git commit -m "feat(issues): create issues index template with filters"
```

---

### Task 4: Create Issues Create Template

**Files:**
- Create: `app/templates/issues/create.html`
- Test: Visual verification via browser

**Interfaces:**
- Consumes: `form` (IssueReportForm), `can_book_on_behalf` (bool), `team_members` (list)
- Produces: Form for reporting new accessibility issue

- [ ] **Step 1: Write the failing test**

```python
def test_create_template_exists():
    import os
    assert os.path.exists("app/templates/issues/create.html")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/issues/test_templates.py::test_create_template_exists -v`
Expected: FAIL (template not created)

- [ ] **Step 3: Implement `app/templates/issues/create.html`**

Following accommodation/create.html pattern:
- Extend base.html
- Title: "Report Accessibility Issue"
- Form with CSRF token
- Subject selection (if user has `issue:report_on_behalf` permission - similar to accommodation)
- Form sections:
  - Category (select from IssueCategory enum)
  - Affected System (text input, required - e.g., "Intranet homepage", "Building A elevator")
  - Description (textarea, required)
  - Impact Level (select from IssueImpact enum)
  - Workaround (textarea, optional)
- Submit button ("Submit Report") and Cancel link
- Client-side validation (required fields)
- Accessible form markup (labels, aria-required)

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/issues/test_templates.py::test_create_template_exists -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/templates/issues/create.html
git commit -m "feat(issues): create issue report form template"
```

---

### Task 5: Create Issues Detail Template

**Files:**
- Create: `app/templates/issues/detail.html`
- Test: Visual verification via browser

**Interfaces:**
- Consumes: `request`, `detail` (IssueDetail), `events`, `comments`, `actions` dict, `is_coordinator`, `is_requester`, `vote_count`, `user_vote` (bool), forms for each action
- Produces: Full issue detail page with timeline, vote button, comments, coordinator actions

- [ ] **Step 1: Write the failing test**

```python
def test_detail_template_exists():
    import os
    assert os.path.exists("app/templates/issues/detail.html")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/issues/test_templates.py::test_detail_template_exists -v`
Expected: FAIL (template not created)

- [ ] **Step 3: Implement `app/templates/issues/detail.html`**

Following accommodation/detail.html pattern with issue-specific additions:
- Extend base.html
- Header: breadcrumb, title (truncated description), status badge, reference
- Status & meta row: Status, Reference, Impact, Subject, Votes (with vote button)
- Main content (col-lg-8):
  - Issue Details card: Category, Affected System, Impact, Description, Workaround, Evidence Ref
  - Resolution card (if resolved/verified): Resolved At, Resolved By, Resolution Notes, Verified At, Verified By, Verification Confirmed
  - Coordinator Actions card (conditional based on `actions` dict and `is_coordinator`):
    - Triaged: "Assign" button (modal with TriageAssignForm)
    - Assigned: "Start Work" button
    - In Progress: "Resolve" button (modal with ResolveForm)
    - Resolved: "Verify" button (for reporter), "Reopen" button (for coordinator)
    - Verified: "Reopen" button
    - All coordinator states: "Revert" button (modal with RevertForm - limited to valid previous states)
  - Requester Actions card:
    - If not completed: "Cancel" button
    - If resolved: "Verify" button (for reporter)
  - Timeline card: RequestEvent entries with status transitions
  - Comments card: RequestComment entries with add comment form (if accessible)
- Sidebar (col-lg-4):
  - Request Info card: Requester, Subject, Owner Team, Assignee, Created, Updated, Completed
  - Vote card: Vote count, "Me too" button (if not voted) / "Revoke vote" button (if voted), requires `issue:vote` permission
  - Quick Links card
- Modals for each coordinator action (Assign, Resolve, Revert)
- Vote button uses POST to /vote or /revoke-vote with CSRF
- JavaScript for modal form action switching (similar to approve/decline in accommodation)

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/issues/test_templates.py::test_detail_template_exists -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/templates/issues/detail.html
git commit -m "feat(issues): create issue detail template with timeline, voting, actions"
```

---

### Task 6: Register Blueprint and Verify Integration

**Files:**
- Modify: `app/__init__.py` (ensure issues blueprint is registered)
- Test: Full integration test via browser

**Interfaces:**
- Consumes: `app.issues.routes.bp`
- Produces: Registered blueprint accessible at `/issues`

- [ ] **Step 1: Write the failing test**

```python
def test_blueprint_registered():
    from app import create_app
    app = create_app()
    with app.test_client() as client:
        # Should redirect to login
        resp = client.get('/issues/')
        assert resp.status_code in (302, 200)  # 302 to login, or 200 if no auth
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/issues/test_integration.py::test_blueprint_registered -v`
Expected: FAIL (blueprint not registered or routes incomplete)

- [ ] **Step 3: Verify `app/__init__.py` registers issues blueprint**

Check that `from app.issues.routes import bp as issues_bp` and `app.register_blueprint(issues_bp)` exist. If not, add them.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/issues/test_integration.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/__init__.py
git commit -m "feat(issues): register issues blueprint"
```

---

### Task 7: Add Navigation Link to Employee Dashboard

**Files:**
- Modify: `app/templates/employee/home.html` (add "Report Issue" / "Issues" link)
- Test: Visual verification

**Interfaces:**
- Consumes: `current_user` permissions
- Produces: Navigation link to `/issues/` for users with `issue:report` or `issue:view_own`

- [ ] **Step 1: Write the failing test**

```python
def test_employee_dashboard_has_issues_link():
    from app.templates.employee.home import __file__ as template_path
    # Actually just check file content
    with open(template_path) as f:
        content = f.read()
    assert 'url_for("issues.index")' in content or '/issues/' in content
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/issues/test_integration.py::test_employee_dashboard_has_issues_link -v`
Expected: FAIL

- [ ] **Step 3: Update `app/templates/employee/home.html`**

Add a card or link in the employee dashboard for "Report Accessibility Issue" (if `current_user.has_permission("issue:report")`) and "View My Issues" (if `current_user.has_permission("issue:view_own")`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/issues/test_integration.py::test_employee_dashboard_has_issues_link -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/templates/employee/home.html
git commit -m "feat(issues): add issues navigation to employee dashboard"
```

---

### Task 8: Database Migration for Issue Models (if needed)

**Files:**
- Check: `migrations/versions/` for existing issue tables
- Create: New migration if tables don't exist

**Interfaces:**
- Consumes: `app.models.issue` models
- Produces: Database tables for issue_details, issue_votes

- [ ] **Step 1: Check if migration exists**

Run: `ls migrations/versions/ | grep -i issue`
Expected: Migration file exists or need to create

- [ ] **Step 2: If needed, create migration**

Run: `flask db migrate -m "Add issue_details and issue_votes tables"`
Run: `flask db upgrade`

- [ ] **Step 3: Commit migration**

```bash
git add migrations/versions/*issue*.py
git commit -m "feat(issues): add database migration for issue tables"
```

---

## Self-Review

**1. Spec coverage:**
- ✅ IssueReportForm with category, affected_system, description, impact_level, workaround
- ✅ IssueActionForm, TriageAssignForm, ResolveForm, VoteForm
- ✅ Routes: index (list with filters), create (GET/POST), detail (GET with timeline, votes, comments), triage, assign, start_work, resolve, verify, reopen, vote, revoke_vote
- ✅ Templates: index.html (list with category filter), create.html (form), detail.html (detail with timeline, vote button, comments, coordinator actions)
- ✅ Models: IssueDetail, Request, RequestStatus (REPORTED, TRIAGED, ASSIGNED, IN_PROGRESS, RESOLVED, VERIFIED, REOPENED), IssueCategory, IssueImpact, IssueVote
- ✅ Permissions: issue:report, issue:vote, issue:view_own, issue:triage, issue:assign, issue:resolve
- ✅ Workflow: Reported → Triaged → Assigned → In Progress → Resolved → Verified (can Reopen)
- ✅ Me-too voting: IssueVote model with unique constraint per user per issue

**2. Step scan:** Each step is a single action with checkable result. No step decides nothing or writes body code that signature/tests determine.

**3. Type consistency:** Forms use IssueCategory and IssueImpact enums from models. Routes use RequestStatus enum values matching spec. Vote logic uses IssueVote model.

**4. Review Focus:** All five focus areas have corresponding validation in tasks:
- Status transition validation → Task 2 routes each validate current status
- Vote uniqueness → Task 2 vote route handles IntegrityError, Task 1 VoteForm minimal
- Permission scoping → Task 2 detail route uses can_access_request, index filters by role
- Timeline completeness → Task 2 every route creates RequestEvent
- Reopen workflow → Task 2 reopen route resets verification fields, creates event

**5. Proportion:** Plan is detailed but not a transcript. Each task has clear interfaces and test assertions.

---

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-12-17-issue-reporting-blueprint.md`. Please review the plan. Which execution approach would you prefer?**

- **Subagent-driven** - A fresh subagent implements each task and a fresh reviewer checks it before the next one starts, then a whole-branch review at the end. Most thorough; costs a fresh context per task and per review.
- **Native** - I implement every task myself in this session, the way this harness runs work, then one fresh reviewer on the most capable model checks the whole branch. Cheapest and fastest; no independent review until the end. Runs well with a mid-tier session model, since the plan carries the design.

**For this plan I recommend Native, because the tasks are well-defined with clear interfaces following established patterns from the accommodation blueprint, and the implementation is straightforward CRUD with workflow state machines. Does the plan capture what you want, and which approach should we use?**