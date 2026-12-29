from __future__ import annotations

import os
from datetime import date, timedelta

# Configure isolated SQLite test database before importing app modules
os.environ["DATABASE_URL"] = "sqlite:///./test_compliance.db"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["UPLOAD_DIR"] = "./test_uploads"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Vehicle

ADMIN_HEADERS = {"X-User-Role": "Admin", "X-User-Name": "QA Admin"}
DEPOT_HEADERS = {"X-User-Role": "Depot / Site User", "X-User-Name": "Depot Clerk"}
PM_HEADERS = {"X-User-Role": "Project Manager", "X-User-Name": "PM Viewer"}


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.add_all(
            [
                Vehicle(
                    vehicle_number="MH-12-TR-1001",
                    vehicle_type="Trailer",
                    fuel_type="Diesel",
                    depot_site="Pune Depot",
                    insurance_policy_number="POL-1001",
                    insurance_provider="ICICI Lombard",
                    insurance_valid_upto=date.today() + timedelta(days=90),
                ),
                Vehicle(
                    vehicle_number="KA-01-EV-2002",
                    vehicle_type="Bus",
                    fuel_type="Electric",
                    depot_site="Bengaluru Depot",
                    insurance_policy_number="POL-2002",
                    insurance_provider="HDFC ERGO",
                    insurance_valid_upto=date.today() + timedelta(days=120),
                ),
            ]
        )
        db.commit()
    finally:
        db.close()
    yield


client = TestClient(app)


def test_tc01_to_tc05_conditional_display():
    # Vehicle 1: Diesel Trailer -> PUC & Trolley Registration both applicable
    res_trailer = client.get("/api/v1/vehicles/1/compliance", headers=DEPOT_HEADERS)
    assert res_trailer.status_code == 200
    docs1 = {d["document_type"]: d for d in res_trailer.json()["documents"]}
    assert docs1["PUC"]["is_applicable"] is True
    assert docs1["TROLLEY_REGISTRATION"]["is_applicable"] is True
    assert res_trailer.json()["insurance"]["policy_number"] == "POL-1001"

    # Vehicle 2: Electric Bus -> PUC & Trolley Registration not applicable
    res_ev = client.get("/api/v1/vehicles/2/compliance", headers=DEPOT_HEADERS)
    assert res_ev.status_code == 200
    docs2 = {d["document_type"]: d for d in res_ev.json()["documents"]}
    assert docs2["PUC"]["is_applicable"] is False
    assert docs2["TROLLEY_REGISTRATION"]["is_applicable"] is False

    # Reject writing PUC on Electric vehicle (BR-03)
    bad_puc = client.put(
        "/api/v1/vehicles/2/documents/PUC",
        json={
            "document_number": "PUC-999",
            "government_fee": 200,
            "issue_date": date.today().isoformat(),
            "valid_upto_date": (date.today() + timedelta(days=180)).isoformat(),
        },
        headers=DEPOT_HEADERS,
    )
    assert bad_puc.status_code == 400


def test_tc06_mandatory_validation_and_tc16_registration_no_valid_upto():
    # TC-06: Mandatory Road Tax missing fields fails
    bad = client.put(
        "/api/v1/vehicles/1/documents/ROAD_TAX",
        json={"receipt_number": "R-1"},
        headers=DEPOT_HEADERS,
    )
    assert bad.status_code == 422

    # TC-16: Vehicle Registration saves without Valid Upto Date (BR-06)
    ok_reg = client.put(
        "/api/v1/vehicles/1/documents/VEHICLE_REGISTRATION",
        json={
            "document_number": "RC-MH12-1001",
            "government_fee": 1500,
            "issue_date": "2023-01-10",
        },
        headers=DEPOT_HEADERS,
    )
    assert ok_reg.status_code == 200
    assert ok_reg.json()["valid_upto_date"] is None
    assert ok_reg.json()["has_valid_upto"] is False

    # Reject Valid Upto Date on Vehicle Registration
    bad_reg = client.put(
        "/api/v1/vehicles/1/documents/VEHICLE_REGISTRATION",
        json={
            "document_number": "RC-MH12-1001",
            "government_fee": 1500,
            "issue_date": "2023-01-10",
            "valid_upto_date": "2030-01-10",
        },
        headers=DEPOT_HEADERS,
    )
    assert bad_reg.status_code == 400


def test_tc07_tc08_national_permit_conditional_mandatory():
    # TC-07: Empty National Permit allowed
    empty_np = client.put(
        "/api/v1/vehicles/1/documents/NATIONAL_PERMIT",
        json={},
        headers=DEPOT_HEADERS,
    )
    assert empty_np.status_code == 200

    # TC-08: Entering Government Fee makes other fields mandatory (BR-02)
    partial_np = client.put(
        "/api/v1/vehicles/1/documents/NATIONAL_PERMIT",
        json={"government_fee": 5000},
        headers=DEPOT_HEADERS,
    )
    assert partial_np.status_code == 422


def test_tc09_to_tc15_notifications_reset_and_audit_history():
    issue = date.today()
    valid_upto = date.today() + timedelta(days=45)

    # TC-09: Save Fitness Certificate -> generates 30, 15, 7 day schedules
    res = client.put(
        "/api/v1/vehicles/1/documents/FITNESS_CERTIFICATE",
        json={
            "document_number": "FC-1001",
            "government_fee": 1200,
            "issue_date": issue.isoformat(),
            "valid_upto_date": valid_upto.isoformat(),
        },
        headers=DEPOT_HEADERS,
    )
    assert res.status_code == 200

    notifs = client.get("/api/v1/notifications?vehicle_id=1", headers=PM_HEADERS).json()
    pending_intervals = sorted(
        n["interval_days"] for n in notifs if n["status"] == "PENDING"
    )
    assert pending_intervals == [7, 15, 30]

    # TC-10: Run scheduler as of 30-day trigger date
    thirty_day_trigger = (valid_upto - timedelta(days=30)).isoformat()
    run_res = client.post(
        f"/api/v1/notifications/run-scheduler?as_of_date={thirty_day_trigger}&simulate_if_no_smtp=true",
        headers=ADMIN_HEADERS,
    )
    assert run_res.status_code == 200
    assert run_res.json()["sent_count"] == 1

    # TC-13: Update Valid Upto Date -> cancels remaining pending & creates new schedules
    new_valid_upto = date.today() + timedelta(days=90)
    upd = client.put(
        "/api/v1/vehicles/1/documents/FITNESS_CERTIFICATE",
        json={
            "document_number": "FC-1001-RENEWED",
            "government_fee": 1400,
            "issue_date": issue.isoformat(),
            "valid_upto_date": new_valid_upto.isoformat(),
        },
        headers=DEPOT_HEADERS,
    )
    assert upd.status_code == 200

    notifs_after = client.get(
        "/api/v1/notifications?vehicle_id=1", headers=PM_HEADERS
    ).json()
    statuses = [n["status"] for n in notifs_after]
    assert "CANCELLED" in statuses
    assert "SENT" in statuses  # historical record preserved
    assert statuses.count("PENDING") == 3

    # TC-14 & TC-15: Audit trail captures Created & Updated with previous/updated values
    history = client.get("/api/v1/vehicles/1/history", headers=PM_HEADERS).json()
    assert len(history) == 2
    assert history[0]["action"] == "Updated"
    assert history[0]["previous_value"]["document_number"] == "FC-1001"
    assert history[0]["updated_value"]["document_number"] == "FC-1001-RENEWED"
    assert history[1]["action"] == "Created"


def test_tc17_trolley_and_rbac():
    # TC-17: Save Trolley Registration with RFID and VAHAN Yes/No
    res = client.put(
        "/api/v1/vehicles/1/documents/TROLLEY_REGISTRATION",
        json={
            "document_number": "TRL-1001",
            "government_fee": 2800,
            "issue_date": date.today().isoformat(),
            "rfid_number": "RFID-554433",
            "is_registered_on_vahan": True,
        },
        headers=DEPOT_HEADERS,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["rfid_number"] == "RFID-554433"
    assert data["is_registered_on_vahan"] is True
    assert data["valid_upto_date"] is None

    # Read-only role cannot edit
    forbidden = client.put(
        "/api/v1/vehicles/1/documents/TROLLEY_REGISTRATION",
        json={
            "document_number": "TRL-1001",
            "government_fee": 2800,
            "issue_date": date.today().isoformat(),
            "rfid_number": "RFID-554433",
            "is_registered_on_vahan": False,
        },
        headers=PM_HEADERS,
    )
    assert forbidden.status_code == 403


def test_dashboard_overview_aggregation():
    # Add an expiring Road Tax document to vehicle 1
    client.put(
        "/api/v1/vehicles/1/documents/ROAD_TAX",
        json={
            "document_number": "RT-DASH-1",
            "government_fee": 5000,
            "issue_date": (date.today() - timedelta(days=340)).isoformat(),
            "valid_upto_date": (date.today() + timedelta(days=10)).isoformat(),
        },
        headers=DEPOT_HEADERS,
    )

    res = client.get("/api/v1/dashboard/overview", headers=PM_HEADERS)
    assert res.status_code == 200
    body = res.json()
    assert body["summary"]["total_vehicles"] == 2
    assert body["summary"]["expiring_soon_documents"] == 1
    assert len(body["vehicle_matrix"]) == 2
    assert len(body["expiring_alerts"]) == 1
    assert body["expiring_alerts"][0]["document_type"] == "ROAD_TAX"
    assert len(body["depot_breakdown"]) == 2
    assert len(body["document_type_breakdown"]) == 8


def test_enm_pro_sync_creates_only_mbmt_site_and_vehicles():
    import httpx
    from app.schemas import EnmSyncRequest
    from app.services.enm_sync import sync_from_enm_pro

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/auth/login"):
            return httpx.Response(
                200,
                json={
                    "access_token": "mock-jwt-token",
                    "refresh_token": "mock-refresh",
                    "expires_in": 3600,
                    "user": {"id": "u1"},
                },
            )
        if path.endswith("/sites"):
            return httpx.Response(
                200,
                json=[
                    {
                        "code": "MBMT",
                        "name": "MBMT Mira Bhayandar Depot",
                        "siteops_site_id": "site-mbmt-1",
                        "is_active": True,
                        "address": "Mira Road",
                    },
                    {
                        "code": "PUNE",
                        "name": "Pune Depot",
                        "siteops_site_id": "site-pune-2",
                        "is_active": True,
                        "address": "Pune",
                    },
                ],
            )
        if path.endswith("/siteops/sites"):
            return httpx.Response(200, json=[])
        if path.endswith("/sites/MBMT/vehicles"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "v-mbmt-1",
                            "registration_no": "MH-04-MB-1010",
                            "site_code": "MBMT",
                            "is_active": True,
                            "make": "PMI",
                            "model": "Electric 9m",
                            "battery_capacity_kwh": 180.0,
                            "vehicle_type": "bus",
                            "registration_date": "2024-02-15",
                            "insurance_renewal_date": "2027-02-14",
                        },
                        {
                            "id": "v-mbmt-2",
                            "registration_no": "MH-04-TR-2020",
                            "site_code": "MBMT",
                            "is_active": True,
                            "make": "Tata",
                            "model": "Prima",
                            "vehicle_type": "trailer",
                        },
                    ]
                },
            )
        if path.endswith("/siteops/vehicles"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "v-pune-ignore",
                            "registration_no": "MH-12-PN-9999",
                            "site_code": "PUNE",
                            "fuel_type": "Diesel",
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"detail": "Not found"})

    transport = httpx.MockTransport(handler)
    db = SessionLocal()
    try:
        with httpx.Client(transport=transport) as mock_client:
            result = sync_from_enm_pro(
                db=db,
                req=EnmSyncRequest(
                    enm_pro_api_url="http://mock-enm:8123/api/v1",
                    user_id="mbmt_admin",
                    password="secret",
                    site_filter="MBMT",
                    replace_non_mbmt=True,
                ),
                http_client=mock_client,
            )

        assert len(result.matched_sites) == 1
        assert result.matched_sites[0].code == "MBMT"
        assert result.created_vehicles == 2
        assert result.removed_non_mbmt == 2  # initial non-MBMT test vehicles removed

        vehicles = db.query(Vehicle).order_by(Vehicle.vehicle_number.asc()).all()
        assert [v.vehicle_number for v in vehicles] == [
            "MH-04-MB-1010",
            "MH-04-TR-2020",
        ]
        assert vehicles[0].fuel_type == "Electric"
        assert vehicles[1].vehicle_type == "Trailer"
        assert all(v.site_code == "MBMT" for v in vehicles)
    finally:
        db.close()


def test_direct_siteops_sync_tmbpl_and_statutory_docs(monkeypatch):
    import httpx
    from app.config import get_settings
    from app.models import ExpiryNotification, StatutoryDocument
    from app.services.siteops_sync import sync_from_siteops

    monkeypatch.setenv("SITEOPS_SERVICE_KEY", "test-service-key")
    monkeypatch.setenv("SITEOPS_BASE_URL", "https://siteops.example/api/v1")
    get_settings.cache_clear()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-Service-Key") == "test-service-key"
        path = request.url.path
        if path.endswith("/onboarding/sites/dropdown"):
            return httpx.Response(
                200,
                json={
                    "result": True,
                    "data": [
                        {
                            "id": "tmbpl-uuid-1",
                            "name": "TMBPL",
                            "code": "1101",
                            "location": "MBMC DEPOT, Mira Road East",
                        },
                        {
                            "id": "other-uuid-2",
                            "name": "TUPL",
                            "code": "1201",
                            "location": "Thane",
                        },
                    ],
                },
            )
        if path.endswith("/master/vehicles"):
            assert request.url.params.get("site_id") == "tmbpl-uuid-1"
            return httpx.Response(
                200,
                json={
                    "result": True,
                    "pagination": {"has_next": False},
                    "data": [
                        {
                            "id": "veh-1",
                            "vehicle_no": "MH04LQ9365",
                            "vehicle_type_name": "Bus",
                            "make": "EKA",
                            "model": "9M",
                            "fuel": "Electric",
                            "manufacture_year": 2023,
                            "date_of_reg": "2024-01-16",
                            "rc_copy": "https://s3.example/rc.pdf",
                            "fitness_cert_no": "MH26012034128350",
                            "fitness_expiry_date": (
                                date.today() + timedelta(days=45)
                            ).isoformat(),
                            "fitness_doc": "https://s3.example/fc.pdf",
                            "is_active": True,
                        }
                    ],
                },
            )
        return httpx.Response(404)

    db = SessionLocal()
    try:
        with httpx.Client(transport=httpx.MockTransport(handler)) as mock_client:
            res = sync_from_siteops(
                db=db,
                site_filter="TMBPL",
                replace_other_sites=True,
                http_client=mock_client,
            )

        assert res.created_vehicles == 1
        assert res.removed_non_mbmt == 2

        # All SiteOps sites (both TMBPL and TUPL) should be loaded in Site catalog for dropdown
        from app.models import Site
        all_site_codes = sorted(s.code for s in db.query(Site).all())
        assert all_site_codes == ["TMBPL", "TUPL"]

        # Test site_code filtering via API
        res_tmbpl = client.get("/api/v1/vehicles?site_code=TMBPL", headers=PM_HEADERS)
        assert res_tmbpl.status_code == 200
        assert len(res_tmbpl.json()) == 1
        res_tupl = client.get("/api/v1/vehicles?site_code=TUPL", headers=PM_HEADERS)
        assert res_tupl.status_code == 200
        assert len(res_tupl.json()) == 0
        v = db.query(Vehicle).filter(Vehicle.vehicle_number == "MH04LQ9365").one()
        assert v.site_code == "TMBPL"
        assert v.fuel_type == "Electric"

        docs = {
            d.document_type: d
            for d in db.query(StatutoryDocument)
            .filter(StatutoryDocument.vehicle_id == v.id)
            .all()
        }
        assert "VEHICLE_REGISTRATION" in docs
        assert docs["VEHICLE_REGISTRATION"].external_doc_url == "https://s3.example/rc.pdf"
        assert "FITNESS_CERTIFICATE" in docs
        assert docs["FITNESS_CERTIFICATE"].document_number == "MH26012034128350"
        assert (
            db.query(ExpiryNotification)
            .filter(ExpiryNotification.vehicle_id == v.id)
            .count()
            == 3
        )
    finally:
        db.close()
        get_settings.cache_clear()


def test_siteops_login_resolves_case_sensitive_username(monkeypatch):
    import httpx
    from app.config import get_settings
    from app.services.siteops_sync import login_direct_siteops

    monkeypatch.setenv("SITEOPS_SERVICE_KEY", "test-service-key")
    monkeypatch.setenv("SITEOPS_BASE_URL", "https://siteops.example/api/v1")
    get_settings.cache_clear()

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/users/"):
            return httpx.Response(
                200,
                json={
                    "result": True,
                    "pagination": {"has_next": False},
                    "data": [
                        {
                            "id": "u-1",
                            "username": "SumitK",
                            "email": "sumit.k@transvolt.in",
                        }
                    ],
                },
            )
        if path.endswith("/auth/login"):
            body_text = request.content.decode("utf-8")
            if "username=SumitK" in body_text:
                return httpx.Response(
                    200,
                    json={
                        "result": True,
                        "data": {
                            "access_token": "tok-123",
                            "username": "SumitK",
                            "full_name": "Sumit Kawalkar",
                            "roles": ["admin"],
                            "site_ids": ["tmbpl-uuid-1"],
                        },
                    },
                )
            return httpx.Response(401, json={"result": False})
        if path.endswith("/onboarding/sites/dropdown"):
            return httpx.Response(
                200,
                json={
                    "result": True,
                    "data": [
                        {"id": "tmbpl-uuid-1", "name": "TMBPL", "code": "1101"}
                    ],
                },
            )
        if path.endswith("/master/vehicles"):
            return httpx.Response(
                200,
                json={"result": True, "pagination": {"has_next": False}, "data": []},
            )
        return httpx.Response(404)

    db = SessionLocal()
    try:
        with httpx.Client(transport=httpx.MockTransport(handler)) as mock_client:
            res = login_direct_siteops(
                db=db,
                username="sumit.k@transvolt.in",
                password="secret",
                site_filter="TMBPL",
                http_client=mock_client,
            )
        assert res.user_id == "SumitK"
        assert res.user_name == "Sumit Kawalkar"
        assert res.portal_role == "Admin"
    finally:
        db.close()
        get_settings.cache_clear()
