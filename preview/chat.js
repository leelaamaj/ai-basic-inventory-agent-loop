const messages = document.querySelector("#messages");
const composer = document.querySelector("#composer");
const input = document.querySelector("#message");
const newChat = document.querySelector("#new-chat");
const stock = document.querySelector("#stock");
const buttons = [newChat, ...document.querySelectorAll(".examples button, .send")];
let sessionId = null;
let sending = false;

function addMessage(style, content) {
  const bubble = document.createElement("p");
  bubble.className = `bubble ${style}`;
  bubble.textContent = content;
  messages.append(bubble);
  messages.scrollTop = messages.scrollHeight;
  return bubble;
}

async function refreshInventory() {
  try {
    const response = await fetch("/inventory");
    if (!response.ok) throw new Error();
    const products = await response.json();
    if (!products.length) {
      showStockNotice("No products in inventory yet.");
      return;
    }
    const rows = products.map((product) => {
      const row = document.createElement("tr");
      const low = product.quantity < 10;
      row.insertCell().textContent = product.name;
      row.insertCell().textContent = `${product.quantity.toLocaleString(undefined, { maximumSignificantDigits: 16 })} ${product.unit}`;
      const status = row.insertCell();
      status.classList.toggle("low", low);
      status.textContent = low ? "Low" : "In stock";
      return row;
    });
    stock.replaceChildren(...rows);
  } catch {
    showStockNotice("Inventory is temporarily unavailable.");
  }
}

function showStockNotice(message) {
  const row = document.createElement("tr");
  const cell = row.insertCell();
  cell.colSpan = 3;
  cell.textContent = message;
  stock.replaceChildren(row);
}

composer.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (sending || !message) return;
  sending = true;
  for (const button of buttons) button.disabled = true;
  input.value = "";
  addMessage("user", message);
  const pending = addMessage("assistant", "Checking…");
  try {
    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message }),
    });
    const answer = await response.json();
    if (!response.ok) {
      throw new Error(typeof answer.detail === "string" ? answer.detail : "The request could not be processed.");
    }
    sessionId = answer.session_id;
    pending.textContent = answer.reply;
  } catch (error) {
    pending.className = "bubble error";
    pending.textContent = error instanceof TypeError
      ? "The server did not respond. Check inventory before resending a stock change."
      : error.message;
  } finally {
    await refreshInventory();
    messages.scrollTop = messages.scrollHeight;
    sending = false;
    for (const button of buttons) button.disabled = false;
  }
});

for (const button of document.querySelectorAll(".examples button")) {
  button.addEventListener("click", () => {
    input.value = button.dataset.message;
    input.focus();
  });
}

newChat.addEventListener("click", () => {
  sessionId = null;
  input.value = "";
  messages.replaceChildren();
  addMessage("assistant", "What would you like to check or update?");
  input.focus();
});

refreshInventory();
