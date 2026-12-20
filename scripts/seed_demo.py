#!/usr/bin/env python3
"""Idempotent production data seeder for Accessibility Hub."""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

import bcrypt
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models.user import User
from app.models.role_permission import Role, Permission, UserRole, Team
from app.models.request import Request, RequestType, RequestStatus, RequestPriority, RequestEvent, RequestComment
from app.models.interpreter import InterpreterRequestDetail, MeetingMode, MeetingCategory, SupportType, SGOffice
from app.models.accommodation import AccommodationRequestDetail, AccommodationCategory, AccommodationDuration
from app.models.issue import IssueDetail, IssueCategory, IssueImpact, IssueVote
from app.models.preference import Preference, PreferenceCategory, PreferenceVisibility, PreferenceShare
from app.models.content import Guide, PhraseTemplate, Notification
from app.models.email_outbox import EmailOutbox, EmailStatus


def get_or_create(session, model, defaults=None, **kwargs):
    """Get existing record or create new one."""
    instance = session.query(model).filter_by(**kwargs).first()
    if instance:
        return instance, False
    params = dict(kwargs)
    if defaults:
        params.update(defaults)
    instance = model(**params)
    session.add(instance)
    session.flush()
    return instance, True


def seed_roles_and_permissions():
    """Seed roles and permissions."""
    print("Seeding roles and permissions...")

    # Permissions
    perms = [
        # Interpreter
        ("interpreter:submit_self", "Submit interpreter request for self", "interpreter"),
        ("interpreter:submit_on_behalf", "Submit interpreter request on behalf of team member", "interpreter"),
        ("interpreter:view_own", "View own interpreter requests", "interpreter"),
        ("interpreter:dispatch_vshesh", "Send interpreter request to V-Shesh", "interpreter"),
        ("interpreter:verify_vshesh_approval", "Record V-Shesh approval", "interpreter"),
        ("interpreter:send_security_gatepass", "Send Security gate-pass request", "interpreter"),
        ("interpreter:verify_security_approval", "Record Security approval", "interpreter"),
        ("interpreter:assign", "Mark interpreter as assigned", "interpreter"),
        ("interpreter:revert", "Revert interpreter request status", "interpreter"),
        ("interpreter:soft_delete", "Soft delete interpreter request", "interpreter"),
        # Accommodation
        ("accommodation:submit_self", "Submit accommodation request for self", "accommodation"),
        ("accommodation:submit_on_behalf", "Submit accommodation request on behalf", "accommodation"),
        ("accommodation:view_own", "View own accommodation requests", "accommodation"),
        ("accommodation:approve_decline", "Approve or decline accommodation requests", "accommodation"),
        # Issues
        ("issue:report", "Report accessibility issue", "issue"),
        ("issue:vote", "Vote on accessibility issue", "issue"),
        ("issue:view_own", "View own reported issues", "issue"),
        ("issue:triage", "Triage and assign issues", "issue"),
        ("issue:assign", "Assign issue to owner", "issue"),
        ("issue:resolve", "Mark issue as resolved", "issue"),
        # Preferences
        ("preference:manage_own", "Manage own preferences", "preference"),
        ("preference:share", "Share preferences with others", "preference"),
        # Content
        ("content:manage", "Create and manage guides/phrases", "content"),
        # Analytics
        ("analytics:view", "View analytics dashboard", "analytics"),
        # Coordinator permissions (for queue access)
        ("interpreter:coordinate", "Coordinate interpreter requests (view queue)", "interpreter"),
        ("accommodation:coordinate", "Coordinate accommodation requests (view queue)", "accommodation"),
        ("issue:coordinate", "Coordinate issue requests (view queue)", "issue"),
        # Manager permissions
        ("manager:view_team", "View team requests and dashboard", "manager"),
        ("manager:approve_accommodation", "Approve/decline team accommodation requests", "manager"),
        # Admin
        ("admin:view", "View admin dashboard", "admin"),
        ("admin:users:manage", "Manage users", "admin"),
        ("admin:users:view", "View user details", "admin"),
        ("admin:roles:manage", "Manage roles", "admin"),
        ("admin:roles:assign", "Assign roles to users", "admin"),
        ("admin:teams:manage", "Manage teams", "admin"),
        ("admin:audit:view", "View audit logs", "admin"),
        ("admin:email:view", "View email outbox", "admin"),
        ("admin:email:manage", "Manage email outbox", "admin"),
        # Media
        ("media:upload", "Upload media files", "media"),
        ("media:view", "View media library", "media"),
        ("media:manage", "Manage media library (edit, delete)", "media"),
    ]

    for name, desc, cat in perms:
        get_or_create(db.session, Permission, name=name, defaults={"description": desc, "category": cat})

    # Roles
    roles_data = [
        ("employee", "Standard employee with disability", False, [
            "interpreter:submit_self", "interpreter:view_own",
            "accommodation:submit_self", "accommodation:view_own",
            "issue:report", "issue:vote", "issue:view_own",
            "preference:manage_own", "preference:share",
        ]),
        ("manager", "People manager with team scope", False, [
            "interpreter:submit_on_behalf", "interpreter:view_own",
            "accommodation:submit_on_behalf", "accommodation:approve_decline",
            "issue:view_own",
            "preference:manage_own",
            "manager:view_team", "manager:approve_accommodation",
        ]),
        ("interpreter_coordinator", "Coordinates interpreter bookings", False, [
            "interpreter:coordinate",
            "interpreter:dispatch_vshesh", "interpreter:verify_vshesh_approval",
            "interpreter:send_security_gatepass", "interpreter:verify_security_approval",
            "interpreter:assign", "interpreter:revert", "interpreter:soft_delete",
            "interpreter:view_own",
        ]),
        ("accommodation_coordinator", "Coordinates accommodation requests", False, [
            "accommodation:coordinate",
            "accommodation:approve_decline", "accommodation:view_own",
        ]),
        ("issue_coordinator", "Coordinates accessibility issue resolution", False, [
            "issue:coordinate",
            "issue:triage", "issue:assign", "issue:resolve", "issue:view_own",
        ]),
        ("content_editor", "Manages guides and phrases", False, [
            "content:manage",
        ]),
        ("analytics_viewer", "Views aggregated analytics", False, [
            "analytics:view",
        ]),
        ("media_coordinator", "Manages media library and video uploads", False, [
            "media:upload", "media:view", "media:manage",
            "content:manage",
        ]),
        ("buddy", "Buddy - peer support for accessibility needs", False, [
            "interpreter:submit_on_behalf", "interpreter:view_own",
            "accommodation:submit_on_behalf", "accommodation:view_own",
            "issue:report", "issue:vote", "issue:view_own",
            "preference:manage_own", "preference:share",
            "media:view",
        ]),
        ("admin", "System administrator", True, [
            "admin:view",
            "admin:users:manage", "admin:users:view",
            "admin:roles:manage", "admin:roles:assign",
            "admin:teams:manage",
            "admin:audit:view",
            "admin:email:view", "admin:email:manage",
            "interpreter:coordinate",
            "interpreter:dispatch_vshesh", "interpreter:verify_vshesh_approval",
            "interpreter:send_security_gatepass", "interpreter:verify_security_approval",
            "interpreter:assign", "interpreter:revert", "interpreter:soft_delete",
            "interpreter:view_own",
            "accommodation:coordinate",
            "accommodation:approve_decline", "accommodation:view_own",
            "issue:coordinate",
            "issue:triage", "issue:assign", "issue:resolve", "issue:view_own",
            "content:manage", "analytics:view",
            "media:upload", "media:view", "media:manage",
        ]),
    ]

    for name, desc, is_system, perm_names in roles_data:
        role, _ = get_or_create(db.session, Role, name=name, defaults={"description": desc, "is_system": is_system})
        for perm_name in perm_names:
            perm = db.session.query(Permission).filter_by(name=perm_name).first()
            if perm and perm not in role.permissions:
                role.permissions.append(perm)


def seed_teams():
    """Seed teams."""
    print("Seeding teams...")

    teams_data = [
        ("Payments Engineering", "bengaluru", "Engineering"),
        ("Risk Analytics", "bengaluru", "Engineering"),
        ("Finance Operations", "chennai", "Finance"),
        ("HR Business Partners", "bengaluru", "HR"),
        ("Accessibility Team", "bengaluru", "D&I"),
    ]

    teams = {}
    for name, office, dept in teams_data:
        team, _ = get_or_create(db.session, Team, name=name, defaults={"sg_office": office, "description": dept})
        teams[name] = team

    db.session.flush()
    return teams


def seed_users(teams):
    """Seed initial users (no demo roles)."""
    print("Seeding users...")

    password_hash = bcrypt.hashpw(b"demo123", bcrypt.gensalt()).decode()

    users_data = [
        # Employees
        ("ravi.k@sg.com", "Ravi Kumar", "bengaluru", "Senior Analyst", "Payments Engineering", "employee"),
        ("aditi.p@sg.com", "Aditi Patel", "bengaluru", "Analyst", "Payments Engineering", "employee"),
        ("nikhil.b@sg.com", "Nikhil Bose", "chennai", "Developer", "Risk Analytics", "employee"),
        ("priya.s@sg.com", "Priya Sharma", "bengaluru", "Senior Analyst", "Finance Operations", "employee"),
        ("arjun.m@sg.com", "Arjun Mehta", "chennai", "Developer", "Risk Analytics", "employee"),
        # Manager
        ("sunita.d@sg.com", "Sunita Desai", "bengaluru", "Team Lead", "Payments Engineering", "manager"),
        # Coordinators
        ("interp.coord@sg.com", "Interpreter Coordinator", "bengaluru", "Coordinator", "Accessibility Team", "interpreter_coordinator"),
        ("accom.coord@sg.com", "Accommodation Coordinator", "bengaluru", "Coordinator", "Accessibility Team", "accommodation_coordinator"),
        ("issue.coord@sg.com", "Issue Coordinator", "bengaluru", "Coordinator", "Accessibility Team", "issue_coordinator"),
        # Media Coordinator
        ("media.coord@sg.com", "Media Coordinator", "bengaluru", "Media Coordinator", "Accessibility Team", "media_coordinator"),
        # Buddy
        ("buddy@sg.com", "Accessibility Buddy", "bengaluru", "Peer Support", "Accessibility Team", "buddy"),
        # Admin
        ("admin@sg.com", "System Admin", "bengaluru", "Administrator", "IT", "admin"),
        # Content editor
        ("content@sg.com", "Content Editor", "bengaluru", "Editor", "Communications", "content_editor"),
    ]

    users = {}
    for email, name, office, title, team_name, role_name in users_data:
        user, created = get_or_create(db.session, User, email=email, defaults={
            "display_name": name,
            "sg_office": office,
            "job_title": title,
            "password_hash": password_hash,
        })
        if created:
            user.set_password("demo123")

        users[email] = user

        # Assign role
        role = db.session.query(Role).filter_by(name=role_name).first()
        if role:
            team = teams.get(team_name)
            scope_id = team.id if team else None
            ur, _ = get_or_create(db.session, UserRole, user_id=user.id, role_id=role.id, scope_id=scope_id,
                                  defaults={"is_active": True})

    db.session.flush()
    return users


def seed_requests(users, teams):
    """Seed sample requests for demonstration."""
    print("Seeding sample requests...")

    ravi = users["ravi.k@sg.com"]
    aditi = users["aditi.p@sg.com"]
    nikhil = users["nikhil.b@sg.com"]
    sunita = users["sunita.d@sg.com"]
    interp_coord = users["interp.coord@sg.com"]
    accom_coord = users["accom.coord@sg.com"]
    issue_coord = users["issue.coord@sg.com"]

    payments_team = teams["Payments Engineering"]
    risk_team = teams["Risk Analytics"]
    finance_team = teams["Finance Operations"]
    accessibility_team = teams["Accessibility Team"]

    requests = []

    def seed_interpreter_request(public_ref, requester, subject, owner_team, status, priority, target_days, detail_kwargs, events):
        """Seed an interpreter request with detail and events."""
        req, created = get_or_create(db.session, Request, public_ref=public_ref, defaults={
            "request_type": RequestType.INTERPRETER,
            "requester_id": requester.id,
            "subject_id": subject.id,
            "owner_team_id": owner_team.id,
            "status": status,
            "priority": priority,
            "target_date": datetime.now(timezone.utc) + timedelta(days=target_days),
        })
        requests.append(req)

        # Check if detail already exists for this request
        existing_detail = db.session.query(InterpreterRequestDetail).filter_by(request_id=req.id).first()
        if not existing_detail:
            db.session.add(InterpreterRequestDetail(request_id=req.id, **detail_kwargs))

        # Add events if they don't exist
        for event_data in events:
            existing_event = db.session.query(RequestEvent).filter_by(
                request_id=req.id, action=event_data["action"], actor_id=event_data["actor"].id
            ).first()
            if not existing_event:
                db.session.add(RequestEvent(request_id=req.id, **event_data))

        return req

    def seed_accommodation_request(public_ref, requester, subject, owner_team, status, priority, target_days, detail_kwargs, events):
        """Seed an accommodation request with detail and events."""
        req, created = get_or_create(db.session, Request, public_ref=public_ref, defaults={
            "request_type": RequestType.ACCOMMODATION,
            "requester_id": requester.id,
            "subject_id": subject.id,
            "owner_team_id": owner_team.id,
            "status": status,
            "priority": priority,
            "target_date": datetime.now(timezone.utc) + timedelta(days=target_days),
        })
        requests.append(req)

        existing_detail = db.session.query(AccommodationRequestDetail).filter_by(request_id=req.id).first()
        if not existing_detail:
            db.session.add(AccommodationRequestDetail(request_id=req.id, **detail_kwargs))

        for event_data in events:
            existing_event = db.session.query(RequestEvent).filter_by(
                request_id=req.id, action=event_data["action"], actor_id=event_data["actor"].id
            ).first()
            if not existing_event:
                db.session.add(RequestEvent(request_id=req.id, **event_data))

        return req

    def seed_issue_request(public_ref, requester, subject, owner_team, status, priority, detail_kwargs, events):
        """Seed an issue request with detail and events."""
        req, created = get_or_create(db.session, Request, public_ref=public_ref, defaults={
            "request_type": RequestType.ISSUE,
            "requester_id": requester.id,
            "subject_id": subject.id,
            "owner_team_id": owner_team.id,
            "status": status,
            "priority": priority,
        })
        requests.append(req)

        existing_detail = db.session.query(IssueDetail).filter_by(request_id=req.id).first()
        if not existing_detail:
            db.session.add(IssueDetail(request_id=req.id, **detail_kwargs))

        for event_data in events:
            existing_event = db.session.query(RequestEvent).filter_by(
                request_id=req.id, action=event_data["action"], actor_id=event_data["actor"].id
            ).first()
            if not existing_event:
                db.session.add(RequestEvent(request_id=req.id, **event_data))

        return req

    # 1. Interpreter request - Applied (fresh)
    seed_interpreter_request(
        "INT-2041", ravi, ravi, accessibility_team, RequestStatus.APPLIED, RequestPriority.MEDIUM, 7,
        {
            "sg_office": SGOffice.BENGALURU,
            "meeting_mode": MeetingMode.ONLINE,
            "meeting_title": "Weekly Team Stand-up",
            "meeting_date": date.today() + timedelta(days=7),
            "start_time": time(10, 0),
            "end_time": time(10, 30),
            "duration_minutes": 30,
            "timezone": "Asia/Kolkata",
            "meeting_category": MeetingCategory.TEAM_MEETING,
            "support_type": SupportType.ISL,
            "meeting_link": "https://teams.microsoft.com/l/meetup-join/...",
            "agenda": "Sprint planning. Topics: KYC remediation, RWA reporting, release timeline.",
            "preparation_notes": "Please review sprint board before meeting.",
        },
        [
            {"actor": ravi, "from_status": None, "to_status": RequestStatus.APPLIED, "action": "submit", "note": "Request submitted by employee"},
        ]
    )

    # 2. Interpreter request - Submitted (sent to V-Shesh)
    seed_interpreter_request(
        "INT-2055", sunita, ravi, accessibility_team, RequestStatus.SUBMITTED, RequestPriority.URGENT, 3,
        {
            "sg_office": SGOffice.BENGALURU,
            "meeting_mode": MeetingMode.ONLINE,
            "meeting_title": "Quarterly Town Hall",
            "meeting_date": date.today() + timedelta(days=3),
            "start_time": time(14, 0),
            "end_time": time(15, 30),
            "duration_minutes": 90,
            "timezone": "Asia/Kolkata",
            "meeting_category": MeetingCategory.TOWN_HALL,
            "support_type": SupportType.CART,
            "meeting_link": "https://teams.microsoft.com/l/meetup-join/...",
        },
        [
            {"actor": sunita, "from_status": None, "to_status": RequestStatus.APPLIED, "action": "submit", "note": "Request submitted by manager on behalf"},
            {"actor": interp_coord, "from_status": RequestStatus.APPLIED, "to_status": RequestStatus.SUBMITTED, "action": "dispatch_vshesh", "note": "Sent to V-Shesh for interpreter assignment"},
        ]
    )

    # 3. Interpreter request - Approved (V-Shesh approved, online)
    seed_interpreter_request(
        "INT-2060", ravi, ravi, accessibility_team, RequestStatus.APPROVED, RequestPriority.MEDIUM, 10,
        {
            "sg_office": SGOffice.BENGALURU,
            "meeting_mode": MeetingMode.ONLINE,
            "meeting_title": "Client Review Meeting",
            "meeting_date": date.today() + timedelta(days=10),
            "start_time": time(11, 0),
            "end_time": time(12, 0),
            "duration_minutes": 60,
            "timezone": "Asia/Kolkata",
            "meeting_category": MeetingCategory.CLIENT_OTHER,
            "support_type": SupportType.ISL,
            "meeting_link": "https://teams.microsoft.com/l/meetup-join/...",
            "vshesh_approval_ref": "VSH-2024-012345",
            "vshesh_approved_at": datetime.now(timezone.utc) - timedelta(hours=2),
            "vshesh_approved_by_id": interp_coord.id,
        },
        [
            {"actor": ravi, "from_status": None, "to_status": RequestStatus.APPLIED, "action": "submit"},
            {"actor": interp_coord, "from_status": RequestStatus.APPLIED, "to_status": RequestStatus.SUBMITTED, "action": "dispatch_vshesh"},
            {"actor": interp_coord, "from_status": RequestStatus.SUBMITTED, "to_status": RequestStatus.APPROVED, "action": "verify_vshesh_approval", "note": "V-Shesh approval confirmed: VSH-2024-012345"},
        ]
    )

    # 4. Interpreter request - Assigned (online, after V-Shesh approval)
    seed_interpreter_request(
        "INT-2061", ravi, ravi, accessibility_team, RequestStatus.ASSIGNED, RequestPriority.MEDIUM, 5,
        {
            "sg_office": SGOffice.CHENNAI,
            "meeting_mode": MeetingMode.ONLINE,
            "meeting_title": "Training Session - New Compliance",
            "meeting_date": date.today() + timedelta(days=5),
            "start_time": time(14, 0),
            "end_time": time(16, 0),
            "duration_minutes": 120,
            "timezone": "Asia/Kolkata",
            "meeting_category": MeetingCategory.TRAINING,
            "support_type": SupportType.ISL,
            "meeting_link": "https://teams.microsoft.com/l/meetup-join/...",
            "vshesh_approval_ref": "VSH-2024-012346",
            "vshesh_approved_at": datetime.now(timezone.utc) - timedelta(days=1),
            "vshesh_approved_by_id": interp_coord.id,
            "assigned_at": datetime.now(timezone.utc) - timedelta(hours=4),
            "assigned_interpreter_name": "Priya S.",
        },
        [
            {"actor": ravi, "from_status": None, "to_status": RequestStatus.APPLIED, "action": "submit"},
            {"actor": interp_coord, "from_status": RequestStatus.APPLIED, "to_status": RequestStatus.SUBMITTED, "action": "dispatch_vshesh"},
            {"actor": interp_coord, "from_status": RequestStatus.SUBMITTED, "to_status": RequestStatus.APPROVED, "action": "verify_vshesh_approval", "note": "VSH-2024-012346"},
            {"actor": interp_coord, "from_status": RequestStatus.APPROVED, "to_status": RequestStatus.ASSIGNED, "action": "assign", "note": "Interpreter Priya S. assigned"},
        ]
    )

    # 5. Interpreter request - Offline, Gate Pass Pending
    seed_interpreter_request(
        "INT-2062", aditi, aditi, accessibility_team, RequestStatus.GATE_PASS_PENDING, RequestPriority.MEDIUM, 8,
        {
            "sg_office": SGOffice.CHENNAI,
            "meeting_mode": MeetingMode.OFFLINE,
            "meeting_title": "In-Person Workshop",
            "meeting_date": date.today() + timedelta(days=8),
            "start_time": time(10, 0),
            "end_time": time(13, 0),
            "duration_minutes": 180,
            "timezone": "Asia/Kolkata",
            "meeting_category": MeetingCategory.TRAINING,
            "support_type": SupportType.ISL,
            "venue_building": "SG Chennai Campus",
            "venue_address": "123 IT Corridor, Taramani, Chennai",
            "venue_floor_room": "Floor 3, Room 301",
            "venue_arrival_instructions": "Enter via Gate B, reception will escort to Floor 3.",
            "vshesh_approval_ref": "VSH-2024-012347",
            "vshesh_approved_at": datetime.now(timezone.utc) - timedelta(days=2),
            "vshesh_approved_by_id": interp_coord.id,
        },
        [
            {"actor": aditi, "from_status": None, "to_status": RequestStatus.APPLIED, "action": "submit"},
            {"actor": interp_coord, "from_status": RequestStatus.APPLIED, "to_status": RequestStatus.SUBMITTED, "action": "dispatch_vshesh"},
            {"actor": interp_coord, "from_status": RequestStatus.SUBMITTED, "to_status": RequestStatus.APPROVED, "action": "verify_vshesh_approval", "note": "VSH-2024-012347"},
            {"actor": interp_coord, "from_status": RequestStatus.APPROVED, "to_status": RequestStatus.GATE_PASS_PENDING, "action": "send_security_gatepass", "note": "Gate-pass email sent to Security Chennai"},
        ]
    )

    # 6. Accommodation request - In Review
    seed_accommodation_request(
        "ACC-0318", aditi, aditi, accessibility_team, RequestStatus.IN_REVIEW, RequestPriority.MEDIUM, 14,
        {
            "category": AccommodationCategory.WORKSPACE,
            "subcategory": "Move to a quieter desk",
            "description": "I sit next to the print area. The background noise makes my hearing aid very hard to use in calls.",
            "work_impact": "Cannot participate effectively in Teams calls. Need quiet space for concentration.",
            "needed_by": date.today() + timedelta(days=14),
            "duration_type": AccommodationDuration.ONGOING,
            "preferred_contact_method": "Teams chat",
        },
        [
            {"actor": aditi, "from_status": None, "to_status": RequestStatus.APPLIED, "action": "submit"},
            {"actor": accom_coord, "from_status": RequestStatus.APPLIED, "to_status": RequestStatus.IN_REVIEW, "action": "start_review"},
        ]
    )

    # 7. Accommodation request - Approved
    seed_accommodation_request(
        "ACC-0319", nikhil, nikhil, accessibility_team, RequestStatus.APPROVED, RequestPriority.MEDIUM, 21,
        {
            "category": AccommodationCategory.EQUIPMENT,
            "subcategory": "Screen reader licence",
            "description": "Need JAWS licence for accessing internal applications.",
            "work_impact": "Cannot use Expenses app and Learning portal without screen reader.",
            "needed_by": date.today() + timedelta(days=21),
            "duration_type": AccommodationDuration.ONGOING,
            "preferred_contact_method": "Email",
            "approved_at": datetime.now(timezone.utc) - timedelta(days=1),
            "approved_by_id": accom_coord.id,
        },
        [
            {"actor": nikhil, "from_status": None, "to_status": RequestStatus.APPLIED, "action": "submit"},
            {"actor": accom_coord, "from_status": RequestStatus.APPLIED, "to_status": RequestStatus.IN_REVIEW, "action": "start_review"},
            {"actor": accom_coord, "from_status": RequestStatus.IN_REVIEW, "to_status": RequestStatus.APPROVED, "action": "approve", "note": "JAWS licence approved, IT to provision"},
        ]
    )

    # 8. Issue - Reported
    seed_issue_request(
        "A-1842", ravi, ravi, accessibility_team, RequestStatus.REPORTED, RequestPriority.HIGH,
        {
            "category": IssueCategory.VIDEO_NO_CAPTIONS,
            "affected_system": "Learning Portal - Compliance 2025 Module",
            "description": "The mandatory compliance video has no captions and no transcript, so I cannot complete it before the deadline.",
            "impact_level": IssueImpact.HIGH,
            "workaround": "None available",
            "owner_team_id": accessibility_team.id,
        },
        [
            {"actor": ravi, "from_status": None, "to_status": RequestStatus.REPORTED, "action": "report"},
        ]
    )

    # 9. Issue - Assigned
    seed_issue_request(
        "A-1836", aditi, aditi, accessibility_team, RequestStatus.ASSIGNED, RequestPriority.MEDIUM,
        {
            "category": IssueCategory.MEETING_ROOM_UNSUITABLE,
            "affected_system": "Meeting Room 4-North",
            "description": "Meeting room 4-North has no screen — captions cannot be shown. Lighting is also poor for lip-reading.",
            "impact_level": IssueImpact.MEDIUM,
            "workaround": "Use Room 4A instead",
            "owner_team_id": accessibility_team.id,
        },
        [
            {"actor": aditi, "from_status": None, "to_status": RequestStatus.REPORTED, "action": "report"},
            {"actor": issue_coord, "from_status": RequestStatus.REPORTED, "to_status": RequestStatus.TRIAGED, "action": "triage"},
            {"actor": issue_coord, "from_status": RequestStatus.TRIAGED, "to_status": RequestStatus.ASSIGNED, "action": "assign", "note": "Assigned to Facilities for screen installation"},
        ]
    )

    # 10. Issue - Resolved
    seed_issue_request(
        "A-1829", nikhil, nikhil, accessibility_team, RequestStatus.RESOLVED, RequestPriority.HIGH,
        {
            "category": IssueCategory.AUDIO_ONLY_ANNOUNCEMENT,
            "affected_system": "Building B - Fire Drill",
            "description": "Fire drill announcement was audio only, no screen alert or text notification.",
            "impact_level": IssueImpact.HIGH,
            "workaround": "Colleague alerted me personally",
            "owner_team_id": accessibility_team.id,
            "resolved_at": datetime.now(timezone.utc) - timedelta(days=2),
            "resolved_by_id": issue_coord.id,
            "resolution_notes": "Visual alert system installed in Building B. Tested and confirmed working.",
        },
        [
            {"actor": nikhil, "from_status": None, "to_status": RequestStatus.REPORTED, "action": "report"},
            {"actor": issue_coord, "from_status": RequestStatus.REPORTED, "to_status": RequestStatus.TRIAGED, "action": "triage"},
            {"actor": issue_coord, "from_status": RequestStatus.TRIAGED, "to_status": RequestStatus.ASSIGNED, "action": "assign"},
            {"actor": issue_coord, "from_status": RequestStatus.ASSIGNED, "to_status": RequestStatus.IN_PROGRESS, "action": "start_work"},
            {"actor": issue_coord, "from_status": RequestStatus.IN_PROGRESS, "to_status": RequestStatus.RESOLVED, "action": "resolve", "note": "Visual alert installed"},
        ]
    )

    # Issue votes
    for req in [r for r in requests if r.request_type == RequestType.ISSUE]:
        for voter_email in ["ravi.k@sg.com", "aditi.p@sg.com", "nikhil.b@sg.com", "priya.s@sg.com", "arjun.m@sg.com"]:
            voter = users[voter_email]
            get_or_create(db.session, IssueVote, issue_request_id=req.id, user_id=voter.id)

    db.session.flush()
    return requests


def seed_preferences(users):
    """Seed sample preferences."""
    print("Seeding preferences...")

    prefs_data = [
        ("ravi.k@sg.com", PreferenceCategory.COMMUNICATION, "teams_chat_preferred", "I prefer Microsoft Teams chat, not phone calls", PreferenceVisibility.MANAGER),
        ("ravi.k@sg.com", PreferenceCategory.MEETINGS, "live_captions", "I need live captions in all meetings", PreferenceVisibility.TEAM),
        ("ravi.k@sg.com", PreferenceCategory.VISUAL_COMMUNICATION, "face_me", "Please face me when you speak — I lip-read", PreferenceVisibility.TEAM),
        ("ravi.k@sg.com", PreferenceCategory.MEETINGS, "one_speaker", "Please ask people to speak one at a time", PreferenceVisibility.MEETING_INVITES),
        ("ravi.k@sg.com", PreferenceCategory.COMMUNICATION, "written_instructions", "I prefer written instructions", PreferenceVisibility.MANAGER),
        ("ravi.k@sg.com", PreferenceCategory.MATERIALS, "share_materials_advance", "Please share meeting material before the meeting", PreferenceVisibility.MEETING_INVITES),
        ("ravi.k@sg.com", PreferenceCategory.VISUAL_COMMUNICATION, "camera_on", "Please keep your camera on in video calls", PreferenceVisibility.TEAM),
        ("ravi.k@sg.com", PreferenceCategory.MEETINGS, "decisions_in_chat", "Please put decisions and actions in the chat", PreferenceVisibility.MEETING_INVITES),
        ("ravi.k@sg.com", PreferenceCategory.COMMUNICATION, "interpreter_joins", "An ISL interpreter joins my meetings", PreferenceVisibility.ACCESSIBILITY_TEAM),
        ("ravi.k@sg.com", PreferenceCategory.CALLS_MESSAGES, "avoid_unannounced_calls", "Please avoid calling me without notice", PreferenceVisibility.TEAM),
        ("aditi.p@sg.com", PreferenceCategory.COMMUNICATION, "teams_chat_preferred", "I prefer Teams chat for important communication", PreferenceVisibility.MANAGER),
        ("aditi.p@sg.com", PreferenceCategory.MEETINGS, "live_captions", "I need live captions in meetings", PreferenceVisibility.TEAM),
        ("nikhil.b@sg.com", PreferenceCategory.COMMUNICATION, "screen_reader", "I use a screen reader - please ensure documents are accessible", PreferenceVisibility.TEAM),
        ("nikhil.b@sg.com", PreferenceCategory.MATERIALS, "accessible_docs", "Please provide accessible document formats", PreferenceVisibility.ACCESSIBILITY_TEAM),
    ]

    for email, cat, key, text, visibility in prefs_data:
        user = users[email]
        get_or_create(db.session, Preference, user_id=user.id, category=cat, option_key=key, defaults={
            "free_text": text,
            "visibility": visibility,
        })


def seed_content():
    """Seed guides and phrases (no dummy video URLs)."""
    print("Seeding content...")

    # Get admin user for ownership
    admin = db.session.query(User).filter_by(email="admin@sg.com").first()
    if not admin:
        return

    guides = [
        ("live-captions-teams", "Live Captions in Teams", "teams",
         "See what people say as text, in real time, while the meeting runs."),
        ("transcription-teams", "Transcription & Recording", "teams",
         "Get the full text of the meeting afterwards, so you never lose what you missed."),
        ("sign-language-view", "Sign Language View", "teams",
         "Keeps your interpreter pinned in a large, fixed spot for the whole meeting."),
        ("pop-out-captions", "Pop-out Captions", "teams",
         "Move captions onto a second screen so they do not cover the slides."),
        ("visual-alerts-windows", "Visual Alerts in Windows", "windows",
         "Flash the screen instead of playing a sound, so you never miss a notification."),
        ("accessibility-checker-word", "Accessibility Checker in Word", "m365",
         "Check your documents for accessibility issues before sharing."),
        ("alt-text-images", "Alt Text on Images", "m365",
         "Add alternative text to images so screen readers can describe them."),
        ("work-with-interpreter", "How to Work with an Interpreter", "everyday",
         "Best practices for meetings with a sign language interpreter."),
        ("feedback", "Give Feedback", "everyday",
         "Share your experience with the Accessibility Hub to help us improve."),
        ("isl-basics", "ISL Basics", "everyday",
         "Learn basic Indian Sign Language signs for workplace communication."),
        ("accessible-rooms", "Accessible Meeting Rooms", "everyday",
         "Find and book meeting rooms with accessibility features (screens, lighting, loop systems)."),
    ]

    for slug, title, cat, desc in guides:
        get_or_create(db.session, Guide, slug=slug, defaults={
            "title": title,
            "category": cat,
            "content_md": f"# {title}\n\n{desc}\n\n## Steps\n\n1. Join your meeting\n2. Click **More actions (...)**\n3. Choose **Language and speech**\n4. Select **Turn on live captions**\n\n## Video Guide\n\nUpload a video via the Media Library to add a guide video.",
            "video_url": None,
            "is_published": True,
            "owner_id": admin.id,
            "last_reviewed_at": datetime.now(timezone.utc) - timedelta(days=30),
            "next_review_at": datetime.now(timezone.utc) + timedelta(days=60),
        })

    phrases = [
        ("ask_repeat", "Sorry, could you please repeat that?"),
        ("ask_repeat", "Could you say that again a bit slower, please?"),
        ("ask_repeat", "I missed the last point — could you repeat it?"),
        ("ask_text", "Could you please type that in the chat?"),
        ("ask_text", "Please share that information in writing."),
        ("ask_text", "Could you send me a short summary after the meeting?"),
        ("meeting_setup", "Could we turn on live captions, please?"),
        ("meeting_setup", "Could everyone speak one at a time, please?"),
        ("meeting_setup", "Could you turn your camera on? I lip-read."),
        ("meeting_setup", "Please share your screen — it helps me follow."),
        ("give_context", "I am Deaf and I follow the chat, so please post key points there."),
        ("give_context", "My interpreter is joining — please allow a short delay in my replies."),
        ("give_context", "I did not catch who is speaking. Could you say your name first?"),
    ]

    for cat, text in phrases:
        get_or_create(db.session, PhraseTemplate, category=cat, phrase_text=text, defaults={
            "is_shared": True,
            "created_by_id": admin.id,
        })


def seed_notifications(users):
    """Seed sample notifications."""
    print("Seeding notifications...")

    ravi = users["ravi.k@sg.com"]
    req1 = db.session.query(Request).filter_by(public_ref="INT-2041").first()

    if req1:
        get_or_create(db.session, Notification, user_id=ravi.id, request_id=req1.id, type="request_submitted", defaults={
            "title": "Interpreter request submitted",
            "body": "Your request INT-2041 for 'Weekly Team Stand-up' has been submitted and is awaiting processing.",
        })

    get_or_create(db.session, Notification, user_id=ravi.id, type="guide_published", defaults={
        "title": "New guide published",
        "body": "A new guide 'Live Captions in Teams' is now available in the Toolkit.",
    })


def main():
    """Run all seeders."""
    app = create_app()
    with app.app_context():
        print("Starting production data seed...")
        print("=" * 50)

        seed_roles_and_permissions()
        teams = seed_teams()
        users = seed_users(teams)
        seed_requests(users, teams)
        seed_preferences(users)
        seed_content()
        seed_notifications(users)

        db.session.commit()
        print("=" * 50)
        print("[OK] Production data seeded successfully!")
        print("\nTest accounts (password: demo123):")
        for email in ["ravi.k@sg.com", "sunita.d@sg.com", "interp.coord@sg.com", "accom.coord@sg.com",
                      "issue.coord@sg.com", "media.coord@sg.com", "buddy@sg.com", "admin@sg.com", "content@sg.com"]:
            print(f"  {email}")


if __name__ == "__main__":
    main()