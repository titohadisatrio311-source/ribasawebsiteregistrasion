const toggle = document.getElementById("menuToggle");
const nav = document.getElementById("mainNav");
if (toggle && nav) toggle.addEventListener("click", () => nav.classList.toggle("open"));
document.querySelectorAll(".flash").forEach((item) => {
  setTimeout(() => { if (item.isConnected) item.classList.add("fade"); }, 5500);
});
