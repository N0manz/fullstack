"use strict";

document.getElementById("api-console")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  const status = document.getElementById("api-status");
  const output = document.getElementById("api-result");
  button.disabled = true;
  try {
    const url = new URL(form.elements.path.value, window.location.origin);
    if (url.origin !== window.location.origin || !url.pathname.startsWith("/api/v1/")) {
      throw new Error("Укажите адрес внутри /api/v1/ этого приложения.");
    }
    const method = form.elements.method.value;
    const options = { method, credentials: "same-origin", headers: { Accept: "application/json" } };
    if (method !== "GET") {
      const session = await fetch("/api/v1/session/", { credentials: "same-origin", cache: "no-store" });
      if (!session.ok) throw new Error("Не удалось получить CSRF-токен.");
      options.headers["X-CSRFToken"] = (await session.json()).csrf_token;
      if (["POST", "PUT", "PATCH"].includes(method) && form.elements.body.value.trim()) {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(JSON.parse(form.elements.body.value));
      }
    }
    status.textContent = "Выполняется запрос…";
    const response = await fetch(url, options);
    status.textContent = `${method} ${url.pathname} — HTTP ${response.status}`;
    output.textContent = response.status === 204 ? "Запись удалена. Тело ответа отсутствует." : JSON.stringify(await response.json(), null, 2);
  } catch (error) {
    status.textContent = "Запрос не выполнен.";
    output.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
