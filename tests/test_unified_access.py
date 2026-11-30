import pytest
from backend.app.core.database import SessionLocal
from backend.app.schemas.auth import LoginRequest, SessionUser
from backend.app.api.auth import login
from backend.app.api.monitor import get_monitored_candidates
from backend.app.api.admin import get_admin_dashboard, get_all_results

class DummyClient:
    host = "127.0.0.1"

class DummyRequest:
    client = DummyClient()
    cookies = {}

class DummyResponse:
    def __init__(self):
        self.cookies = {}

    def set_cookie(self, key, value, **kwargs):
        self.cookies[key] = value

    def delete_cookie(self, key, **kwargs):
        self.cookies.pop(key, None)

def test_unified_password_access_all_staff():
    """Verify that universal PIN '123456' logs into E-2606026, HR_ADMIN_01, and HR_MONITOR_01."""
    db = SessionLocal()
    try:
        staff_accounts = [
            ("E-2606026", "Durvesh Parab"),
            ("HR_ADMIN_01", "HR Admin"),
            ("HR_MONITOR_01", "HR Monitor"),
        ]
        for code, name in staff_accounts:
            req = LoginRequest(
                employee_code=code,
                full_name=name,
                pin="123456",
                department="HR"
            )
            resp = DummyResponse()
            user_session = login(req, DummyRequest(), resp, db)
            assert user_session.employee_code == code
            assert user_session.role in ("ADMIN", "MONITOR")
            assert user_session.access_token is not None
    finally:
        db.close()

def test_unified_monitor_and_admin_endpoints():
    """Verify that token / SessionUser from E-2606026 accesses monitor and admin endpoints."""
    db = SessionLocal()
    try:
        durvesh = SessionUser(
            employee_code="E-2606026",
            full_name="Durvesh Parab",
            role="ADMIN"
        )
        # 1. Monitor candidates endpoint
        tiles = get_monitored_candidates(current_user=durvesh, db=db)
        assert isinstance(tiles, list)

        # 2. Admin dashboard stats endpoint
        stats = get_admin_dashboard(current_user=durvesh, db=db)
        assert stats["total_candidates"] >= 0

        # 3. Admin results endpoint
        results = get_all_results(current_user=durvesh, db=db)
        assert isinstance(results, list)
    finally:
        db.close()
