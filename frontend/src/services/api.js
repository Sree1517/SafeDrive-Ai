import axios from 'axios';

const api = axios.create({
  baseURL: '/api',
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
});

// Health
export const getHealth = () => api.get('/health');
export const getSystemHealth = () => api.get('/system/health');

// Drivers
export const createDriver = (data) => api.post('/drivers', data);
export const getDrivers = () => api.get('/drivers');
export const getDriver = (id) => api.get(`/drivers/${id}`);
export const updateDriver = (id, data) => api.put(`/drivers/${id}`, data);
export const deleteDriver = (id) => api.delete(`/drivers/${id}`);

// Emergency Contacts
export const addContact = (driverId, data) =>
  api.post(`/drivers/${driverId}/contacts`, data);
export const getContacts = (driverId) =>
  api.get(`/drivers/${driverId}/contacts`);
export const updateContact = (id, data) =>
  api.put(`/contacts/${id}`, data);
export const deleteContact = (id) => api.delete(`/contacts/${id}`);

// Monitoring
export const startMonitoring = (driverId = null, webcamIndex = 0, emergencyEmail = null) =>
  api.post('/monitoring/start', {
    driver_id: driverId || null,
    webcam_index: webcamIndex,
    emergency_email: emergencyEmail || null,
  });
export const stopMonitoring = () => api.post('/monitoring/stop');
export const getMonitoringStatus = () => api.get('/monitoring/status');
export const acknowledgeAlert = () => api.post('/monitoring/acknowledge');

// Incidents & Monitoring Logs
export const getIncidents = (params) => api.get('/incidents', { params });
export const getIncident = (id) => api.get(`/incidents/${id}`);
export const getMonitoringLogs = (params) => api.get('/logs', { params });
export const getMonitoringLogsExportUrl = (params = {}) => {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== '' && v !== null && v !== undefined && v !== false) qs.set(k, String(v));
  });
  const query = qs.toString();
  return `/api/logs/export${query ? `?${query}` : ''}`;
};

// Hardware
export const getHardwareStatus = () => api.get('/hardware/status');
export const getHardwarePorts = () => api.get('/hardware/ports');
export const connectHardware = (port, baud = 9600) =>
  api.post('/hardware/connect', { port, baud });
export const disconnectHardware = () => api.post('/hardware/disconnect');
export const testHardware = () => api.post('/hardware/test');
export const sendHardwareCommand = (command) => api.post('/hardware/command', { command });
export const restoreAiHardware = () => api.post('/hardware/restore-ai');

// Primary Emergency Contact (no driver registration required)
export const getPrimaryEmergencyContact = () => api.get('/emergency-contact');
export const savePrimaryEmergencyContact = (data) => api.put('/emergency-contact', data);

// AI Explainability & Manual Simulation
export const manualAiPredict = (data) => api.post('/ai/manual-predict', data);
export const getLiveAiExplanation = () => api.get('/ai/live-explanation');
export const getLiveAiExplanationHistory = () => api.get('/ai/explanation-history');

// Model & Email
export const getEmailConfig = () => api.get('/email/config');
export const saveEmailConfig = (data) => api.post('/email/config', data);
export const testEmail = (recipient) => api.post('/email/test', { recipient });
export const getModelStatus = () => api.get('/model/status');
export const trainModel = () => api.post('/model/train');

export default api;
