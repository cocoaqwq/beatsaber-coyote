const params = new URLSearchParams(window.location.search);
const countEl = document.getElementById("count");
const songEl = document.getElementById("song");
const songCountEl = document.getElementById("songCount");
const hudEl = document.getElementById("hud");
const labelEl = document.getElementById("label");

if (params.has("preview")) {
  document.body.classList.add("preview");
}
if (params.has("compact")) {
  document.body.classList.add("compact");
}
if (params.get("label")) {
  labelEl.textContent = params.get("label");
}

let lastSession = null;
let flashTimer = 0;

function render(stats) {
  const session = Number(stats.sessionShocks || 0);
  const song = Number(stats.songShocks || 0);
  countEl.textContent = String(session);
  songCountEl.textContent = `${song} this song`;
  songEl.textContent = stats.songName || (stats.armed ? "In menu" : "Disconnected");

  if (lastSession !== null && session > lastSession) {
    hudEl.classList.add("flash");
    window.clearTimeout(flashTimer);
    flashTimer = window.setTimeout(() => hudEl.classList.remove("flash"), 280);
  }
  lastSession = session;
}

function connect() {
  const source = new EventSource("/events");
  source.onmessage = (event) => {
    try {
      render(JSON.parse(event.data));
    } catch (error) {
      console.error(error);
    }
  };
  source.onerror = () => {
    source.close();
    window.setTimeout(connect, 1000);
  };
}

connect();
