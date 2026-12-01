/**
 * WebSocket connection manager with auto-reconnect.
 */

class WebSocketManager {
  constructor() {
    this.ws = null;
    this.url = `ws://${window.location.host}/ws`;
    this.reconnectDelay = 1000;
    this.maxReconnectDelay = 30000;
    this.currentDelay = this.reconnectDelay;
    this.shouldReconnect = true;
    this.isConnected = false;

    this.onMessage = null;
    this.onConnect = null;
    this.onDisconnect = null;
  }

  connect() {
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    try {
      this.ws = new WebSocket(this.url);

      this.ws.onopen = () => {
        this.isConnected = true;
        this.currentDelay = this.reconnectDelay;
        if (this.onConnect) this.onConnect();
      };

      this.ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (this.onMessage) this.onMessage(data);
        } catch (err) {
          console.error('WebSocket message parse error:', err);
        }
      };

      this.ws.onclose = () => {
        this.isConnected = false;
        if (this.onDisconnect) this.onDisconnect();
        if (this.shouldReconnect) {
          setTimeout(() => this.connect(), this.currentDelay);
          this.currentDelay = Math.min(this.currentDelay * 2, this.maxReconnectDelay);
        }
      };

      this.ws.onerror = (err) => {
        console.error('WebSocket error:', err);
        this.ws.close();
      };
    } catch (err) {
      console.error('WebSocket connection error:', err);
      if (this.shouldReconnect) {
        setTimeout(() => this.connect(), this.currentDelay);
        this.currentDelay = Math.min(this.currentDelay * 2, this.maxReconnectDelay);
      }
    }
  }

  close() {
    this.disconnect();
  }

  disconnect() {
    this.shouldReconnect = false;
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.isConnected = false;
  }

  send(data) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(typeof data === 'string' ? data : JSON.stringify(data));
    }
  }

  getStatus() {
    return this.isConnected ? 'CONNECTED' : 'DISCONNECTED';
  }
}

/**
 * Create a new WebSocket connection with callbacks.
 * Returns the manager instance (call .close() to disconnect).
 */
export function createWSConnection(onMessage, onConnect, onDisconnect) {
  const mgr = new WebSocketManager();
  mgr.onMessage = onMessage;
  mgr.onConnect = onConnect;
  mgr.onDisconnect = onDisconnect;
  mgr.connect();
  return mgr;
}

const wsManager = new WebSocketManager();
export default wsManager;
