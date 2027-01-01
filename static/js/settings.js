const keyInput = document.getElementById("id_api_key");
const toggleKey = document.getElementById("toggle-key");

toggleKey.hidden = false;
toggleKey.addEventListener("click", () => {
  const show = keyInput.type === "password";
  keyInput.type = show ? "text" : "password";
  toggleKey.textContent = show ? "Hide API key" : "Show API key";
});
