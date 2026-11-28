"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

type Finding = { type: string; severity: string; evidence: string; rule_version: string };
type Report = {
  id: string; report_type: string; source: string; status: string; assessment: string;
  sanitized_content: string; findings: Finding[]; created_at: string;
  message_embedding?: { status: string; model?: string | null } | null;
};
type Campaign = { id: string; status: string; member_count: number; corroboration_count: number; created_at: string };
type CampaignDetail = {
  id: string; status: string; corroboration_count: number;
  reports: { id: string; assessment: string; sanitized_content: string; created_at: string; findings: Finding[] }[];
  relationships: { score: number; review_status: string; evidence: Record<string, unknown> }[];
};
type User = { email: string; role: string };

const API = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");

async function request<T>(path: string, token: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, ...options.headers },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data as T;
}

function Icon({ name, size = 19 }: { name: string; size?: number }) {
  const common = { width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.7, strokeLinecap: "round" as const, strokeLinejoin: "round" as const, "aria-hidden": true as const };
  const paths: Record<string, React.ReactNode> = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></>,
    file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h8"/></>,
    users: <><path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="10" cy="7" r="4"/><path d="M20 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/></>,
    search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></>,
    shield: <><path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11z"/><path d="m9 12 2 2 4-4"/></>,
    plus: <><path d="M12 5v14M5 12h14"/></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6"/></>,
    close: <><path d="m18 6-12 12M6 6l12 12"/></>,
    logout: <><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5M21 12H9"/></>,
    clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
    check: <path d="m5 12 4 4L19 6"/>,
    alert: <><path d="M10.3 3.9 2.5 17.4A2 2 0 0 0 4.2 20h15.6a2 2 0 0 0 1.7-2.6L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/></>,
  };
  return <svg {...common}>{paths[name] || paths.grid}</svg>;
}

function dateLabel(value: string) {
  return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric" }).format(new Date(value));
}

export default function Home() {
  const [token, setToken] = useState("");
  const [user, setUser] = useState<User | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [reports, setReports] = useState<Report[]>([]);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [section, setSection] = useState<"overview" | "reports" | "campaigns">("overview");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reportType, setReportType] = useState("message");
  const [source, setSource] = useState("sms");
  const [content, setContent] = useState("");
  const [search, setSearch] = useState("");
  const [selectedCampaign, setSelectedCampaign] = useState<CampaignDetail | null>(null);
  const [selectedReport, setSelectedReport] = useState<Report | null>(null);
  const [mobileNav, setMobileNav] = useState(false);

  const loadDashboard = useCallback(async (auth: string) => {
    const [myReports, myCampaigns] = await Promise.all([
      request<Report[]>("/reports?limit=100", auth),
      request<Campaign[]>("/campaigns?limit=100", auth),
    ]);
    setReports(myReports);
    setCampaigns(myCampaigns);
  }, []);

  useEffect(() => {
    const saved = window.localStorage.getItem("trustcircle_token");
    if (!saved) return;
    setToken(saved);
    request<User>("/auth/me", saved)
      .then((profile) => { setUser(profile); return loadDashboard(saved); })
      .catch(() => { window.localStorage.removeItem("trustcircle_token"); setToken(""); });
  }, [loadDashboard]);

  useEffect(() => {
    if (!token || !reports.some((report) => report.status === "processing")) return;
    const timer = window.setInterval(() => loadDashboard(token).catch(() => undefined), 4500);
    return () => window.clearInterval(timer);
  }, [token, reports, loadDashboard]);

  async function authenticate(event: FormEvent) {
    event.preventDefault(); setError(""); setLoading(true);
    try {
      if (authMode === "register") await request<User>("/auth/register", "", { method: "POST", body: JSON.stringify({ email, password }) });
      const auth = await request<{ access_token: string }>("/auth/login", "", { method: "POST", body: JSON.stringify({ email, password }) });
      window.localStorage.setItem("trustcircle_token", auth.access_token);
      setToken(auth.access_token);
      const profile = await request<User>("/auth/me", auth.access_token);
      setUser(profile);
      await loadDashboard(auth.access_token);
    } catch (err) { setError(err instanceof Error ? err.message : "Could not sign in"); }
    finally { setLoading(false); }
  }

  async function submitReport(event: FormEvent) {
    event.preventDefault(); setError(""); setNotice(""); setLoading(true);
    try {
      await request<Report>("/reports", token, { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ report_type: reportType, source, content }) });
      setContent(""); setNotice("Report submitted. We’re checking it now.");
      await loadDashboard(token);
      setSection("reports");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not submit report"); }
    finally { setLoading(false); }
  }

  async function openCampaign(campaign: Campaign) {
    setError("");
    try { setSelectedCampaign(await request<CampaignDetail>(`/campaigns/${campaign.id}`, token)); }
    catch (err) { setError(err instanceof Error ? err.message : "Could not load campaign"); }
  }

  async function corroborate(id: string) {
    try {
      await request(`/campaigns/${id}/corroborations`, token, { method: "POST" });
      setNotice("Your corroboration was recorded as community context.");
      await loadDashboard(token);
      setSelectedCampaign(await request<CampaignDetail>(`/campaigns/${id}`, token));
    } catch (err) { setError(err instanceof Error ? err.message : "Could not record corroboration"); }
  }

  function signOut() {
    window.localStorage.removeItem("trustcircle_token"); setToken(""); setUser(null); setReports([]); setCampaigns([]); setSection("overview");
  }

  function scrollToReportForm() {
    setSection("overview");
    window.setTimeout(() => document.getElementById("report-form")?.scrollIntoView({ behavior: "smooth" }), 80);
  }

  const filteredReports = useMemo(() => reports.filter((item) => `${item.sanitized_content} ${item.source} ${item.assessment}`.toLowerCase().includes(search.toLowerCase())), [reports, search]);
  const stats = useMemo(() => ({ total: reports.length, suspicious: reports.filter((item) => item.assessment === "suspicious").length, campaigns: campaigns.length, processing: reports.filter((item) => item.status === "processing").length }), [reports, campaigns]);

  if (!token || !user) return <main className="auth-screen">
    <section className="auth-art">
      <div className="brand brand-light"><span className="brand-mark"><Icon name="shield" size={20}/></span><span>trustcircle</span></div>
      <div className="auth-art-copy"><span className="eyebrow">SAFER, TOGETHER</span><h1>See the signs.<br/>Stop the next scam.</h1><p>A clear place to report suspicious messages, spot patterns, and help your community stay one step ahead.</p></div>
      <div className="auth-art-bottom"><div className="avatar-stack"><i>R</i><i>M</i><i>A</i><i>+</i></div><span>Community reports make patterns visible.</span></div>
      <div className="art-orb orb-one"/><div className="art-orb orb-two"/><div className="art-grid"/>
    </section>
    <section className="auth-panel"><div className="auth-mobile-brand brand"><span className="brand-mark"><Icon name="shield" size={20}/></span><span>trustcircle</span></div><div className="auth-box"><span className="eyebrow">YOUR COMMUNITY SAFETY DESK</span><h2>{authMode === "login" ? "Welcome back" : "Create your account"}</h2><p className="muted">{authMode === "login" ? "Sign in to review reports and keep your circle informed." : "Join the community working together to stop scams."}</p>
      <div className="auth-toggle"><button className={authMode === "login" ? "active" : ""} onClick={() => { setAuthMode("login"); setError(""); }}>Sign in</button><button className={authMode === "register" ? "active" : ""} onClick={() => { setAuthMode("register"); setError(""); }}>Create account</button></div>
      <form onSubmit={authenticate} className="form-stack"><label>Email address<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@example.com" required/></label><label>Password<input type="password" autoComplete={authMode === "login" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} minLength={authMode === "register" ? 10 : undefined} placeholder={authMode === "register" ? "At least 10 characters" : "Your password"} required/></label>{error && <div className="alert error"><Icon name="alert" size={16}/>{error}</div>}<button className="button primary full" disabled={loading}>{loading ? "Please wait…" : authMode === "login" ? "Sign in" : "Create account"}<Icon name="arrow" size={17}/></button></form>
      <p className="privacy-note"><Icon name="shield" size={15}/> Your reports are private to your account. Shared campaign views use sanitized text.</p></div><div className="auth-footer">© 2026 TrustCircle <span>•</span> Community intelligence, with care</div></section>
  </main>;

  return <main className="app-shell">
    <aside className={`sidebar ${mobileNav ? "mobile-open" : ""}`}>
      <div className="brand"><span className="brand-mark"><Icon name="shield" size={20}/></span><span>trustcircle</span><button className="mobile-close" onClick={() => setMobileNav(false)} aria-label="Close navigation"><Icon name="close"/></button></div>
      <div className="side-label">WORKSPACE</div>
      <nav className="side-nav">{([ ["overview", "Overview", "grid"], ["reports", "My reports", "file"], ["campaigns", "Campaign signals", "users"] ] as const).map(([id, label, icon]) => <button key={id} className={section === id ? "selected" : ""} onClick={() => { setSection(id); setMobileNav(false); }}><Icon name={icon}/><span>{label}</span>{id === "reports" && reports.length > 0 && <b>{reports.length}</b>}</button>)}</nav>
      <div className="sidebar-spacer"/><div className="side-help"><span className="help-icon"><Icon name="shield" size={18}/></span><b>Stay alert</b><p>Trust your instincts. If something feels off, report it.</p><button onClick={scrollToReportForm}>Report a concern <Icon name="arrow" size={14}/></button></div>
      <div className="sidebar-user"><span className="user-avatar">{user.email[0].toUpperCase()}</span><div className="user-details"><strong>{user.email.split("@")[0]}</strong><span>{user.email}</span></div><button className="icon-button" onClick={signOut} title="Sign out" aria-label="Sign out"><Icon name="logout" size={17}/></button></div>
    </aside>
    {mobileNav && <button className="scrim" onClick={() => setMobileNav(false)} aria-label="Close menu"/>}
    <section className="main-area">
      <header className="topbar"><button className="mobile-menu icon-button" onClick={() => setMobileNav(true)} aria-label="Open navigation">☰</button><div className="breadcrumbs"><span>Workspace</span><span>/</span><strong>{section === "overview" ? "Overview" : section === "reports" ? "My reports" : "Campaign signals"}</strong></div><div className="top-actions"><div className="secure-chip"><span/>Private workspace</div><button className="top-avatar" title={user.email}>{user.email[0].toUpperCase()}</button></div></header>
      <div className="page-content">
        <div className="welcome-row"><div><span className="eyebrow">YOUR TRUSTCIRCLE</span><h1>{section === "overview" ? `Good to see you, ${user.email.split("@")[0]}` : section === "reports" ? "Your reports" : "Campaign signals"}</h1><p>{section === "overview" ? "A clearer view of suspicious activity starts with shared awareness." : section === "reports" ? "Review the messages and links you’ve sent for analysis." : "Patterns that may connect reports from your community."}</p></div>{section !== "campaigns" && <button className="button primary" onClick={scrollToReportForm}><Icon name="plus"/> New report</button>}</div>
        {error && <div className="alert error page-alert"><Icon name="alert" size={16}/>{error}<button onClick={() => setError("")}><Icon name="close" size={15}/></button></div>}{notice && <div className="alert success page-alert"><Icon name="check" size={16}/>{notice}<button onClick={() => setNotice("")}><Icon name="close" size={15}/></button></div>}
        {section === "overview" && <>
          <div className="stats-grid"><StatCard label="Reports submitted" value={stats.total} detail="All time" icon="file" tone="sage"/><StatCard label="Marked suspicious" value={stats.suspicious} detail="Needs your attention" icon="alert" tone="amber"/><StatCard label="Campaign signals" value={stats.campaigns} detail="Potential connections" icon="users" tone="blue"/><StatCard label="In review" value={stats.processing} detail="Analysis in progress" icon="clock" tone="violet"/></div>
          <div className="content-grid"><section className="card report-compose" id="report-form"><div className="card-heading"><div><span className="eyebrow">COMMUNITY INTELLIGENCE</span><h2>Report something suspicious</h2><p>Share a message or link. We’ll redact common personal details before analysis.</p></div><div className="heading-mark"><Icon name="shield" size={21}/></div></div>
            <form onSubmit={submitReport} className="report-form"><div className="field-row"><label>What are you reporting?<select value={reportType} onChange={(event) => setReportType(event.target.value)}><option value="message">Suspicious message</option><option value="url">Suspicious link</option></select></label><label>Where did you receive it?<select value={source} onChange={(event) => setSource(event.target.value)}><option value="sms">Text / SMS</option><option value="email">Email</option><option value="messaging_app">Messaging app</option><option value="social_media">Social media</option><option value="website">Website</option><option value="phone">Phone call</option><option value="other">Other</option></select></label></div><label>Paste the message or link<textarea value={content} onChange={(event) => setContent(event.target.value)} placeholder="Example: Your package is on hold. Pay a small fee here…" minLength={3} maxLength={20000} required rows={5}/><span className="field-hint">Avoid adding passwords or account numbers. Common personal details are redacted before analysis.</span></label><div className="form-bottom"><span><Icon name="shield" size={15}/> Your report stays private</span><button className="button primary" disabled={loading || content.trim().length < 3}>{loading ? "Submitting…" : "Submit report"}<Icon name="arrow" size={16}/></button></div></form>
          </section><section className="card activity-card"><div className="section-heading"><div><span className="eyebrow">RECENT ACTIVITY</span><h2>Latest reports</h2></div><button className="text-button" onClick={() => setSection("reports")}>View all <Icon name="arrow" size={15}/></button></div>{reports.length ? <div className="activity-list">{reports.slice(0, 5).map((item) => <ReportRow key={item.id} report={item} onClick={() => setSelectedReport(item)}/>)}</div> : <EmptyState title="No reports yet" text="Your reports will appear here once you submit something for review."/>}</section></div>
          <section className="card campaign-strip"><div className="section-heading"><div><span className="eyebrow">PATTERNS IN THE COMMUNITY</span><h2>Campaign signals</h2></div><button className="text-button" onClick={() => setSection("campaigns")}>Explore signals <Icon name="arrow" size={15}/></button></div>{campaigns.length ? <div className="campaign-grid">{campaigns.slice(0, 3).map((campaign) => <CampaignCard key={campaign.id} campaign={campaign} onClick={() => openCampaign(campaign)}/>)}</div> : <EmptyState title="No connected patterns yet" text="When reports share meaningful signals, candidate connections will appear here."/>}</section>
        </>}
        {section === "reports" && <section className="card table-card"><div className="table-toolbar"><div><span className="eyebrow">REPORT HISTORY</span><h2>All submitted reports</h2></div><div className="search-box"><Icon name="search" size={17}/><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search your reports"/></div></div>{filteredReports.length ? <div className="report-list">{filteredReports.map((item) => <ReportRow key={item.id} report={item} onClick={() => setSelectedReport(item)}/>)}</div> : <EmptyState title={search ? "No matching reports" : "No reports yet"} text={search ? "Try another search term." : "Submit your first suspicious message or link to get started."}/>}</section>}
        {section === "campaigns" && <section className="card table-card"><div className="table-toolbar"><div><span className="eyebrow">COMMUNITY SIGNALS</span><h2>Potentially connected reports</h2><p className="muted">These are candidate patterns for review, not confirmed scams.</p></div></div>{campaigns.length ? <div className="campaign-grid all-campaigns">{campaigns.map((campaign) => <CampaignCard key={campaign.id} campaign={campaign} onClick={() => openCampaign(campaign)}/>)}</div> : <EmptyState title="No campaign signals yet" text="As reports are reviewed, similar activity may form candidate campaign patterns."/>}</section>}
        <footer className="page-footer"><span>TrustCircle helps you make informed decisions.</span><span>Analysis is guidance, not a guarantee.</span></footer>
      </div>
    </section>
    {selectedCampaign && <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelectedCampaign(null); }}><section className="detail-modal"><div className="modal-heading"><div><span className="eyebrow">CAMPAIGN SIGNAL</span><h2>Potentially connected reports</h2></div><button className="icon-button" onClick={() => setSelectedCampaign(null)} aria-label="Close"><Icon name="close"/></button></div><div className="modal-meta"><StatusBadge value={selectedCampaign.status}/><span>{selectedCampaign.reports.length} reports in this pattern</span><span>{selectedCampaign.corroboration_count} community notes</span></div><div className="campaign-reports">{selectedCampaign.reports.map((item) => <article key={item.id} className="campaign-report"><div className="report-row-top"><StatusBadge value={item.assessment}/><span>{dateLabel(item.created_at)}</span></div><p>{item.sanitized_content}</p>{item.findings?.length > 0 && <small>{item.findings.length} review signals</small>}</article>)}</div><div className="modal-footnote"><Icon name="alert" size={17}/><span>Connections are algorithmic candidates and may be incorrect. Corroboration adds context; it doesn’t confirm fraud.</span></div><button className="button primary full" onClick={() => corroborate(selectedCampaign.id)} disabled={selectedCampaign.status !== "candidate"}>Add my corroboration <Icon name="arrow" size={16}/></button></section></div>}
    {selectedReport && <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelectedReport(null); }}><section className="detail-modal"><div className="modal-heading"><div><span className="eyebrow">REPORT DETAILS</span><h2>Your submitted report</h2></div><button className="icon-button" onClick={() => setSelectedReport(null)} aria-label="Close"><Icon name="close"/></button></div><div className="modal-meta"><StatusBadge value={selectedReport.status}/><StatusBadge value={selectedReport.assessment}/><span>{dateLabel(selectedReport.created_at)}</span></div><div className="report-detail-text">{selectedReport.sanitized_content}</div><div className="detail-section"><h3>Analysis signals</h3>{selectedReport.findings?.length ? selectedReport.findings.map((finding, i) => <div className="finding" key={`${finding.type}-${i}`}><span className={`severity-dot ${finding.severity}`}/><div><strong>{finding.type.replaceAll("_", " ")}</strong><p>{finding.evidence}</p></div></div>) : <p className="muted">{selectedReport.status === "processing" ? "Analysis is in progress. This panel will update shortly." : "No additional signals were found."}</p>}</div><div className="detail-section embed-row"><div><h3>Semantic matching</h3><p>Used to find messages with similar meaning.</p></div><StatusBadge value={selectedReport.message_embedding?.status || (selectedReport.status === "processing" ? "processing" : "unavailable")}/></div></section></div>}
  </main>;
}

function StatCard({ label, value, detail, icon, tone }: { label: string; value: number; detail: string; icon: string; tone: string }) {
  return <article className="stat-card"><span className={`stat-icon ${tone}`}><Icon name={icon}/></span><div className="stat-value">{value}</div><div className="stat-label">{label}</div><div className="stat-detail">{detail}</div></article>;
}

function StatusBadge({ value }: { value: string }) {
  const key = value.toLowerCase().replaceAll("_", "-");
  const labels: Record<string, string> = { suspicious: "Suspicious", "insufficient-evidence": "Insufficient evidence", processing: "In review", completed: "Completed", failed: "Could not process", candidate: "Candidate", related: "Reviewed related", "not-related": "Reviewed", disabled: "Disabled", unavailable: "Unavailable" };
  return <span className={`status-badge status-${key}`}><i/>{labels[key] || value.replaceAll("_", " ")}</span>;
}

function ReportRow({ report, onClick }: { report: Report; onClick: () => void }) {
  return <button className="report-row" onClick={onClick}><span className={`report-type-icon ${report.report_type}`}><Icon name={report.report_type === "url" ? "search" : "file"} size={17}/></span><span className="report-row-main"><strong>{report.sanitized_content.slice(0, 96)}{report.sanitized_content.length > 96 ? "…" : ""}</strong><small>{report.source.replaceAll("_", " ")} <i>•</i> {dateLabel(report.created_at)}</small></span><StatusBadge value={report.status === "completed" ? report.assessment : report.status}/><Icon name="arrow" size={17}/></button>;
}

function CampaignCard({ campaign, onClick }: { campaign: Campaign; onClick: () => void }) {
  return <button className="campaign-card" onClick={onClick}><div className="campaign-card-top"><span className="campaign-icon"><Icon name="users" size={18}/></span><StatusBadge value={campaign.status}/></div><strong>Signal group <span>#{campaign.id.slice(0, 6)}</span></strong><p>{campaign.member_count} related reports · {campaign.corroboration_count} community notes</p><div className="campaign-card-bottom"><span>{dateLabel(campaign.created_at)}</span><span className="circle-arrow"><Icon name="arrow" size={15}/></span></div></button>;
}

function EmptyState({ title, text }: { title: string; text: string }) {
  return <div className="empty-state"><span><Icon name="search" size={21}/></span><strong>{title}</strong><p>{text}</p></div>;
}
