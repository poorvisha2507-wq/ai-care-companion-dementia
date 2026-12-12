# AI Care Companion

A caregiver-support prototype based on the supplied abstract. It includes a patient-friendly reminder board, one-tap SOS, missed-reminder escalation, voice input/output in supported browsers, caregiver-managed family and memory entries, a care activity log, and optional email/WhatsApp notifications.

> **Safety:** This is a demonstration project, not a medical device or emergency service. It does not diagnose, prescribe, or guarantee that a caregiver has received an alert. Always follow the patient's care plan and contact local emergency services in an emergency. Do not store sensitive medical information in this demo.

## Requirements

- Python 3.10+
- Node.js 18+
- MySQL 8+ if using MySQL; SQLite is the default for a quick demo

The supplied abstract lists Windows 8.1; current Node/Vite tooling requires a newer supported Windows release. Use Windows 10/11 (or another supported OS) for the frontend development environment.

## Run locally

1. In `backend`, create and activate a virtual environment, then install dependencies:

   ```powershell
   cd backend
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   Copy-Item .env.example .env
   uvicorn app:app --reload
   ```

2. In a second terminal:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

3. Open the Vite URL (normally `http://localhost:5173`). The API is at `http://localhost:8000`; interactive API documentation is at `http://localhost:8000/docs`.

The backend creates the database tables and a few sample reminders, people, and memories on first start. The default database is `backend/care_companion.db`.

## MySQL configuration

Create a database and user, then set `DATABASE_URL` in `backend/.env`:

```text
DATABASE_URL=mysql+pymysql://care_user:your_password@localhost:3306/care_companion
```

The tables are created automatically when the API starts.

## Optional notifications

For email, set `CAREGIVER_EMAIL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, and `SMTP_FROM` in `backend/.env`. For WhatsApp, configure a Twilio account and set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`, and `CAREGIVER_WHATSAPP`. Leave these blank for local demonstrations; SOS and missed reminders are still recorded in the care log.

## Included flows and limitations

- Reminders are acknowledged with **Okay**. If an unacknowledged reminder remains overdue beyond its grace period, a background monitor records an event and attempts configured notifications.
- The SOS button and spoken help/emergency/SOS phrases record an alert and attempt configured notifications.
- Switch to **Caregiver view** to add reminders, familiar-person cards, and memory notes.
- Voice recognition uses the browser Web Speech API and depends on browser support and permission. Spoken answers use browser speech synthesis.
- Memory answers are selected from caregiver-entered facts using simple keyword matching; this is not a generative AI model.
- Family profiles are caregiver-entered reference cards. This prototype does **not** perform facial recognition. Real biometric identification requires consent, secure enrollment/storage, accuracy evaluation, and a safe fallback; it should not be used to make care or emergency decisions without those safeguards.
- Authentication, role-based access, encryption-at-rest, audit controls, production deployment, and clinical validation are outside this classroom/demo prototype and must be added before real patient use.

## API summary

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | API status |
| GET | `/api/overview` | Reminders, family, memories, recent care events |
| POST | `/api/reminders` | Create reminder |
| POST | `/api/reminders/{id}/ack` | Acknowledge reminder |
| POST / DELETE | `/api/family` and `/api/family/{id}` | Manage familiar-person cards |
| POST | `/api/memories` | Add a caregiver-entered memory |
| POST | `/api/memory/ask` | Search stored memories |
| POST | `/api/sos` | Record SOS and send configured alerts |
