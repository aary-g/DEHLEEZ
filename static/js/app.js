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
