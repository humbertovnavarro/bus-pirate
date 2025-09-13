<script lang="ts">
  import { onMount, afterUpdate } from 'svelte';
  import { ESP32WebSocket } from '$lib/ws-client';
  type Msg = { text: string; timestamp: string; type?: 'gpio' | 'i2c' | 'spi' | 'uart' | 'other' };

  let input = '';
  let messages: Msg[] = [];
  let ws: ESP32WebSocket;
  let terminalRef: HTMLDivElement | null = null;

  let history: string[] = [];
  let historyIndex = -1;

  let commands: string[] = [];
  let suggestions: string[] = [];
  let suggestionIndex = -1;

  let filter = ''; // default empty => show all

  // visual state stores
  let pinStates: Record<number, number> = {};
  let i2cDevices: number[] = [];
  let lastSpiData: number[] = [];
  let lastUartText = '';

  // helper to append message and keep scroll
  function pushMessage(text: string, type: Msg['type'] = 'other') {
    const timestamp = new Date().toLocaleTimeString();
    messages = [...messages, { text, timestamp, type }];
  }


  // Base64 decoder helper
  function decodeBase64Array(base64: string): number[] {
    try {
      const decoded = atob(base64);
      const arr: number[] = [];
      for (let i = 0; i < decoded.length; i++) arr.push(decoded.charCodeAt(i));
      return arr;
    } catch {
      return [];
    }
  }

function handleIncoming(raw: string) {
  const trimmed = raw.trim();

  // Determine message type
  let msgType: Msg['type'] = 'other';
  if (trimmed.toLowerCase().includes('pin') || trimmed.includes('activity_scan')) msgType = 'gpio';
  else if (trimmed.toLowerCase().includes('i2c') || trimmed.includes('addr')) msgType = 'i2c';
  else if (trimmed.toLowerCase().includes('spi') || trimmed.includes('spi_b64')) msgType = 'spi';
  else if (trimmed.toLowerCase().includes('uart') || trimmed.includes('uart_b64')) msgType = 'uart';

  // Filter by selected bus
  if (filter && filter.toLowerCase() !== msgType && msgType !== 'other') return;

  let display = trimmed;

  try {
    const parsed = JSON.parse(trimmed);

    // ----- Commands list -----
    if (parsed?.commands && Array.isArray(parsed.commands)) {
      commands = parsed.commands.map((c: string) => String(c));
      display = `commands: ${commands.join(', ')}`;
      msgType = 'other';
    }
    // ----- Pins -----
    else if (parsed?.pin !== undefined) {
      const pin = Number(parsed.pin);
      const val = Number(parsed.value ?? parsed.to ?? parsed.from ?? 0);
      pinStates[pin] = val;
      display = `PIN ${pin} = ${val}`;
      msgType = 'gpio';
    } else if (parsed?.activity_scan && Array.isArray(parsed.activity_scan)) {
      parsed.activity_scan.forEach((entry: any) => {
        if (entry.pin !== undefined)
          pinStates[Number(entry.pin)] = Number(entry.to ?? entry.value ?? entry.from ?? 0);
      });
      display = `activity_scan: ${JSON.stringify(parsed.activity_scan)}`;
      msgType = 'gpio';
    }

    // ----- I2C devices -----
    else if (parsed?.i2c_devices && Array.isArray(parsed.i2c_devices)) {
      i2cDevices = parsed.i2c_devices.map((n: any) => Number(n));
      display = `I2C devices: ${i2cDevices.map(n => '0x' + n.toString(16)).join(', ')}`;
      msgType = 'i2c';
    }
    // ----- I2C response (base64) -----
    else if (parsed?.addr !== undefined && parsed?.data_b64) {
      const data = decodeBase64Array(parsed.data_b64);
      display = `I2C @0x${Number(parsed.addr).toString(16)}: ${data.join(', ')}`;
      msgType = 'i2c';
    }

    // ----- SPI response (base64) -----
    else if (parsed?.spi_b64) {
      lastSpiData = decodeBase64Array(parsed.spi_b64);
      display = `SPI: ${lastSpiData.join(', ')}`;
      msgType = 'spi';
    }

    // ----- UART response (base64) -----
    else if (parsed?.uart_b64) {
      const bytes = decodeBase64Array(parsed.uart_b64);
      lastUartText = bytes.map(b => String.fromCharCode(b)).join('');
      display = `UART RX: ${lastUartText}`;
      msgType = 'uart';
    }

    // ----- Errors -----
    else if (parsed?.error) {
      display = `ERROR: ${parsed.error}${parsed.cmd ? ' (cmd: ' + parsed.cmd + ')' : ''}`;
      msgType = 'other';
    }

    // ----- Generic array of objects (pins etc.) -----
    else if (Array.isArray(parsed)) {
      parsed.forEach((entry: any) => {
        if (entry?.pin !== undefined)
          pinStates[Number(entry.pin)] = Number(entry.to ?? entry.value ?? entry.from ?? 0);
      });
      display = JSON.stringify(parsed);
      msgType = 'other';
    }

    // ----- Fallback -----
    else {
      display = JSON.stringify(parsed);
      msgType = 'other';
    }

  } catch {
    // not JSON — keep raw
    display = trimmed;
  }

  // Push message with type for highlighting
  pushMessage(display, msgType);
}


  onMount(async () => {
    ws = new ESP32WebSocket();

    ws.onMessage((msg: string) => handleIncoming(msg));

    // preload commands if available
    try {
      const res = await fetch('/api/commands');
      if (res.ok) commands = await res.json();
    } catch {
      console.warn('No /api/commands endpoint');
    }
  });

  function send(): void {
    if (!input.trim()) return;

    pushMessage(`> ${input}`);
    const tokens = input.trim().split(/\s+/);
    tokens[0] = tokens[0].toLowerCase();
    ws.send(tokens.join(' '));

    history.push(input);
    historyIndex = history.length;
    input = '';
    suggestions = [];
    suggestionIndex = -1;
  }

  function handleKeyDown(e: KeyboardEvent): void {
    if (e.key === 'Enter') send();
    else if (e.key === 'ArrowUp') {
      if (history.length && historyIndex > 0) historyIndex--, input = history[historyIndex];
      else if (history.length && historyIndex === -1) historyIndex = history.length - 1, input = history[historyIndex];
      e.preventDefault();
    } else if (e.key === 'ArrowDown') {
      if (history.length && historyIndex < history.length - 1) historyIndex++, input = history[historyIndex];
      else historyIndex = history.length, input = '';
      e.preventDefault();
    } else if (e.key === 'Tab') {
      e.preventDefault();
      updateSuggestions();
      if (suggestions.length > 0) {
        suggestionIndex = (suggestionIndex + 1) % suggestions.length;
        input = suggestions[suggestionIndex];
      }
    } else suggestionIndex = -1, setTimeout(updateSuggestions, 0);
  }

  function updateSuggestions() {
    const trimmed = input.trim().toLowerCase();
    suggestions = trimmed ? commands.filter(cmd => cmd.startsWith(trimmed)) : [];
  }

  afterUpdate(() => terminalRef?.scrollTo({ top: terminalRef.scrollHeight }));
</script>

<main class="layout">
  <section class="terminal-container">
    <header class="title-row">
      <h1>ESP32 Terminal</h1>
      <div class="status"><span class="cmd-count">Commands: {commands.length}</span></div>
    </header>

    <div class="filter-row">
      <label>Filter: 
        <select bind:value={filter}>
          <option value=''>All</option>
          <option value='gpio'>GPIO</option>
          <option value='i2c'>I2C</option>
          <option value='uart'>UART</option>
          <option value='spi'>SPI</option>
        </select>
      </label>
    </div>

    <div class="terminal" bind:this={terminalRef}>
      {#each messages as msg}
        <div class="line">
          <span class="timestamp">[{msg.timestamp}]</span>
          <span class="msg-text">{msg.text}</span>
        </div>
      {/each}
    </div>

    <div class="input-row">
      <span class="prompt">&gt;&nbsp;</span>
      <input
        bind:value={input}
        on:keydown={handleKeyDown}
        class="terminal-input"
        autocomplete="off"
        autocorrect="off"
        autocapitalize="off"
        spellcheck="false"
      />
      <button class="send-btn" on:click={send}>Send</button>
    </div>

    {#if suggestions.length > 0}
      <div class="suggestions">Suggestions: {suggestions.join(', ')}</div>
    {/if}
  </section>

  <aside class="diagram">
    <h2>Pin / Bus States</h2>

    <div class="panel">
      <h3>Pins</h3>
      {#if Object.keys(pinStates).length === 0}
        <div class="empty">No pin activity yet.</div>
      {:else}
        <div class="pin-grid">
          {#each Object.entries(pinStates).sort((a,b)=>Number(a[0])-Number(b[0])) as [pin, val]}
            <div class="pin {val ? 'high' : 'low'}">
              <div class="pin-num">GPIO {pin}</div>
              <div class="pin-val">{val ? 'HIGH' : 'LOW'}</div>
            </div>
          {/each}
        </div>
      {/if}
    </div>

    <div class="panel">
      <h3>I²C Devices</h3>
      {#if i2cDevices.length === 0}
        <div class="empty">none</div>
      {:else}
        <div class="chip-list">
          {#each i2cDevices as dev}
            <div class="chip">0x{dev.toString(16).toUpperCase()}</div>
          {/each}
        </div>
      {/if}
    </div>

    <div class="panel">
      <h3>SPI / UART</h3>
      <div>SPI: {lastSpiData.length ? lastSpiData.join(', ') : '—'}</div>
      <div>UART: {lastUartText || '—'}</div>
    </div>
  </aside>
</main>

<style>
  :global(html, body, #svelte) {
    margin: 0;
    height: 100%;
    width: 100%;
    box-sizing: border-box;
    font-family: monospace;
    background: #000;
    color: #00ff00;
  }

  .layout {
    display: flex;
    gap: 0;
    height: 100vh;
    width: 100vw;
    padding: 0; /* removed extra whitespace */
    box-sizing: border-box;
  }

  .terminal-container {
    flex: 2;
    display: flex;
    flex-direction: column;
    padding: 12px;         /* small inner padding */
    box-sizing: border-box;
    border-right: 2px solid #004400;
    min-width: 0;          /* important to prevent overflow pushing layout */
  }

  .title-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 8px;
  }

  h1 {
    margin: 0;
    font-size: 1.5rem;
    color: #66ff66;
  }

  .terminal {
    flex: 1;
    overflow-y: auto;      /* scroll only terminal area */
    padding: 8px;
    margin-bottom: 8px;
    background: #000;
    border: 2px solid #003300;
    border-radius: 6px;
    min-height: 0;         /* critical to make flex children scroll */
  }

  .line {
    white-space: pre-wrap;
    word-break: break-word;
    margin-bottom: 4px;
  }

  .timestamp {
    color: #99ff99;
    margin-right: 8px;
    opacity: 0.9;
  }

  .input-row {
    display: flex;
    gap: 8px;
    align-items: center;
  }

  .prompt {
    width: 2rem;
  }

  .terminal-input {
    background-color: #000;
    color: #00ff00;
    border: 1px solid #004400;
    outline: none;
    flex: 1;
    font-family: monospace;
    padding: 8px;
    border-radius: 4px;
    box-sizing: border-box;
  }

  .send-btn {
    background: #003300;
    color: #aaffaa;
    border: none;
    padding: 8px 12px;
    border-radius: 4px;
    cursor: pointer;
  }

  .suggestions {
    margin-top: 8px;
    color: #99ff99;
  }

  .diagram {
    flex: 1;
    padding: 12px;
    box-sizing: border-box;
    overflow-y: auto;
    min-width: 260px;
  }

  .panel {
    margin-bottom: 12px;
    border: 1px solid #003300;
    padding: 8px;
    border-radius: 6px;
    background: rgba(0,0,0,0.6);
  }

  .pin-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(110px, 1fr));
    gap: 8px;
  }

  .pin {
    border: 1px solid #004400;
    padding: 8px;
    border-radius: 4px;
    text-align: center;
  }

  .pin.high {
    background: rgba(0,255,0,0.08);
  }

  .pin.low {
    background: rgba(255,0,0,0.04);
  }

  .pin-num { font-weight: 600; }
  .pin-val { margin-top: 4px; }

  .chip-list { display:flex; gap:8px; flex-wrap:wrap; }
  .chip {
    border: 1px solid #004400;
    padding: 4px 8px;
    border-radius: 16px;
    background: rgba(0,255,0,0.04);
  }

  .empty { color:#446644; }

  /* mobile tweaks */
  @media (max-width: 900px) {
    .layout { flex-direction: column; }
    .diagram { min-width: 100%; }
  }

.line.gpio { color: #00ff88; }
.line.i2c  { color: #66ccff; }
.line.spi  { color: #ffcc66; }
.line.uart { color: #ff6666; }
.line.other { color: #00ff00; }

</style>
