from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models import DocumentType, StatutoryDocument, Vehicle
from app.services.audit import record_change_history, snapshot_document
from app.services.notifications import rebuild_notifications_for_document


def seed_initial_data(db: Session) -> None:
    """Populate representative Vehicle Master & Statutory Compliance data when empty."""
    if db.query(Vehicle).count() > 0:
        return

    today = date.today()

    vehicles_data = [
        Vehicle(
            vehicle_number="MH-12-TR-4501",
            vehicle_type="Trailer",
            fuel_type="Diesel",
            depot_site="Pune Central Depot",
            registration_year=2022,
            insurance_policy_number="ICICI-COM-2026-88412",
            insurance_provider="ICICI Lombard General Insurance",
            insurance_issue_date=today - timedelta(days=340),
            insurance_valid_upto=today + timedelta(days=25),
            insurance_amount=42500.00,
        ),
        Vehicle(
            vehicle_number="MH-14-TK-2098",
            vehicle_type="Heavy Truck",
            fuel_type="Diesel",
            depot_site="Chakan Logistics Hub",
            registration_year=2023,
            insurance_policy_number="HDFC-ERGO-992104",
            insurance_provider="HDFC ERGO General Insurance",
            insurance_issue_date=today - timedelta(days=120),
            insurance_valid_upto=today + timedelta(days=245),
            insurance_amount=36800.00,
        ),
        Vehicle(
            vehicle_number="DL-01-EV-7712",
            vehicle_type="Passenger Bus",
            fuel_type="Electric",
            depot_site="Delhi North E&M Yard",
            registration_year=2024,
            insurance_policy_number="NIACL-EV-55019",
            insurance_provider="New India Assurance",
            insurance_issue_date=today - timedelta(days=60),
            insurance_valid_upto=today + timedelta(days=305),
            insurance_amount=51200.00,
        ),
        Vehicle(
            vehicle_number="KA-05-VN-3319",
            vehicle_type="Utility Van",
            fuel_type="Petrol",
            depot_site="Bengaluru South Site",
            registration_year=2021,
            insurance_policy_number="BAJAJ-MOT-11290",
            insurance_provider="Bajaj Allianz",
            insurance_issue_date=today - timedelta(days=380),
            insurance_valid_upto=today - timedelta(days=15),
            insurance_amount=14500.00,
        ),
    ]

    db.add_all(vehicles_data)
    db.flush()

    # Seed documents for Vehicle 1 (Diesel Trailer - shows PUC + Trolley Registration)
    v1 = vehicles_data[0]
    v1_docs = [
        StatutoryDocument(
            vehicle_id=v1.id,
            document_type=DocumentType.VEHICLE_REGISTRATION.value,
            receipt_number="RCP-RC-4501",
            document_number="MH12TR4501-RC",
            government_fee=2500.00,
            issue_date=date(2022, 4, 15),
            valid_upto_date=None,
            created_by="System Seed",
            updated_by="System Seed",
        ),
        StatutoryDocument(
            vehicle_id=v1.id,
            document_type=DocumentType.ROAD_TAX.value,
            receipt_number="RCP-RT-8821",
            document_number="RT-MH12-2026-991",
            government_fee=18500.00,
            issue_date=today - timedelta(days=350),
            valid_upto_date=today + timedelta(days=15),
            created_by="System Seed",
            updated_by="System Seed",
        ),
        StatutoryDocument(
            vehicle_id=v1.id,
            document_type=DocumentType.FITNESS_CERTIFICATE.value,
            receipt_number="RCP-FC-1044",
            document_number="FC-MH12-4501-26",
            government_fee=1200.00,
            issue_date=today - timedelta(days=335),
            valid_upto_date=today + timedelta(days=30),
            created_by="System Seed",
            updated_by="System Seed",
        ),
        StatutoryDocument(
            vehicle_id=v1.id,
            document_type=DocumentType.PUC.value,
            receipt_number="RCP-PUC-7102",
            document_number="PUC-MH12-88120",
            government_fee=350.00,
            issue_date=today - timedelta(days=173),
            valid_upto_date=today + timedelta(days=7),
            created_by="System Seed",
            updated_by="System Seed",
        ),
        StatutoryDocument(
            vehicle_id=v1.id,
            document_type=DocumentType.TROLLEY_REGISTRATION.value,
            receipt_number="RCP-TRL-4501",
            document_number="TRL-MH12-4501",
            government_fee=3200.00,
            issue_date=date(2022, 5, 1),
            valid_upto_date=None,
            rfid_number="RFID-IND-99881122",
            is_registered_on_vahan=True,
            created_by="System Seed",
            updated_by="System Seed",
        ),
    ]

    # Seed documents for Vehicle 2 (Diesel Heavy Truck)
    v2 = vehicles_data[1]
    v2_docs = [
        StatutoryDocument(
            vehicle_id=v2.id,
            document_type=DocumentType.VEHICLE_REGISTRATION.value,
            document_number="MH14TK2098-RC",
            government_fee=2500.00,
            issue_date=date(2023, 2, 10),
            created_by="System Seed",
            updated_by="System Seed",
        ),
        StatutoryDocument(
            vehicle_id=v2.id,
            document_type=DocumentType.STATE_PERMIT.value,
            receipt_number="RCP-SP-2098",
            document_number="SP-MH-77821",
            government_fee=6400.00,
            issue_date=today - timedelta(days=100),
            valid_upto_date=today + timedelta(days=265),
            created_by="System Seed",
            updated_by="System Seed",
        ),
        StatutoryDocument(
            vehicle_id=v2.id,
            document_type=DocumentType.VLDT_CERTIFICATION.value,
            document_number="VLDT-MH14-901",
            government_fee=1800.00,
            issue_date=today - timedelta(days=90),
            valid_upto_date=today + timedelta(days=275),
            is_registered_on_vahan=True,
            created_by="System Seed",
            updated_by="System Seed",
        ),
    ]

    all_docs = [(v1, d) for d in v1_docs] + [(v2, d) for d in v2_docs]
    for _, doc in all_docs:
        db.add(doc)
    db.flush()

    for vehicle, doc in all_docs:
        record_change_history(
            db=db,
            vehicle=vehicle,
            document_type=doc.document_type,
            action="Created",
            previous_value=None,
            updated_value=snapshot_document(doc) or {},
            modified_by="System Seed (Admin)",
        )
        rebuild_notifications_for_document(db=db, vehicle=vehicle, doc=doc, today=today)

    db.commit()
