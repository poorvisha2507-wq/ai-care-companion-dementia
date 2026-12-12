import { useCallback, useEffect, useState } from "react";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function request(path, options = {}) {
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || "Something went wrong. Please try again.");
  }
  return response.status === 204 ? null : response.json();
}

function formatTime(value) {
  return new Date(value).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
}

export default function App() {
  const [data, setData] = useState({ reminders: [], family: [], memories: [], events: [] });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [caregiverMode, setCaregiverMode] = useState(false);
  const [reminderForm, setReminderForm] = useState({ title: "", due_at: "", details: "" });
  const [familyForm, setFamilyForm] = useState({ name: "", relationship: "", notes: "" });
  const [memoryForm, setMemoryForm] = useState({ subject: "", information: "" });

  const refresh = useCallback(async () => {
    try {
      setData(await request("/api/overview"));
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    refresh();
    const timer = window.setInterval(refresh, 15000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  async function acknowledge(id) {
    try {
      await request(`/api/reminders/${id}/ack`, { method: "POST" });
      setNotice("Thank you — reminder marked as done.");
      refresh();
    } catch (e) {
      setError(e.message);
    }
  }

  async function sendSOS(message = "The patient asked for help.") {
    setBusy(true);
    try {
      const result = await request("/api/sos", { method: "POST", body: JSON.stringify({ message }) });
      const deliveryMessage = result.notification_delivery === "sent"
        ? `Caregiver alert sent by ${result.notifications_sent.join(" and ")}.`
        : result.notification_delivery === "failed"
          ? "Your help request was recorded, but notification delivery failed. Please contact your caregiver another way."
          : "Your help request was recorded. No notification service is configured yet.";
      setNotice(deliveryMessage);
      refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function askCompanion(text = question) {
    if (!text.trim()) return;
    try {
      const result = await request("/api/memory/ask", {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });
      setAnswer(result.answer);
      speak(result.answer);
    } catch (e) {
      setError(e.message);
    }
  }

  async function submitCareForm(event, endpoint, payload, reset) {
    event.preventDefault();
    try {
      await request(endpoint, { method: "POST", body: JSON.stringify(payload) });
      reset();
      setNotice("Saved successfully.");
      refresh();
    } catch (e) {
      setError(e.message);
    }
  }

  function speak(text) {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
    }
  }

  function startVoice() {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      setError("Voice input is not supported in this browser. You can type your question instead.");
      return;
    }
    const recognition = new Recognition();
    recognition.lang = "en-US";
    recognition.onstart = () => setListening(true);
    recognition.onend = () => setListening(false);
    recognition.onerror = () => {
      setListening(false);
      setError("I could not hear that clearly. Please try again or type your question.");
    };
    recognition.onresult = (event) => {
      const text = event.results[0][0].transcript;
      setQuestion(text);
      if (/\b(help|emergency|sos)\b/i.test(text)) sendSOS(text);
      else askCompanion(text);
    };
    recognition.start();
  }

  const pending = data.reminders.filter((item) => !item.acknowledged);

  return (
    <main className="shell">
      <header className="topbar">
        <a className="brand" href="#" aria-label="Care Companion home">
          <span className="brand-icon">+</span>
          <span>Care Companion<small>Here for you, every day</small></span>
        </a>
        <div className="top-actions">
          <span className="today">{new Date().toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" })}</span>
          <button className="mode-button" onClick={() => setCaregiverMode(!caregiverMode)}>
            {caregiverMode ? "Patient view" : "Caregiver view"}
          </button>
        </div>
      </header>

      <section className="welcome">
        <div>
          <p className="eyebrow">YOUR DAILY COMPANION</p>
          <h1>Hello, we're here to help.</h1>
          <p className="subhead">A little support with your day, whenever you need it.</p>
        </div>
        <button className="sos-button" disabled={busy} onClick={() => sendSOS()}>
          <span aria-hidden="true">♡</span> {busy ? "Sending…" : "I need help"}
        </button>
      </section>

      {error && <div className="banner error" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></div>}
      {notice && <div className="banner success" role="status">{notice}<button onClick={() => setNotice("")}>Dismiss</button></div>}

      <section className="grid">
        <article className="card reminders-card">
          <div className="card-heading">
            <div><p className="eyebrow">A GENTLE NUDGE</p><h2>Today's reminders</h2></div>
            <span className="count">{pending.length} to do</span>
          </div>
          {pending.length === 0 ? <p className="empty">You're all caught up. Well done!</p> : (
            <ul className="reminder-list">
              {pending.map((item) => (
                <li className="reminder" key={item.id}>
                  <span className="checkmark">○</span>
                  <div className="reminder-copy">
                    <strong>{item.title}</strong>
                    <span>{formatTime(item.due_at)}{item.details ? ` · ${item.details}` : ""}</span>
                    {item.escalated && <em>Caregiver has been notified</em>}
                  </div>
                  <button className="done-button" onClick={() => acknowledge(item.id)}>Okay</button>
                </li>
              ))}
            </ul>
          )}
        </article>

        <article className="card companion-card">
          <p className="eyebrow">ASK YOUR COMPANION</p>
          <h2>Need help remembering?</h2>
          <p className="muted">Ask a question about information your caregiver has saved.</p>
          <form onSubmit={(e) => { e.preventDefault(); askCompanion(); }}>
            <input value={question} onChange={(e) => setQuestion(e.target.value)}
              placeholder="For example: Who is Anita?" aria-label="Ask a memory question" />
            <button type="submit" className="primary-button">Ask</button>
          </form>
          <button className="voice-button" onClick={startVoice}>{listening ? "Listening…" : "🎙 Ask by voice"}</button>
          {answer && <div className="answer" role="status">{answer}</div>}
        </article>

        <article className="card">
          <div className="card-heading"><div><p className="eyebrow">YOUR PEOPLE</p><h2>Family & friends</h2></div></div>
          {data.family.length === 0 ? <p className="empty">Your caregiver can add familiar people here.</p> : (
            <div className="people-list">
              {data.family.map((person, i) => (
                <div className="person" key={person.id}>
                  <span className={`avatar avatar-${i % 4}`}>{person.name.charAt(0).toUpperCase()}</span>
                  <div><strong>{person.name}</strong><span>{person.relationship}</span></div>
                  {person.notes && <small className="person-note">{person.notes}</small>}
                </div>
              ))}
            </div>
          )}
          <p className="privacy-note">Familiar people are shown from your caregiver's saved list. This demo does not identify faces.</p>
        </article>

        <article className="card">
          <div className="card-heading"><div><p className="eyebrow">RECENT ACTIVITY</p><h2>Care log</h2></div></div>
          {data.events.length === 0 ? <p className="empty">No recent activity to show.</p> : (
            <ul className="event-list">
              {data.events.slice(0, 6).map((event) => (
                <li key={event.id}><span className={`event-dot ${event.event_type}`} />
                  <div><strong>{event.message}</strong><span>{formatTime(event.created_at)}</span></div>
                </li>
              ))}
            </ul>
          )}
        </article>
      </section>
      {caregiverMode && (
        <section className="caregiver-panel">
          <div className="caregiver-title">
            <div><p className="eyebrow">CAREGIVER TOOLS</p><h2>Manage care information</h2></div>
            <p className="muted">Add routine reminders, familiar people, and memory notes.</p>
          </div>
          <div className="form-grid">
            <form className="manage-form" onSubmit={(e) => submitCareForm(
              e, "/api/reminders",
              { ...reminderForm, due_at: new Date(reminderForm.due_at).toISOString(), grace_minutes: 10 },
              () => setReminderForm({ title: "", due_at: "", details: "" }),
            )}>
              <h3>Add a reminder</h3>
              <input required placeholder="Reminder title" value={reminderForm.title}
                onChange={(e) => setReminderForm({ ...reminderForm, title: e.target.value })} />
              <input required type="datetime-local" value={reminderForm.due_at}
                onChange={(e) => setReminderForm({ ...reminderForm, due_at: e.target.value })} />
              <input placeholder="Optional details" value={reminderForm.details}
                onChange={(e) => setReminderForm({ ...reminderForm, details: e.target.value })} />
              <button className="primary-button">Save reminder</button>
            </form>
            <form className="manage-form" onSubmit={(e) => submitCareForm(
              e, "/api/family", familyForm,
              () => setFamilyForm({ name: "", relationship: "", notes: "" }),
            )}>
              <h3>Add a familiar person</h3>
              <input required placeholder="Name" value={familyForm.name}
                onChange={(e) => setFamilyForm({ ...familyForm, name: e.target.value })} />
              <input required placeholder="Relationship" value={familyForm.relationship}
                onChange={(e) => setFamilyForm({ ...familyForm, relationship: e.target.value })} />
              <input placeholder="Helpful note" value={familyForm.notes}
                onChange={(e) => setFamilyForm({ ...familyForm, notes: e.target.value })} />
              <button className="primary-button">Save person</button>
            </form>
            <form className="manage-form" onSubmit={(e) => submitCareForm(
              e, "/api/memories", memoryForm,
              () => setMemoryForm({ subject: "", information: "" }),
            )}>
              <h3>Add a memory note</h3>
              <input required placeholder="Topic (e.g. Home)" value={memoryForm.subject}
                onChange={(e) => setMemoryForm({ ...memoryForm, subject: e.target.value })} />
              <textarea required placeholder="Short, reassuring information" value={memoryForm.information}
                onChange={(e) => setMemoryForm({ ...memoryForm, information: e.target.value })} />
              <button className="primary-button">Save memory</button>
            </form>
          </div>
        </section>
      )}
      <footer>Care Companion is a support tool, not a medical device or emergency service. In an emergency, contact local emergency services.</footer>
    </main>
  );
}
