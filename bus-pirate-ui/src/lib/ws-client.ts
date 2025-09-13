export type MessageHandler = (msg: string) => void;

export class ESP32WebSocket {
  private ws: WebSocket;
  private handlers: MessageHandler[] = [];

  constructor(path: string = '/ws') {
    const protocol = location.protocol === 'https:' ? 'wss' : 'ws';
    this.ws = new WebSocket(`${protocol}://${location.hostname}${path}`);

    this.ws.onopen = () => console.log('WebSocket connected');
    this.ws.onclose = () => {
      console.log('WebSocket disconnected, retry in 2s');
      setTimeout(() => this.reconnect(path), 2000);
    };
    this.ws.onmessage = (event: MessageEvent) => {
      this.handlers.forEach((h) => h(event.data));
    };
  }

  private reconnect(path: string) {
    const protocol = location.protocol === 'https:' ? 'wss' : 'ws';
    this.ws = new WebSocket(`${protocol}://${location.hostname}${path}`);
  }

  send(msg: string) {
    if (this.ws.readyState === WebSocket.OPEN) this.ws.send(msg);
    else console.warn('WebSocket not open');
  }

  onMessage(handler: MessageHandler) {
    this.handlers.push(handler);
  }
}
