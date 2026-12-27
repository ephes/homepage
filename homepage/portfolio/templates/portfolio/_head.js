(function () {
  document.documentElement.classList.add("has-js");
  // Gespeicherte Darstellung vor dem ersten Zeichnen setzen (kein Aufblitzen); „System“ folgt dem Gerät.
  var root = document.documentElement, choice;
  try { choice = localStorage.getItem("portfolio-theme"); } catch (e) {}
  if (choice !== "light" && choice !== "dark") choice = "system";
  root.dataset.themeChoice = choice;
  if (choice !== "system") root.dataset.theme = choice;
})();
