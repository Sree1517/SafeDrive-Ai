import React, { useState, useEffect, useCallback, useRef } from 'react';
import { createWSConnection } from './services/websocket';
import * as api from './services/api';
import './App.css';

/* ================================================================
   STATE COLORS
   ================================================================ */
const STATE_COLORS = {
  SAFE: '#00c853',
  NEEDS_ATTENTION: '#ff9100',
  SEVERE_DROWSINESS: '#ff1744',
  MONITORING_UNAVAILABLE: '#78909c',
  HARDWARE_DISCONNECTED: '#ff6d00',
};

const STATE_LABELS = {
  SAFE: 'SAFE',
  NEEDS_ATTENTION: 'NEEDS ATTENTION',
  SEVERE_DROWSINESS: 'SEVERE DROWSINESS',
  MONITORING_UNAVAILABLE: 'MONITORING UNAVAILABLE',
  HARDWARE_DISCONNECTED: 'HARDWARE DISCONNECTED',
};

/* ================================================================
   MAIN APP
   ================================================================ */
export default function App() {
  const [tab, setTab] = useState('dashboard');
  const tabs = [
    { id: 'dashboard', label: 'Dashboard' },
    { id: 'xai', label: 'AI Explainability & Simulation' },
    { id: 'logs', label: 'Monitoring Logs' },
    { id: 'incidents', label: 'Incidents' },
    { id: 'settings', label: 'Settings' },
  ];

  return (
    <div className="app">
      <header className="app-header">
        <div className="app-logo">
          <span className="logo-icon">🛡️</span>
          <h1>SafeDrive AI</h1>
          <span className="app-subtitle">Driver Monitoring System</span>
        </div>
        <nav className="app-nav">
          {tabs.map(t => (
            <button key={t.id} className={`nav-btn ${tab === t.id ? 'active' : ''}`} onClick={() => setTab(t.id)}>
              {t.label}
            </button>
          ))}
        </nav>
      </header>
      <main className="app-main">
        {tab === 'dashboard' && <Dashboard />}
        {tab === 'xai' && <AIExplainabilitySimulation />}
        {tab === 'logs' && <MonitoringLogs />}
        {tab === 'incidents' && <IncidentHistory />}
        {tab === 'settings' && <Settings />}
      </main>
    </div>
  );
}

/* ================================================================
   DASHBOARD
   ================================================================ */
const STATE_DESCRIPTIONS = {
  SAFE: 'Driver alert · Motor running · Green LED steady',
  NEEDS_ATTENTION: 'Drowsiness risk detected · Buzzer & blinkers active · Email alert triggered',
  SEVERE_DROWSINESS: 'EMERGENCY STOP · Motor OFF · Red alert & emergency email dispatched',
  MONITORING_UNAVAILABLE: 'Start monitoring or position face in view of camera',
  HARDWARE_DISCONNECTED: 'Arduino disconnected — check COM port in Settings',
};

function Dashboard() {
  const [wsData, setWsData] = useState(null);
  const [statusSnap, setStatusSnap] = useState(null);
  const [hwSnap, setHwSnap] = useState(null);
  const [emergencyEmail, setEmergencyEmail] = useState(() => localStorage.getItem('safedrive_emergency_email') || '');
  const [monitoring, setMonitoring] = useState(false);
  const [loading, setLoading] = useState(false);
  const [ackLoading, setAckLoading] = useState(false);
  const [hwTestMsg, setHwTestMsg] = useState('');
  const [hwTestLoading, setHwTestLoading] = useState(false);
  const [error, setError] = useState('');
  const wsRef = useRef(null);

  const refreshSnapshots = useCallback(() => {
    api.getMonitoringStatus().then(r => {
      setStatusSnap(r.data);
      setMonitoring(r.data.monitoring);
    }).catch(() => {});
    api.getHardwareStatus().then(r => {
      setHwSnap(r.data);
    }).catch(() => {});
  }, []);

  useEffect(() => {
    refreshSnapshots();
    api.getPrimaryEmergencyContact().then(r => {
      const em = r.data?.primary?.email;
      if (em) setEmergencyEmail(prev => prev || em);
    }).catch(() => {});
  }, [refreshSnapshots]);

  useEffect(() => {
    const ws = createWSConnection(
      (data) => { if (data.type === 'monitoring_update') setWsData(data); },
      () => {},
      () => {}
    );
    wsRef.current = ws;
    return () => { if (ws) ws.close(); };
  }, []);

  const handleEmailChange = (val) => {
    setEmergencyEmail(val);
    localStorage.setItem('safedrive_emergency_email', val);
  };

  const handleStart = async () => {
    setLoading(true); setError('');
    try {
      await api.startMonitoring(null, 0, emergencyEmail.trim() || null);
      setMonitoring(true);
    } catch (e) { setError(e.response?.data?.detail || 'Failed to start'); }
    setLoading(false);
  };

  const handleStop = async () => {
    setLoading(true);
    try { await api.stopMonitoring(); setMonitoring(false); setWsData(null); refreshSnapshots(); }
    catch (e) { setError(e.response?.data?.detail || 'Failed to stop'); }
    setLoading(false);
  };

  const handleAck = async () => {
    setAckLoading(true);
    try { await api.acknowledgeAlert(); } catch (e) { setError(e.response?.data?.detail || 'Failed'); }
    setAckLoading(false);
  };

  const handleHwTest = async (cmd) => {
    setHwTestLoading(true);
    setHwTestMsg('');
    try {
      const r = await (cmd === 'RESTORE' ? api.restoreAiHardware() : api.sendHardwareCommand(cmd));
      const st = r.data?.status || {};
      setHwSnap(st);
      setHwTestMsg(`${cmd} → ${r.data?.message || 'Done'} (Ack state: ${st.acknowledged_state || '—'})`);
    } catch (e) {
      setHwTestMsg(`${cmd} failed: ${e.response?.data?.detail || e.message}`);
    }
    setHwTestLoading(false);
  };

  const xai = wsData?.explainable_ai || {};
  const rawState = wsData?.driver_state || 'MONITORING_UNAVAILABLE';
  const avail = xai.monitoring_availability || (monitoring ? 'MONITORING ACTIVE' : 'CAMERA UNAVAILABLE');
  const isUnavailable = monitoring && ['CAMERA UNAVAILABLE', 'FACE NOT DETECTED', 'MODEL UNAVAILABLE'].includes(avail);
  const state = isUnavailable ? 'MONITORING_UNAVAILABLE' : rawState;
  const stateColor = STATE_COLORS[state] || '#78909c';
  const features = wsData?.features || {};
  const hw = wsData?.hardware_status || hwSnap?.hardware || statusSnap?.hardware || {};
  const hwSync = wsData?.hardware_sync || hwSnap || {};
  const health = wsData?.system_health || statusSnap?.system_health || {};
  const arduinoConnected = Boolean(wsData?.arduino_connected ?? hwSync.connected ?? statusSnap?.arduino_connected);
  const emailConfigured = health.email === 'CONFIGURED' || Boolean(statusSnap?.email_configured);
  const emailLabel = xai.email_display_status || health.email || (emailConfigured ? 'CONFIGURED' : 'EMAIL NOT CONFIGURED');
  const xaiFeatures = xai.current_features || features;
  const xaiWindow = xai.window_summary || {};
  const xaiMl = xai.ml_result || {};
  const xaiHistory = xai.prediction_history || [];
  const isWarmingUp = Boolean(monitoring && xaiMl.warming_up);
  const isAlertState = state === 'NEEDS_ATTENTION' || state === 'SEVERE_DROWSINESS';

  return (
    <div className="dashboard">
      {/* Expressive live status banner */}
      <div className={`status-hero ${isAlertState ? 'pulse-alert' : ''}`} style={{ borderColor: stateColor, background: `${stateColor}18` }}>
        <div className="status-hero-left">
          <span className="status-hero-dot" style={{ backgroundColor: stateColor, boxShadow: `0 0 14px ${stateColor}` }} />
          <div>
            <div className="status-hero-title" style={{ color: stateColor }}>{STATE_LABELS[state] || state}</div>
            <div className="status-hero-sub">{STATE_DESCRIPTIONS[state] || ''}</div>
          </div>
        </div>
        <div className="status-hero-right">
          {emergencyEmail && <span className="pill-info">📧 Alerts → {emergencyEmail}</span>}
          <span className={`pill-info ${arduinoConnected ? 'pill-ok' : 'pill-warn'}`}>
            🔌 Arduino: {health.arduino || (arduinoConnected ? 'CONNECTED' : 'DISCONNECTED')}
          </span>
          <span className={`pill-info ${emailConfigured ? 'pill-ok' : 'pill-warn'}`}>
            ✉️ Email: {emailLabel}
          </span>
          {monitoring && (
            <span className={`pill-info ${avail === 'MONITORING ACTIVE' ? 'pill-ok' : 'pill-warn'}`}>
              {avail}
            </span>
          )}
        </div>
      </div>

      {/* Controls bar — no personal driver data required */}
      <div className="controls-bar">
        <div className="email-input-wrap">
          <label htmlFor="emergency-email">Emergency Alert Email</label>
          <input
            id="emergency-email"
            type="email"
            className="driver-select email-field"
            placeholder="Enter email for risk alerts (optional)"
            value={emergencyEmail}
            onChange={e => handleEmailChange(e.target.value)}
            disabled={monitoring}
          />
        </div>
        {!monitoring ? (
          <button className="btn btn-start" onClick={handleStart} disabled={loading}>
            {loading ? 'Starting…' : '▶ Start Monitoring'}
          </button>
        ) : (
          <button className="btn btn-stop" onClick={handleStop} disabled={loading}>
            {loading ? 'Stopping…' : '⏹ Stop Monitoring'}
          </button>
        )}
        {state === 'NEEDS_ATTENTION' && !wsData?.acknowledged && (
          <button className="btn btn-awake" style={{ marginTop: 0 }} onClick={handleAck} disabled={ackLoading}>
            {ackLoading ? 'Sending…' : "✋ I'm Awake — Silence Alarm"}
          </button>
        )}
        {error && <span className="error-msg">{error}</span>}
      </div>

      <div className="dashboard-grid">
        {/* LEFT: Webcam */}
        <div className="panel webcam-panel">
          <h3>Live Cockpit Feed</h3>
          <div className="webcam-container">
            {wsData?.frame ? (
              <img src={`data:image/jpeg;base64,${wsData.frame}`} alt="Webcam" className="webcam-feed" />
            ) : (
              <div className="webcam-placeholder">
                <span>📷</span>
                <p>{monitoring ? 'Waiting for camera frames…' : 'CAMERA INACTIVE — Click Start Monitoring'}</p>
              </div>
            )}
          </div>
          {monitoring && <div className="fps-badge">FPS: {wsData?.fps || 0}</div>}
        </div>

        {/* CENTER: State indicator */}
        <div className="panel state-panel">
          <h3>Driver State</h3>
          <div className={`state-badge ${isAlertState ? 'pulse-alert' : ''}`} style={{ backgroundColor: stateColor, boxShadow: `0 0 30px ${stateColor}66` }}>
            <span className="state-icon">{state === 'SAFE' ? '🛡️' : state === 'NEEDS_ATTENTION' ? '⚠️' : state === 'SEVERE_DROWSINESS' ? '🚨' : '🎥'}</span>
            <span className="state-text">{STATE_LABELS[state] || state}</span>
          </div>
          {wsData?.confidence != null && (
            <div className="confidence-wrap">
              <div className="confidence">Model Confidence: <strong>{(wsData.confidence * 100).toFixed(1)}%</strong></div>
              <div className="metric-bar-bg">
                <div className="metric-bar safe" style={{ width: `${Math.min(wsData.confidence * 100, 100)}%`, backgroundColor: stateColor }} />
              </div>
            </div>
          )}
          <div className="state-hw-summary">
            <span className={`hw-chip ${hw.motor === 'ON' ? 'chip-on' : 'chip-off'}`}>⚙️ Motor: {hw.motor || 'OFF'}</span>
            <span className={`hw-chip ${hw.buzzer === 'ON' ? 'chip-alert' : 'chip-off'}`}>🔊 Buzzer: {hw.buzzer || 'OFF'}</span>
          </div>

          {state === 'NEEDS_ATTENTION' && !wsData?.acknowledged && (
            <button className="btn btn-awake" onClick={handleAck} disabled={ackLoading}>
              {ackLoading ? 'Sending…' : "✋ I'm Awake"}
            </button>
          )}
        </div>

        {/* RIGHT: Metrics */}
        <div className="panel metrics-panel">
          <h3>AI Metrics</h3>
          <MetricRow label="EAR" value={features.avg_ear} threshold={0.25} invert />
          <MetricRow label="MAR" value={features.mar} threshold={0.6} />
          <MetricRow label="PERCLOS" value={features.perclos} threshold={0.4} />
          <div className="metric-group">
            <h4>Head Pose</h4>
            <MetricSmall label="Pitch" value={features.head_pitch} suffix="°" />
            <MetricSmall label="Yaw" value={features.head_yaw} suffix="°" />
            <MetricSmall label="Roll" value={features.head_roll} suffix="°" />
          </div>
          <div className="metric-group">
            <h4>Indicators</h4>
            <div className="indicator-row">
              <span className={`indicator ${features.blink_rate > 0 ? 'active' : ''}`}>👁 Blink</span>
              <span className={`indicator ${features.yawn_indicator > 0.5 ? 'active' : ''}`}>🥱 Yawn</span>
            </div>
          </div>
        </div>
      </div>

      {/* Bottom panels */}
      <div className="dashboard-bottom">
        {/* System Health */}
        <div className="panel health-panel">
          <h3>System Health</h3>
          <HealthItem label="Webcam" status={health.webcam || (monitoring ? 'RUNNING' : 'INACTIVE')} />
          <HealthItem label="AI Model" status={health.ai_model || 'UNKNOWN'} />
          <HealthItem label="Backend" status={health.backend || 'RUNNING'} />
          <HealthItem label="Database" status={health.database || 'CONNECTED'} />
          <HealthItem label="Arduino" status={health.arduino || 'DISCONNECTED'} />
          <HealthItem label="Email" status={emailConfigured ? 'CONFIGURED' : (health.email || 'NOT_CONFIGURED')} />
        </div>

        {/* Hardware Status & Test Panel */}
        <div className="panel hardware-panel">
          <h3>Hardware Status</h3>
          <div className="xai-badges">
            <span className={`pill-info ${hwSync.connected ? 'pill-ok' : 'pill-warn'}`}>
              Arduino: {hwSync.status || (arduinoConnected ? 'CONNECTED' : 'DISCONNECTED')}
            </span>
            <span className={`pill-info ${hwSync.sync_status === 'SYNCHRONIZED' ? 'pill-ok' : 'pill-warn'}`}>
              Sync: {hwSync.sync_status || (hwSync.connected ? 'OUT OF SYNC' : 'HARDWARE UNAVAILABLE')}
            </span>
            {hwSync.manual_override && <span className="pill-info pill-warn">MANUAL TEST OVERRIDE</span>}
          </div>
          <HardwareItem label="Motor (Commanded)" status={hw.motor || 'OFF'} />
          <HardwareItem label="Relay (Commanded)" status={hw.relay || 'OFF'} />
          <HardwareItem label="Green LED (Commanded)" status={hw.green_led || 'OFF'} />
          <HardwareItem label="Red LED (Commanded)" status={hw.red_led || 'OFF'} />
          <HardwareItem label="Buzzer (Commanded)" status={hw.buzzer || 'OFF'} />
          <div className="xai-kv-grid">
            <span>AI Effective State</span><strong>{hwSync.ui_effective_state || state}</strong>
            <span>Requested HW State</span><strong>{hwSync.requested_state || '—'}</strong>
            <span>Acknowledged HW State</span><strong>{hwSync.acknowledged_state || '—'}</strong>
            <span>Latest Prediction</span><strong>{wsData?.timestamp ? new Date(wsData.timestamp).toLocaleTimeString() : '—'}</strong>
            <span>Last Command</span><strong>{hwSync.last_command || '—'} {hwSync.last_command_timestamp ? `(${new Date(hwSync.last_command_timestamp).toLocaleTimeString()})` : ''}</strong>
            <span>Last ACK</span><strong>{hwSync.last_ack || wsData?.arduino_last_ack || '—'} {hwSync.last_ack_timestamp ? `(${new Date(hwSync.last_ack_timestamp).toLocaleTimeString()})` : ''}</strong>
          </div>
          {hwSync.last_error && <div className="error-msg">Serial Error: {hwSync.last_error}</div>}
          <div className="hw-btn-row">
            <button className="btn-sm" disabled={hwTestLoading} onClick={() => handleHwTest('SET_STATE:SAFE')}>Test SAFE</button>
            <button className="btn-sm" disabled={hwTestLoading} onClick={() => handleHwTest('SET_STATE:ATTENTION')}>Test ATTENTION</button>
            <button className="btn-sm btn-danger" disabled={hwTestLoading} onClick={() => handleHwTest('SET_STATE:CRITICAL')}>Test CRITICAL</button>
            <button className="btn-sm" disabled={hwTestLoading} onClick={() => handleHwTest('PING')}>Test PING</button>
            {hwSync.manual_override && (
              <button className="btn-sm btn-primary" disabled={hwTestLoading} onClick={() => handleHwTest('RESTORE')}>Restore AI Control</button>
            )}
          </div>
          {hwTestMsg && <div className="hw-ack">{hwTestMsg}</div>}
          <div className="hw-ack">Manual tests temporarily override AI hardware state without affecting ML, incidents, or emails. Physical operation is unverified (ACK confirms serial reception only).</div>
        </div>
      </div>

      {/* AI DECISION EXPLANATION SECTION */}
      <section className="panel xai-section">
        <div className="xai-header">
          <h3>AI Decision Explanation</h3>
          <div className="xai-badges">
            <span className="pill-info">Raw ML: <strong>{xaiMl.raw_prediction || '—'}</strong></span>
            <span className="pill-info">Effective State: <strong>{isWarmingUp ? 'WARMING UP' : (xaiMl.effective_state || state)}</strong></span>
            <span className={`pill-info ${xaiWindow.confirmed ? 'pill-ok' : 'pill-warn'}`}>
              {xaiWindow.warming_up
                ? `WARMING UP (${xaiWindow.valid_observations || 0}/${xaiWindow.min_warmup_observations || 10})`
                : xaiWindow.brief_head_suppressed
                  ? 'Brief Head Movement Suppressed'
                  : xaiWindow.confirmed
                    ? 'Temporally Confirmed'
                    : 'Observing'}
            </span>
          </div>
        </div>

        {/* D. Human-Readable Explanation */}
        <div className="xai-explanation-box">
          <strong>Decision Rationale:</strong>{' '}
          {xai.explanation || 'Start monitoring to observe real-time facial features, temporal behaviour, and model classification rationale.'}
        </div>

        <div className="xai-grid">
          {/* A. Current Feature Values */}
          <div className="xai-card">
            <h4>A. Current Feature Values</h4>
            <div className="xai-kv-grid">
              <span>EAR</span><strong>{xaiFeatures.avg_ear != null ? Number(xaiFeatures.avg_ear).toFixed(3) : '—'}</strong>
              <span>MAR</span><strong>{xaiFeatures.mar != null ? Number(xaiFeatures.mar).toFixed(3) : '—'}</strong>
              <span>PERCLOS</span><strong>{xaiFeatures.perclos != null ? Number(xaiFeatures.perclos).toFixed(3) : '—'}</strong>
              <span>Blink Freq</span><strong>{xaiFeatures.blink_frequency_per_min != null ? `${xaiFeatures.blink_frequency_per_min}/min` : '—'}</strong>
              <span>Avg Blink Dur</span><strong>{xaiFeatures.avg_blink_duration_s != null ? `${Number(xaiFeatures.avg_blink_duration_s).toFixed(2)}s (${xaiFeatures.avg_blink_duration_frames ?? 0}f)` : '—'}</strong>
              <span>Yawn Freq</span><strong>{xaiFeatures.yawn_frequency_per_min != null ? `${xaiFeatures.yawn_frequency_per_min}/min` : '—'}</strong>
              <span>Head Pitch</span><strong>{xaiFeatures.head_pitch != null ? `${Number(xaiFeatures.head_pitch).toFixed(1)}°` : '—'}</strong>
              <span>Head Yaw</span><strong>{xaiFeatures.head_yaw != null ? `${Number(xaiFeatures.head_yaw).toFixed(1)}°` : '—'}</strong>
              <span>Head Roll</span><strong>{xaiFeatures.head_roll != null ? `${Number(xaiFeatures.head_roll).toFixed(1)}°` : '—'}</strong>
            </div>
          </div>

          {/* B. Recent Behaviour Analysis */}
          <div className="xai-card">
            <h4>B. Recent Behaviour Analysis</h4>
            <div className="xai-kv-grid">
              <span>Observation Window</span><strong>{xaiWindow.observation_duration_s != null ? `${xaiWindow.observation_duration_s}s / ${xaiWindow.target_window_s ?? 12}s` : '—'}</strong>
              <span>Coverage</span><strong>{xaiWindow.observation_coverage_pct != null ? `${xaiWindow.observation_coverage_pct}%` : '—'}</strong>
              <span>Valid Observations</span><strong>{xaiWindow.valid_observations ?? 0}</strong>
              <span>Window Avg EAR</span><strong>{xaiWindow.avg_ear != null ? Number(xaiWindow.avg_ear).toFixed(3) : '—'}</strong>
              <span>Window PERCLOS</span><strong>{xaiWindow.perclos != null ? Number(xaiWindow.perclos).toFixed(3) : '—'}</strong>
              <span>Blink Freq</span><strong>{xaiWindow.blink_frequency_per_min != null ? `${xaiWindow.blink_frequency_per_min}/min` : '—'}</strong>
              <span>Yawn Freq</span><strong>{xaiWindow.yawn_frequency_per_min != null ? `${xaiWindow.yawn_frequency_per_min}/min` : '—'}</strong>
              <span>Face Availability</span><strong>{wsData ? (wsData.face_detected ? 'Face Detected' : 'No Face') : '—'}</strong>
              <span>Head Pattern</span><strong>{xaiWindow.head_movement_pattern || '—'}</strong>
              <span>Trend</span><strong>{xaiWindow.trend || 'Stable'}</strong>
            </div>
          </div>

          {/* C. ML Classification Result */}
          <div className="xai-card">
            <h4>C. ML Classification Result</h4>
            <div className="xai-kv-grid">
              <span>Predicted Class</span><strong>{xaiMl.raw_prediction || '—'}</strong>
              <span>Model Confidence</span><strong>{xaiMl.raw_confidence != null ? `${(xaiMl.raw_confidence * 100).toFixed(1)}%` : '—'}</strong>
              <span>Previous Prediction</span><strong>{xaiMl.previous_prediction || '—'}</strong>
              <span>Effective State</span><strong>{xaiMl.effective_state || state}</strong>
              <span>Temporal Status</span><strong>{xaiWindow.warming_up ? 'WARMING UP' : (xaiWindow.confirmed ? 'Confirmed' : 'Pending')}</strong>
            </div>
            {xaiMl.probabilities && Object.keys(xaiMl.probabilities).length > 0 && (
              <div className="xai-probs">
                {Object.entries(xaiMl.probabilities).map(([cls, prob]) => (
                  <div key={cls} className="xai-prob-row">
                    <span>{cls}</span>
                    <div className="metric-bar-bg">
                      <div className="metric-bar safe" style={{ width: `${Math.min(prob * 100, 100)}%` }} />
                    </div>
                    <span>{(prob * 100).toFixed(1)}%</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* D2. Hardware Evaluation & Sync */}
          <div className="xai-card">
            <h4>Hardware Evaluation & Sync</h4>
            <div className="xai-kv-grid">
              <span>Serial Status</span><strong>{hwSync.connected ? 'CONNECTED' : 'HARDWARE DISCONNECTED'}</strong>
              <span>Sync Status</span><strong>{!hwSync.connected ? 'HARDWARE DISCONNECTED' : (hwSync.synchronized ? 'SYNCHRONIZED' : 'HARDWARE NOT SYNCHRONIZED')}</strong>
              <span>Command Sent</span><strong>{hwSync.last_command || '—'}</strong>
              <span>Acknowledged</span><strong>{hwSync.last_ack || '—'}</strong>
              <span>Relay / Motor</span><strong>{hw.motor || 'OFF'}</strong>
              <span>Green LED</span><strong>{hw.green_led || 'OFF'}</strong>
              <span>Red LED</span><strong>{hw.red_led || 'OFF'}</strong>
              <span>Buzzer</span><strong>{hw.buzzer || 'OFF'}</strong>
            </div>
          </div>
        </div>

        {/* E. Prediction History */}
        <div className="xai-history">
          <h4>E. Prediction History</h4>
          {xaiHistory.length === 0 ? (
            <p className="empty-inline">No predictions recorded in current session yet.</p>
          ) : (
            <table className="data-table">
              <thead>
                <tr><th>Timestamp</th><th>ML Prediction</th><th>Effective State</th><th>Model Confidence</th></tr>
              </thead>
              <tbody>
                {xaiHistory.map((item, idx) => {
                  const d = new Date(item.timestamp);
                  const tsLabel = Number.isNaN(d.getTime())
                    ? item.timestamp
                    : `${d.toLocaleTimeString()}.${String(d.getMilliseconds()).padStart(3, '0')}`;
                  return (
                  <tr key={idx}>
                    <td className="mono-cell">{tsLabel}</td>
                    <td>{item.ml_prediction}</td>
                    <td><span className="badge" style={{ backgroundColor: STATE_COLORS[item.effective_state] || '#78909c' }}>{item.effective_state}</span></td>
                    <td>{item.confidence != null ? `${(item.confidence * 100).toFixed(1)}%` : '—'}</td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </section>
    </div>
  );
}

/* ================================================================
   METRIC COMPONENTS
   ================================================================ */
function MetricRow({ label, value, threshold, invert, suffix = '' }) {
  const v = value != null ? parseFloat(value) : null;
  const pct = v != null ? Math.min(Math.max(v * 100 / (threshold * 2), 0), 100) : 0;
  const danger = v != null && (invert ? v < threshold : v > threshold);
  return (
    <div className="metric-row">
      <span className="metric-label">{label}</span>
      <div className="metric-bar-bg">
        <div className={`metric-bar ${danger ? 'danger' : 'safe'}`} style={{ width: `${pct}%` }} />
      </div>
      <span className={`metric-value ${danger ? 'text-danger' : ''}`}>
        {v != null ? v.toFixed(3) : '—'}{suffix}
      </span>
    </div>
  );
}

function MetricSmall({ label, value, suffix = '' }) {
  const v = value != null ? parseFloat(value) : null;
  return (
    <div className="metric-small">
      <span>{label}:</span> <strong>{v != null ? v.toFixed(1) : '—'}{suffix}</strong>
    </div>
  );
}

function HealthItem({ label, status }) {
  const ok = ['RUNNING', 'CONNECTED', 'MODEL_LOADED', 'CONFIGURED'].includes(status);
  return (
    <div className="health-item">
      <span className={`health-dot ${ok ? 'green' : 'red'}`} />
      <span className="health-label">{label}</span>
      <span className={`health-status ${ok ? '' : 'warn'}`}>{status}</span>
    </div>
  );
}

function HardwareItem({ label, status }) {
  const on = ['ON', 'BLINKING'].includes(status);
  return (
    <div className="hw-item">
      <span className={`hw-dot ${on ? 'green' : status === 'BLINKING' ? 'blink' : 'off'}`} />
      <span>{label}</span>
      <span className="hw-status">{status}</span>
    </div>
  );
}

/* ================================================================
   MONITORING LOGS
   ================================================================ */
function MonitoringLogs() {
  const [logs, setLogs] = useState([]);
  const [filter, setFilter] = useState({ start_date: '', end_date: '', state: '', incident_only: false, limit: 50, offset: 0 });
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = { limit: filter.limit, offset: filter.offset };
      if (filter.start_date) params.start_date = filter.start_date;
      if (filter.end_date) params.end_date = filter.end_date;
      if (filter.state) params.state = filter.state;
      if (filter.incident_only) params.incident_only = true;
      const r = await api.getMonitoringLogs(params);
      setLogs(r.data || []);
    } catch {
      setLogs([]);
    }
    setLoading(false);
  }, [filter]);

  useEffect(() => { load(); }, [load]);

  const exportUrl = api.getMonitoringLogsExportUrl({
    start_date: filter.start_date,
    end_date: filter.end_date,
    state: filter.state,
    incident_only: filter.incident_only,
  });

  return (
    <div className="management-page">
      <h2>Monitoring Logs</h2>
      <div className="filter-bar">
        <input type="date" value={filter.start_date} onChange={e => setFilter({...filter, start_date: e.target.value, offset: 0})} title="Start date" />
        <input type="date" value={filter.end_date} onChange={e => setFilter({...filter, end_date: e.target.value, offset: 0})} title="End date" />
        <select value={filter.state} onChange={e => setFilter({...filter, state: e.target.value, offset: 0})}>
          <option value="">All States</option>
          <option value="SAFE">SAFE</option>
          <option value="NEEDS_ATTENTION">NEEDS_ATTENTION</option>
          <option value="SEVERE_DROWSINESS">SEVERE_DROWSINESS</option>
          <option value="MONITORING_UNAVAILABLE">MONITORING_UNAVAILABLE</option>
        </select>
        <label className="checkbox-inline">
          <input type="checkbox" checked={filter.incident_only} onChange={e => setFilter({...filter, incident_only: e.target.checked, offset: 0})} />
          Incidents Only
        </label>
        <select value={filter.limit} onChange={e => setFilter({...filter, limit: Number(e.target.value), offset: 0})}>
          <option value={25}>25 rows</option>
          <option value={50}>50 rows</option>
          <option value={100}>100 rows</option>
        </select>
        <button className="btn btn-secondary" onClick={load} disabled={loading}>{loading ? 'Loading…' : 'Refresh'}</button>
        <a className="btn btn-primary" href={exportUrl} download="monitoring_logs.csv">⬇ Export CSV</a>
      </div>

      <table className="data-table">
        <thead>
          <tr>
            <th>Date & Time</th><th>Driver State</th><th>ML Prediction</th><th>Conf.</th>
            <th>Features (EAR / MAR / PERCLOS / Pose)</th><th>Hardware</th><th>Incident / Email</th>
          </tr>
        </thead>
        <tbody>
          {logs.length === 0 ? (
            <tr><td colSpan="7" className="empty">No monitoring logs recorded for the selected filters.</td></tr>
          ) : logs.map(l => (
            <tr key={l.id}>
              <td>{l.timestamp ? new Date(l.timestamp).toLocaleString() : '—'}</td>
              <td><span className="badge" style={{backgroundColor: STATE_COLORS[l.effective_state] || '#78909c'}}>{l.effective_state}</span></td>
              <td>{l.ml_prediction}</td>
              <td>{l.confidence != null ? `${(l.confidence * 100).toFixed(1)}%` : '—'}</td>
              <td className="mono-cell">
                EAR {l.ear?.toFixed(2) ?? '—'} · MAR {l.mar?.toFixed(2) ?? '—'} · PER {l.perclos?.toFixed(2) ?? '—'} · P/Y {l.head_pitch?.toFixed(0) ?? '—'}/{l.head_yaw?.toFixed(0) ?? '—'}°
              </td>
              <td>{l.arduino_command || '—'} {l.arduino_ack ? `(${l.arduino_ack})` : ''}</td>
              <td>{l.incident_id ? `#${l.incident_id}` : '—'} · {l.email_status || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="pagination-bar">
        <button className="btn btn-secondary" disabled={filter.offset === 0} onClick={() => setFilter({...filter, offset: Math.max(0, filter.offset - filter.limit)})}>← Previous</button>
        <span>Showing {filter.offset + 1} – {filter.offset + logs.length}</span>
        <button className="btn btn-secondary" disabled={logs.length < filter.limit} onClick={() => setFilter({...filter, offset: filter.offset + filter.limit})}>Next →</button>
      </div>
    </div>
  );
}

/* ================================================================
   AI EXPLAINABILITY & SIMULATION (TAB A: MANUAL, TAB B: LIVE)
   ================================================================ */
const MANUAL_PRESETS = {
  'Normal Driving Behaviour': { avg_ear: 0.32, mar: 0.24, perclos: 0.02, blink_rate: 3, eye_closure_duration: 0, head_pitch: 0, head_yaw: 0, head_roll: 0, temporal_variation: 0.015 },
  'Frequent Eye Closure': { avg_ear: 0.22, mar: 0.28, perclos: 0.42, blink_rate: 12, eye_closure_duration: 4, head_pitch: 4, head_yaw: 2, head_roll: 1, temporal_variation: 0.05 },
  'Prolonged Eye Closure': { avg_ear: 0.14, mar: 0.30, perclos: 0.85, blink_rate: 2, eye_closure_duration: 24, head_pitch: 10, head_yaw: 0, head_roll: 3, temporal_variation: 0.02 },
  'Repeated Yawning': { avg_ear: 0.28, mar: 0.78, perclos: 0.15, blink_rate: 5, eye_closure_duration: 1, head_pitch: 3, head_yaw: -2, head_roll: 0, temporal_variation: 0.03 },
  'Head Nodding': { avg_ear: 0.24, mar: 0.32, perclos: 0.35, blink_rate: 6, eye_closure_duration: 5, head_pitch: 24, head_yaw: 4, head_roll: 8, temporal_variation: 0.06 },
  'Combined Drowsiness Indicators': { avg_ear: 0.16, mar: 0.75, perclos: 0.78, blink_rate: 10, eye_closure_duration: 18, head_pitch: 20, head_yaw: 5, head_roll: 6, temporal_variation: 0.07 },
};

const MANUAL_FIELDS = [
  { key: 'avg_ear', label: 'Eye Aspect Ratio (EAR)', min: 0.05, max: 0.50, step: 0.01, unit: '' },
  { key: 'mar', label: 'Mouth Aspect Ratio (MAR)', min: 0.10, max: 1.20, step: 0.01, unit: '' },
  { key: 'perclos', label: 'PERCLOS (Closed Eye Ratio)', min: 0.0, max: 1.0, step: 0.01, unit: '' },
  { key: 'blink_rate', label: 'Blink Count (Window)', min: 0, max: 40, step: 1, unit: 'blinks' },
  { key: 'eye_closure_duration', label: 'Eye Closure Duration', min: 0, max: 120, step: 1, unit: 'frames' },
  { key: 'head_pitch', label: 'Head Pitch', min: -45, max: 45, step: 1, unit: '°' },
  { key: 'head_yaw', label: 'Head Yaw', min: -45, max: 45, step: 1, unit: '°' },
  { key: 'head_roll', label: 'Head Roll', min: -45, max: 45, step: 1, unit: '°' },
  { key: 'temporal_variation', label: 'EAR Temporal Variation', min: 0.0, max: 0.25, step: 0.005, unit: '' },
];

function AIExplainabilitySimulation() {
  const [subTab, setSubTab] = useState('manual');
  const [inputs, setInputs] = useState({ ...MANUAL_PRESETS['Normal Driving Behaviour'] });
  const [manualResult, setManualResult] = useState(null);
  const [manualErr, setManualErr] = useState('');
  const [manualLoading, setManualLoading] = useState(false);

  const [liveData, setLiveData] = useState(null);
  const [liveHistory, setLiveHistory] = useState([]);
  const [showTechDetails, setShowTechDetails] = useState(false);

  useEffect(() => {
    if (subTab !== 'live') return;
    api.getLiveAiExplanation().then(r => setLiveData(r.data)).catch(() => {});
    api.getLiveAiExplanationHistory().then(r => setLiveHistory(r.data?.history || [])).catch(() => {});
    const ws = createWSConnection(
      (data) => {
        if (data.type === 'monitoring_update' && data.explainable_ai) {
          setLiveData({
            monitoring: true,
            monitoring_availability: data.explainable_ai.monitoring_availability,
            raw_prediction: data.explainable_ai.ml_result?.raw_prediction,
            raw_confidence: data.explainable_ai.ml_result?.raw_confidence,
            probabilities: data.explainable_ai.ml_result?.probabilities,
            effective_state: data.driver_state,
            confirmed: data.explainable_ai.ml_result?.confirmed,
            window_summary: data.explainable_ai.window_summary,
            behavioural_explanation: data.explainable_ai.behavioural_explanation,
            features: data.features,
          });
          setLiveHistory(data.explainable_ai.explanation_history || []);
        }
      },
      () => {},
      () => {}
    );
    return () => { if (ws) ws.close(); };
  }, [subTab]);

  const handleManualChange = (key, rawVal) => {
    setInputs(prev => ({ ...prev, [key]: rawVal === '' ? '' : Number(rawVal) }));
  };

  const handleRunPrediction = async () => {
    setManualErr('');
    for (const f of MANUAL_FIELDS) {
      const val = inputs[f.key];
      if (val === '' || val === null || val === undefined || Number.isNaN(Number(val))) {
        setManualErr(`Invalid or missing value for ${f.label}`);
        return;
      }
      if (Number(val) < f.min || Number(val) > f.max) {
        setManualErr(`${f.label} must be between ${f.min} and ${f.max}`);
        return;
      }
    }
    setManualLoading(true);
    try {
      const r = await api.manualAiPredict(inputs);
      setManualResult(r.data);
    } catch (e) {
      setManualErr(e.response?.data?.detail || 'Prediction failed');
      setManualResult(null);
    }
    setManualLoading(false);
  };

  const beh = liveData?.behavioural_explanation || {};
  const cats = beh.categories || {};

  return (
    <div className="management-page">
      <div className="xai-header">
        <h2>AI Explainability & Simulation</h2>
        <div className="xai-badges">
          <button className={`nav-btn ${subTab === 'manual' ? 'active' : ''}`} onClick={() => setSubTab('manual')}>
            🧪 Manual AI Testing
          </button>
          <button className={`nav-btn ${subTab === 'live' ? 'active' : ''}`} onClick={() => setSubTab('live')}>
            🔍 Live AI Explanation
          </button>
        </div>
      </div>

      {subTab === 'manual' ? (
        <div className="xai-manual-wrap">
          <div className="demo-banner">
            SIMULATION / MANUAL TESTING — Uses the actual trained Random Forest model. Completely isolated from live monitoring, Arduino hardware, emails, and real logs.
          </div>

          <div className="preset-bar">
            <span className="preset-label">Presets:</span>
            {Object.keys(MANUAL_PRESETS).map(name => (
              <button key={name} className="btn-sm" onClick={() => { setInputs({ ...MANUAL_PRESETS[name] }); setManualErr(''); }}>
                {name}
              </button>
            ))}
          </div>

          <div className="manual-grid">
            <div className="panel">
              <h3>Feature Inputs (Trained Model Schema)</h3>
              <div className="manual-inputs-list">
                {MANUAL_FIELDS.map(f => (
                  <div key={f.key} className="manual-field-row">
                    <div className="manual-field-top">
                      <label>{f.label}</label>
                      <span className="mono-cell">{inputs[f.key]} {f.unit}</span>
                    </div>
                    <div className="manual-field-controls">
                      <input
                        type="range"
                        min={f.min}
                        max={f.max}
                        step={f.step}
                        value={inputs[f.key] === '' ? f.min : inputs[f.key]}
                        onChange={e => handleManualChange(f.key, e.target.value)}
                      />
                      <input
                        type="number"
                        className="manual-num-input"
                        min={f.min}
                        max={f.max}
                        step={f.step}
                        value={inputs[f.key]}
                        onChange={e => handleManualChange(f.key, e.target.value)}
                      />
                    </div>
                  </div>
                ))}
              </div>
              {manualErr && <div className="error-msg">{manualErr}</div>}
              <button className="btn btn-primary" onClick={handleRunPrediction} disabled={manualLoading}>
                {manualLoading ? 'Running Model…' : '▶ RUN AI PREDICTION'}
              </button>
            </div>

            <div className="panel">
              <h3>Simulation Result</h3>
              {!manualResult ? (
                <p className="empty-inline">Adjust inputs or choose a preset, then click RUN AI PREDICTION to evaluate the trained Random Forest model.</p>
              ) : (
                <div className="manual-result-box">
                  <div className="pill-info pill-warn">SIMULATED INPUTS — NOT LIVE WEBCAM DATA</div>
                  <div className="state-badge" style={{ backgroundColor: STATE_COLORS[manualResult.predicted_class] || '#78909c' }}>
                    <span className="state-text">{STATE_LABELS[manualResult.predicted_class] || manualResult.predicted_class}</span>
                  </div>
                  <div className="confidence">Model Confidence: <strong>{(manualResult.confidence * 100).toFixed(1)}%</strong></div>
                  <div className="xai-probs">
                    {Object.entries(manualResult.probabilities || {}).map(([cls, p]) => (
                      <div key={cls} className="xai-prob-row">
                        <span>{cls}</span>
                        <div className="metric-bar-bg"><div className="metric-bar safe" style={{ width: `${(p * 100).toFixed(1)}%` }} /></div>
                        <span>{(p * 100).toFixed(1)}%</span>
                      </div>
                    ))}
                  </div>
                  <div className="xai-explanation-box">{manualResult.explanation}</div>
                  {manualResult.contributions && (
                    <div className="xai-kv-grid">
                      <span>Eye Behaviour Influence</span><strong>{manualResult.contributions.eye?.strength} ({manualResult.contributions.eye?.direction})</strong>
                      <span>Yawning Influence</span><strong>{manualResult.contributions.yawning?.strength} ({manualResult.contributions.yawning?.direction})</strong>
                      <span>Head Movement Influence</span><strong>{manualResult.contributions.head_movement?.strength} ({manualResult.contributions.head_movement?.direction})</strong>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="xai-manual-wrap">
          <div className="status-hero" style={{ borderColor: STATE_COLORS[liveData?.effective_state] || '#78909c' }}>
            <div className="status-hero-left">
              <div>
                <div className="status-hero-title">Final Classification: {STATE_LABELS[liveData?.effective_state] || liveData?.effective_state || 'MONITORING INACTIVE'}</div>
                <div className="status-hero-sub">
                  Raw ML Prediction: <strong>{liveData?.raw_prediction || '—'}</strong> · Status: <strong>{liveData?.monitoring_availability || 'MONITORING INACTIVE'}</strong> · Temporal Confirmed: <strong>{liveData?.confirmed ? 'Yes' : 'No'}</strong>
                </div>
              </div>
            </div>
          </div>

          <div className="xai-explanation-box">
            <strong>Why was this classification produced?</strong>{' '}
            {beh.natural_language || 'Start live webcam monitoring on the Dashboard to observe real-time behavioural explanations.'}
          </div>

          <div className="xai-grid">
            {['eye', 'yawning', 'head_movement', 'temporal'].map(k => {
              const cat = cats[k] || { title: k, summary: 'No observations yet.', contribution: 'Unavailable', direction: 'neutral' };
              return (
                <div key={k} className="xai-card">
                  <h4>{cat.title}</h4>
                  <p className="email-attempt-note">{cat.summary}</p>
                  <div className="xai-badges">
                    <span className="pill-info">Influence: <strong>{cat.contribution}</strong></span>
                    <span className="pill-info">{cat.direction}</span>
                  </div>
                </div>
              );
            })}
          </div>

          <div>
            <button className="btn btn-secondary" onClick={() => setShowTechDetails(v => !v)}>
              {showTechDetails ? 'Hide Technical Metrics' : 'Show Technical Details (Raw Metrics)'}
            </button>
            {showTechDetails && liveData?.features && (
              <div className="panel" style={{ marginTop: 10 }}>
                <div className="xai-kv-grid">
                  <span>EAR</span><strong>{liveData.features.avg_ear?.toFixed(3) ?? '—'}</strong>
                  <span>MAR</span><strong>{liveData.features.mar?.toFixed(3) ?? '—'}</strong>
                  <span>PERCLOS</span><strong>{liveData.features.perclos?.toFixed(3) ?? '—'}</strong>
                  <span>Head Pitch / Yaw / Roll</span><strong>{liveData.features.head_pitch?.toFixed(1) ?? '—'}° / {liveData.features.head_yaw?.toFixed(1) ?? '—'}° / {liveData.features.head_roll?.toFixed(1) ?? '—'}°</strong>
                </div>
              </div>
            )}
          </div>

          <div className="panel">
            <h3>Explanation History</h3>
            {liveHistory.length === 0 ? (
              <p className="empty-inline">No live explanation history recorded yet.</p>
            ) : (
              <table className="data-table">
                <thead><tr><th>Timestamp</th><th>Raw ML</th><th>Final Effective State</th><th>Explanation</th></tr></thead>
                <tbody>
                  {liveHistory.map((h, idx) => (
                    <tr key={idx}>
                      <td className="mono-cell">{new Date(h.timestamp).toLocaleTimeString()}</td>
                      <td>{h.raw_prediction}</td>
                      <td><span className="badge" style={{ backgroundColor: STATE_COLORS[h.effective_state] || '#78909c' }}>{h.effective_state}</span></td>
                      <td>{h.explanation}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/* ================================================================
   INCIDENT HISTORY
   ================================================================ */
function IncidentHistory() {
  const [incidents, setIncidents] = useState([]);
  const [filter, setFilter] = useState({ driver_id: '', state: '', limit: 50 });
  const [expanded, setExpanded] = useState(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (filter.driver_id) params.driver_id = filter.driver_id;
      if (filter.state) params.state = filter.state;
      params.limit = filter.limit;
      const r = await api.getIncidents(params);
      setIncidents(r.data);
    } catch { }
    setLoading(false);
  }, [filter]);

  useEffect(() => { load(); }, [load]);

  return (
    <div className="management-page">
      <h2>Incident History</h2>
      <div className="filter-bar">
        <select value={filter.state} onChange={e => setFilter({...filter, state: e.target.value})}>
          <option value="">All States</option>
          <option value="NEEDS_ATTENTION">Needs Attention</option>
          <option value="SEVERE_DROWSINESS">Severe Drowsiness</option>
        </select>
        <button className="btn btn-secondary" onClick={load} disabled={loading}>
          {loading ? 'Loading…' : 'Refresh'}
        </button>
      </div>
      <table className="data-table">
        <thead>
          <tr><th>ID</th><th>Start Time</th><th>Highest State</th><th>Status</th><th>Duration</th><th>HW Cmd</th><th>Email</th><th></th></tr>
        </thead>
        <tbody>
          {incidents.length === 0 ? (
            <tr><td colSpan="8" className="empty">No incidents recorded</td></tr>
          ) : incidents.map(i => (
            <React.Fragment key={i.id}>
              <tr className={`incident-row ${expanded === i.id ? 'expanded' : ''}`} onClick={() => setExpanded(expanded === i.id ? null : i.id)}>
                <td>{i.id}</td>
                <td>{new Date(i.timestamp).toLocaleString()}</td>
                <td><span className="badge" style={{backgroundColor: STATE_COLORS[i.highest_state || i.predicted_state] || '#78909c'}}>{i.highest_state || i.predicted_state}</span></td>
                <td><span className={`badge ${i.status === 'RECOVERED' ? 'badge-green' : 'badge-red'}`}>{i.status || 'ACTIVE'}</span></td>
                <td>{i.duration_seconds != null ? `${i.duration_seconds.toFixed(1)}s` : 'Ongoing'}</td>
                <td>{i.hardware_command_sent || '—'}</td>
                <td>{i.email_sent ? '✅' : i.email_status || '—'}</td>
                <td>{expanded === i.id ? '▲' : '▼'}</td>
              </tr>
              {expanded === i.id && (
                <tr className="incident-detail"><td colSpan="8">
                  <div className="detail-grid">
                    <span>Initial: {i.initial_state || i.predicted_state}</span>
                    <span>Recovered: {i.recovery_timestamp ? new Date(i.recovery_timestamp).toLocaleString() : '—'}</span>
                    <span>EAR: {i.ear_value?.toFixed(3) || '—'}</span>
                    <span>MAR: {i.mar_value?.toFixed(3) || '—'}</span>
                    <span>PERCLOS: {i.perclos_value?.toFixed(3) || '—'}</span>
                    {i.acknowledged_at && <span>Ack at: {new Date(i.acknowledged_at).toLocaleString()}</span>}
                    {i.behaviour_summary && <span className="desc">Summary: {i.behaviour_summary}</span>}
                  </div>
                </td></tr>
              )}
            </React.Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ================================================================
   SETTINGS
   ================================================================ */
function Settings() {
  const [modelStatus, setModelStatus] = useState(null);
  const [healthData, setHealthData] = useState(null);
  const [hwData, setHwData] = useState(null);
  const [ports, setPorts] = useState([]);
  const [selectedPort, setSelectedPort] = useState('');
  const [emailConfig, setEmailConfig] = useState(null);
  const [contactForm, setContactForm] = useState({ name: '', email: '' });
  const [contactConfigured, setContactConfigured] = useState(false);
  const [testRecipient, setTestRecipient] = useState(() => localStorage.getItem('safedrive_emergency_email') || '');
  const [msg, setMsg] = useState('');
  const [loading, setLoading] = useState({});

  const refreshAll = useCallback(() => {
    api.getModelStatus().then(r => setModelStatus(r.data)).catch(() => {});
    api.getSystemHealth().then(r => setHealthData(r.data)).catch(() => {});
    api.getHardwareStatus().then(r => {
      setHwData(r.data);
      if (r.data?.port) setSelectedPort(prev => prev || r.data.port);
    }).catch(() => {});
    api.getHardwarePorts().then(r => {
      const list = r.data?.ports || [];
      setPorts(list);
      if (list.length > 0) setSelectedPort(prev => prev || list[0].port);
    }).catch(() => {});
    api.getEmailConfig().then(r => {
      if (r.data) setEmailConfig(r.data);
    }).catch(() => {});
    api.getPrimaryEmergencyContact().then(r => {
      setContactConfigured(Boolean(r.data?.configured));
      if (r.data?.primary) {
        setContactForm({ name: r.data.primary.name || '', email: r.data.primary.email || '' });
        setTestRecipient(prev => prev || r.data.primary.email || '');
      }
    }).catch(() => {});
  }, []);

  useEffect(() => { refreshAll(); }, [refreshAll]);

  const doAction = async (key, fn) => {
    setLoading(prev => ({...prev, [key]: true}));
    setMsg('');
    try {
      const r = await fn();
      setMsg(`${key}: ${r.data?.message || JSON.stringify(r.data)}`);
      refreshAll();
    } catch (e) {
      setMsg(`${key} failed: ${e.response?.data?.detail || e.message}`);
    }
    setLoading(prev => ({...prev, [key]: false}));
  };

  return (
    <div className="management-page">
      <h2>System Settings</h2>
      {msg && <div className="msg">{msg}</div>}

      <div className="settings-grid">
        <div className="panel">
          <h3>ML Model</h3>
          <p>Status: <strong>{modelStatus?.status || 'Unknown'}</strong></p>
          <p>Loaded: {modelStatus?.loaded ? '✅ Yes' : '❌ No'}</p>
          <p>Classes: {modelStatus?.classes?.join(', ') || '—'}</p>
          <button className="btn btn-primary" disabled={loading.train} onClick={() => doAction('train', api.trainModel)}>
            {loading.train ? 'Training…' : '🧠 Train Model'}
          </button>
        </div>

        <div className="panel">
          <h3>Hardware</h3>
          <p>Arduino: <strong>{hwData?.status || 'Unknown'}</strong></p>
          <p>Port: {hwData?.port || 'Not set'}</p>
          <p>Last ACK: {hwData?.last_ack || '—'}</p>
          <div className="hw-controls">
            <select className="driver-select" value={selectedPort} onChange={e => setSelectedPort(e.target.value)}>
              <option value="">— Select COM Port —</option>
              {ports.map(p => (
                <option key={p.port} value={p.port}>{p.port} ({p.description})</option>
              ))}
            </select>
            <div className="hw-btn-row">
              <button className="btn btn-primary" disabled={loading.connect || !selectedPort} onClick={() => doAction('connect', () => api.connectHardware(selectedPort))}>
                {loading.connect ? 'Connecting…' : '🔗 Connect'}
              </button>
              {hwData?.connected && (
                <button className="btn btn-secondary" disabled={loading.disconnect} onClick={() => doAction('disconnect', api.disconnectHardware)}>
                  Disconnect
                </button>
              )}
              <button className="btn btn-primary" disabled={loading.hardware} onClick={() => doAction('hardware', api.testHardware)}>
                {loading.hardware ? 'Testing…' : '🔌 Ping'}
              </button>
            </div>
            <div className="hw-btn-row">
              <button className="btn-sm" onClick={() => doAction('safe', () => api.sendHardwareCommand('SET_STATE:SAFE'))}>Test SAFE</button>
              <button className="btn-sm" onClick={() => doAction('attn', () => api.sendHardwareCommand('SET_STATE:ATTENTION'))}>Test ATTENTION</button>
              <button className="btn-sm btn-danger" onClick={() => doAction('crit', () => api.sendHardwareCommand('SET_STATE:CRITICAL'))}>Test CRITICAL</button>
              <button className="btn-sm" onClick={() => doAction('stop', () => api.sendHardwareCommand('STOP'))}>STOP</button>
            </div>
          </div>
        </div>

        <div className="panel">
          <h3>Emergency Contact Settings</h3>
          <p>Status: <strong>{contactConfigured ? '✅ Configured' : '⚠️ Not Configured'}</strong></p>
          <div className="hw-controls">
            <input
              className="driver-select"
              placeholder="Emergency Contact Name *"
              value={contactForm.name}
              onChange={e => setContactForm({...contactForm, name: e.target.value})}
            />
            <input
              className="driver-select"
              type="email"
              placeholder="Emergency Contact Email *"
              value={contactForm.email}
              onChange={e => setContactForm({...contactForm, email: e.target.value})}
            />
            <button
              className="btn btn-primary"
              disabled={loading.contact || !contactForm.name || !contactForm.email}
              onClick={() => doAction('contact', async () => {
                const r = await api.savePrimaryEmergencyContact(contactForm);
                localStorage.setItem('safedrive_emergency_email', contactForm.email);
                setTestRecipient(contactForm.email);
                return { data: { message: 'Emergency contact saved to SQLite' } };
              })}
            >
              {loading.contact ? 'Saving…' : '💾 Save Emergency Contact'}
            </button>
          </div>
        </div>

        <div className="panel">
          <h3>Email Notification Settings (SMTP)</h3>
          <p>Status: <strong>{emailConfig?.display_status || healthData?.email || 'EMAIL NOT CONFIGURED'}</strong></p>
          <p className="email-attempt-note">SMTP Host: {emailConfig?.smtp_host || 'smtp.gmail.com'}:{emailConfig?.smtp_port || 587} (configured securely via backend <code>.env</code>)</p>
          {emailConfig?.last_attempt && (
            <p className="email-attempt-note">
              Last attempt ({new Date(emailConfig.last_attempt.timestamp).toLocaleTimeString()}): <strong>{emailConfig.last_attempt.status}</strong> — {emailConfig.last_attempt.message}
            </p>
          )}
          <div className="hw-controls">
            <input
              className="driver-select"
              type="email"
              placeholder="Test recipient email"
              value={testRecipient}
              onChange={e => setTestRecipient(e.target.value)}
            />
            <button
              className="btn btn-secondary"
              disabled={loading.email || !testRecipient}
              onClick={() => doAction('email', () => api.testEmail(testRecipient))}
            >
              {loading.email ? 'Sending…' : '📧 Send Test Email'}
            </button>
          </div>
        </div>

        <div className="panel">
          <h3>System Health</h3>
          {healthData && Object.entries(healthData).map(([k, v]) => (
            <p key={k}>{k}: <strong>{String(v)}</strong></p>
          ))}
        </div>
      </div>
    </div>
  );
}
