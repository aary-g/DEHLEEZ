// Copy the value of the input named by data-copy.
document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-copy]");
  if (!button) return;
  const input = document.getElementById(button.dataset.copy);
  input.select();
  try {
    await navigator.clipboard.writeText(input.value);
    button.textContent = "Copied";
  } catch {
    button.textContent = "Press Ctrl+C";
  }
});

// Say so when a background save fails, instead of failing silently.
function showAlert(text) {
  const alert = document.getElementById("alert");
  alert.textContent = text;
  alert.hidden = false;
  alert.scrollIntoView({ block: "center" });
}

document.addEventListener("htmx:responseError", (event) => {
  const { status, responseText } = event.detail.xhr;
  showAlert(status === 409 ? responseText : "That did not save. Reload the page and try again.");
});

document.addEventListener("htmx:sendError", () => {
  showAlert("You appear to be offline. Your last change was not saved.");
});

// Submitting right after typing must not overtake the save that is still in flight.
let pendingRequests = 0;
let waitingForm = null;

document.addEventListener("htmx:beforeSend", () => {
  pendingRequests += 1;
});

document.addEventListener("htmx:afterRequest", (event) => {
  pendingRequests = Math.max(0, pendingRequests - 1);
  if (!event.detail.successful) {
    waitingForm = null; // Stay on the page so the failed save can be seen.
  } else if (waitingForm && pendingRequests === 0) {
    waitingForm.submit();
  }
});

document.addEventListener("submit", (event) => {
  if (pendingRequests > 0 && event.target.matches("[data-after-saves]")) {
    event.preventDefault();
    waitingForm = event.target;
  }
});

document.addEventListener("click", (event) => {
  if (event.target.closest("[data-print]")) window.print();
});
