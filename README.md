# ITMS / E&M Portal — Vehicle Statutory Compliance Management Module

Full-stack containerized base project implementing the **Vehicle Statutory Compliance Management Module SRS** with:

- **Frontend:** React 18 + TypeScript + Vite (`frontend/`)
- **Backend:** Python 3.11 + FastAPI + SQLAlchemy 2.0 + APScheduler (`backend/`)
- **Database:** PostgreSQL 16 (`db` service)
- **Email Sandbox:** MailHog (`mailhog` service) for inspecting 30 / 15 / 7-day expiry email alerts
- **Containers:** Dockerfiles for frontend & backend + `docker-compose.yml`

---

## Implemented SRS Capabilities

- **Conditional Document Visibility (Section 4, BR-03, BR-04):**
  - **PUC** shown & accepted only for `Diesel` vehicles.
  - **Trolley Registration** shown & accepted only for `Trailer` vehicles.
  - **Insurance** displays existing read-only Vehicle Master details (BR-05).
- **Document-Specific Rules (Section 3.3, BR-01..BR-12):**
  - **Vehicle Registration** & **Trolley Registration** do not display or require `Valid Upto Date` (BR-06, BR-07).
  - **National Permit** is optional unless `Government Fee` is entered, which dynamically makes all permit fields mandatory (BR-02).
  - **VLDT Certification** & **Trolley Registration** include `Is Registered on VAHAN Portal (Yes / No)` (BR-11), and Trolley includes `RFID Number`.
- **Document Upload & Download:** Supports `.pdf`, `.jpg`, `.jpeg`, `.png`, `.webp` with size/extension validation.
- **Automated Expiry Notification Scheduler (Section 5):**
  - Schedules `30`, `15`, and `7` days prior to `Valid Upto Date` (BR-08).
  - Automatically cancels pending schedules & regenerates on document update while retaining historical records (BR-09).
- **Immutable Audit Trail (Section 6, BR-10):** Records `Created` / `Updated` snapshots with `previous_value`, `updated_value`, `modified_by`, `modified_date`, and `modified_time`.
- **Portal Role Context (Section 2):** Switchable role context (`Admin`, `Depot / Site User`, `Project Manager`, `Management`).

---

## Quick Start with Docker

```bash
cp .env.example .env
docker compose up --build
```

Services once running:
- **Portal UI:** http://localhost:3000
- **Backend API & Swagger Docs:** http://localhost:8000/docs
- **MailHog Email Inbox:** http://localhost:8025
- **PostgreSQL:** `localhost:5432` (`compliance_db`)

---

## Local Development (Without Docker)

### Backend
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
set DATABASE_URL=sqlite:///./local_compliance.db
uvicorn app.main:app --reload --port 8000
```

Run backend tests:
```bash
cd backend
pytest -v
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```
