import asyncio
import base64
import logging
import os
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker
import smtplib

load_dotenv()
logger = logging.getLogger("care_companion")


class Base(DeclarativeBase):
    pass


class Reminder(Base):
    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    details: Mapped[str] = mapped_column(Text, default="")
    due_at: Mapped[datetime] = mapped_column(DateTime)
    grace_minutes: Mapped[int] = mapped_column(Integer, default=10)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FamilyMember(Base):
    __tablename__ = "family_members"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    relationship: Mapped[str] = mapped_column(String(120))
    notes: Mapped[str] = mapped_column(Text, default="")


class Memory(Base):
    __tablename__ = "memories"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject: Mapped[str] = mapped_column(String(160))
    information: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CareEvent(Base):
    __tablename__ = "care_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


database_url = os.getenv("DATABASE_URL", "sqlite:///./care_companion.db")
engine_options = {"pool_pre_ping": True}
if database_url.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}
engine = create_engine(database_url, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class ReminderCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    details: str = Field(default="", max_length=3000)
    due_at: datetime
    grace_minutes: int = Field(default=10, ge=1, le=1440)


class FamilyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    relationship: str = Field(min_length=1, max_length=120)
    notes: str = Field(default="", max_length=3000)


class MemoryCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=160)
    information: str = Field(min_length=1, max_length=5000)


class SOSCreate(BaseModel):
    message: str = Field(default="The patient asked for help.", max_length=1000)


def add_event(db: Session, event_type: str, message: str) -> CareEvent:
    event = CareEvent(event_type=event_type, message=message)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def notify_caregivers(message: str) -> list[str]:
    sent = []
    email_to = os.getenv("CAREGIVER_EMAIL")
    smtp_host = os.getenv("SMTP_HOST")
    if email_to and smtp_host:
        email = EmailMessage()
        email["Subject"] = "Care Companion alert"
        email["From"] = os.getenv("SMTP_FROM") or os.getenv("SMTP_USER", "")
        email["To"] = email_to
        email.set_content(message)
        try:
            with smtplib.SMTP(smtp_host, int(os.getenv("SMTP_PORT", "587")), timeout=10) as smtp:
                smtp.starttls()
                if os.getenv("SMTP_USER"):
                    smtp.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
                smtp.send_message(email)
            sent.append("email")
        except (OSError, smtplib.SMTPException, ValueError) as error:
            logger.warning("Caregiver email notification failed: %s", error)

    sid = os.getenv("TWILIO_ACCOUNT_SID")
    token = os.getenv("TWILIO_AUTH_TOKEN")
    whatsapp_to = os.getenv("CAREGIVER_WHATSAPP")
    whatsapp_from = os.getenv("TWILIO_WHATSAPP_FROM")
    if sid and token and whatsapp_to and whatsapp_from:
        endpoint = "https://api.twilio.com/2010-04-01/Accounts/{}/Messages.json".format(sid)
        payload = urlencode({"From": whatsapp_from, "To": whatsapp_to, "Body": message}).encode()
        auth = base64.b64encode("{}:{}".format(sid, token).encode()).decode()
        request = Request(endpoint, data=payload, headers={"Authorization": "Basic " + auth})
        try:
            with urlopen(request, timeout=10) as response:
                if 200 <= response.status < 300:
                    sent.append("whatsapp")
        except (HTTPError, URLError, OSError) as error:
            logger.warning("Caregiver WhatsApp notification failed: %s", error)
    return sent


def serialize_reminder(reminder: Reminder) -> dict:
    return {
        "id": reminder.id,
        "title": reminder.title,
        "details": reminder.details,
        "due_at": reminder.due_at.isoformat(),
        "grace_minutes": reminder.grace_minutes,
        "acknowledged": reminder.acknowledged,
        "escalated": reminder.escalated,
    }


def serialize_event(event: CareEvent) -> dict:
    return {"id": event.id, "event_type": event.event_type, "message": event.message,
            "created_at": event.created_at.isoformat()}


def check_overdue_reminders():
    with SessionLocal() as db:
        now = datetime.utcnow()
        reminders = db.scalars(select(Reminder).where(
            Reminder.acknowledged.is_(False), Reminder.escalated.is_(False),
            Reminder.due_at <= now,
        )).all()
        for reminder in reminders:
            if now >= reminder.due_at + timedelta(minutes=reminder.grace_minutes):
                reminder.escalated = True
                db.commit()
                message = "Reminder missed: {}. Please check on the patient.".format(reminder.title)
                add_event(db, "missed_reminder", message)
                notify_caregivers(message)


async def reminder_monitor():
    while True:
        check_overdue_reminders()
        await asyncio.sleep(30)


def initialize_database():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.scalar(select(Reminder.id).limit(1)) is None:
            db.add_all([
                Reminder(title="Take morning medicine", details="Take the medicine listed in your care plan.",
                         due_at=datetime.utcnow() + timedelta(minutes=30), grace_minutes=10),
                Reminder(title="Have a glass of water", details="A gentle hydration reminder.",
                         due_at=datetime.utcnow() + timedelta(hours=1), grace_minutes=20),
            ])
        if db.scalar(select(FamilyMember.id).limit(1)) is None:
            db.add_all([
                FamilyMember(name="Anita", relationship="Daughter", notes="Lives nearby. Call if help is needed."),
                FamilyMember(name="Ravi", relationship="Grandson", notes="Enjoys visiting on weekends."),
            ])
        if db.scalar(select(Memory.id).limit(1)) is None:
            db.add_all([
                Memory(subject="Home", information="You are at home. Your daughter Anita lives nearby."),
                Memory(subject="Family", information="Anita is your daughter and Ravi is your grandson."),
            ])
        db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    monitor = asyncio.create_task(reminder_monitor())
    try:
        yield
    finally:
        monitor.cancel()
        with suppress(asyncio.CancelledError):
            await monitor


app = FastAPI(title="AI Care Companion", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "AI Care Companion"}


@app.get("/api/overview")
def overview(db: Session = Depends(get_db)):
    reminders = db.scalars(select(Reminder).order_by(Reminder.due_at)).all()
    family = db.scalars(select(FamilyMember).order_by(FamilyMember.name)).all()
    memories = db.scalars(select(Memory).order_by(Memory.subject)).all()
    events = db.scalars(select(CareEvent).order_by(CareEvent.created_at.desc()).limit(12)).all()
    return {
        "reminders": [serialize_reminder(item) for item in reminders],
        "family": [{"id": item.id, "name": item.name, "relationship": item.relationship, "notes": item.notes}
                   for item in family],
        "memories": [{"id": item.id, "subject": item.subject, "information": item.information}
                     for item in memories],
        "events": [serialize_event(item) for item in events],
    }


@app.post("/api/reminders", status_code=201)
def create_reminder(payload: ReminderCreate, db: Session = Depends(get_db)):
    due_at = payload.due_at.replace(tzinfo=None) if payload.due_at.tzinfo else payload.due_at
    reminder = Reminder(title=payload.title, details=payload.details, due_at=due_at,
                        grace_minutes=payload.grace_minutes)
    db.add(reminder)
    db.commit()
    db.refresh(reminder)
    return serialize_reminder(reminder)


@app.post("/api/reminders/{reminder_id}/ack")
def acknowledge_reminder(reminder_id: int, db: Session = Depends(get_db)):
    reminder = db.get(Reminder, reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found")
    reminder.acknowledged = True
    db.commit()
    add_event(db, "acknowledged", "Reminder acknowledged: {}".format(reminder.title))
    return serialize_reminder(reminder)


@app.post("/api/family", status_code=201)
def add_family_member(payload: FamilyCreate, db: Session = Depends(get_db)):
    member = FamilyMember(**payload.model_dump())
    db.add(member)
    db.commit()
    db.refresh(member)
    return {"id": member.id, "name": member.name, "relationship": member.relationship, "notes": member.notes}


@app.delete("/api/family/{member_id}", status_code=204)
def delete_family_member(member_id: int, db: Session = Depends(get_db)):
    member = db.get(FamilyMember, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Family member not found")
    db.delete(member)
    db.commit()


@app.post("/api/memories", status_code=201)
def add_memory(payload: MemoryCreate, db: Session = Depends(get_db)):
    memory = Memory(**payload.model_dump())
    db.add(memory)
    db.commit()
    db.refresh(memory)
    return {"id": memory.id, "subject": memory.subject, "information": memory.information}


@app.post("/api/memory/ask")
def ask_memory(payload: SOSCreate, db: Session = Depends(get_db)):
    question_words = {word.lower().strip(".,?!") for word in payload.message.split() if len(word) > 2}
    memories = db.scalars(select(Memory)).all()
    ranked = sorted(
        memories,
        key=lambda item: len(question_words & set((item.subject + " " + item.information).lower().split())),
        reverse=True,
    )
    if ranked and question_words:
        best = ranked[0]
        score = len(question_words & set((best.subject + " " + best.information).lower().split()))
        if score:
            return {"answer": best.information, "source": best.subject}
    return {"answer": "I do not have that information saved yet. Please ask your caregiver.", "source": None}


@app.post("/api/sos", status_code=201)
def send_sos(payload: SOSCreate, db: Session = Depends(get_db)):
    event = add_event(db, "sos", "SOS alert: {}".format(payload.message))
    channels = notify_caregivers(event.message)
    configured = bool(
        (os.getenv("CAREGIVER_EMAIL") and os.getenv("SMTP_HOST"))
        or (os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN")
            and os.getenv("CAREGIVER_WHATSAPP") and os.getenv("TWILIO_WHATSAPP_FROM"))
    )
    return {
        "status": "alert_recorded",
        "notifications_sent": channels,
        "notification_delivery": "sent" if channels else "failed" if configured else "not_configured",
        "event": serialize_event(event),
    }
