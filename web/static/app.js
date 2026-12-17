"use strict";
const $ = id => document.getElementById(id);
const scan = $("scan"), refresh = $("refresh"), items = $("devices"), message = $("message"), mode = $("mode"), adapter = $("adapter");
let state = null, busy = false;
const actionLabels = {pair:"Сопрячь", trust:"Доверять", untrust:"Не доверять", connect:"Подключить", disconnect:"Отключить"};
const progress = {discover:"Ищем ближайшие устройства…", pair:"Выполняем сопряжение…", trust:"Сохраняем доверие…", untrust:"Отзываем доверие…", connect:"Подключаем Bluetooth и настраиваем звук…", disconnect:"Отключаем колонку…"};
const actions = {discover:"Поиск завершён.", pair:"Сопряжение подтверждено. Теперь подключите колонку.", trust:"Устройство помечено доверенным.", untrust:"Доверие отозвано.", connect:"Колонка подключена и выбрана для вывода.", disconnect:"Колонка отключена."};

function showMessage(text, error = false) {
  message.textContent = text;
  message.classList.toggle("error", error);
}
function button(action, address) {
  const control = document.createElement("button");
  control.type = "button";
  control.textContent = actionLabels[action];
  control.className = action === "connect" || action === "pair" ? "primary" : "";
  control.disabled = busy;
  control.addEventListener("click", () => run(action, address));
  return control;
}
function render() {
  refresh.disabled = busy;
  scan.disabled = busy || !state?.status.powered;
  items.setAttribute("aria-busy", String(busy));
  if (!state) return;
  const {status, devices} = state;
  mode.hidden = status.backend !== "mock";
  adapter.textContent = !status.powered ? "Адаптер выключен" :
    status.backend === "mock" ? "Демо-адаптер" : "Адаптер BlueZ включён";
  items.replaceChildren();
  for (const device of devices) {
    const article = document.createElement("article");
    const details = document.createElement("div");
    const title = document.createElement("h3");
    title.textContent = device.name;
    const stateLabel = document.createElement("p");
    const currentOutput = status.selected === device.address;
    stateLabel.textContent = [device.address, device.paired ? "Сопряжено" : "Не сопряжено",
      device.connected ? "Подключено" : "", currentOutput ? "Выбранный выход" : "",
      device.trusted ? "Доверенное" : ""].filter(Boolean).join(" · ");
    details.append(title, stateLabel);
    const controls = document.createElement("div");
    controls.className = "controls";
    if (!device.paired) controls.append(button("pair", device.address));
    else {
      if (!currentOutput || !device.connected) controls.append(button("connect", device.address));
      if (device.connected) controls.append(button("disconnect", device.address));
      controls.append(button(device.trusted ? "untrust" : "trust", device.address));
    }
    article.append(details, controls);
    items.append(article);
  }
}
async function request(action, address) {
  const options = action === "status" ? {} : {
    method:"POST", headers:{"Content-Type":"application/json"},
    body: JSON.stringify(address === undefined ? {} : {address})
  };
  const res = await fetch("/api/" + action, options);
  const result = await res.json();
  if (!res.ok) throw new Error(result.error || "Команда не выполнена.");
  return result;
}
async function run(action, address) {
  if (busy) return;
  busy = true;
  render();
  showMessage(progress[action] || "Проверяем адаптер…");
  try {
    state = await request(action, address);
    showMessage(state.devices.length ? (actions[action] || "Выберите устройство.") :
      (state.status.powered ? "Устройств пока нет. Запустите поиск." : "Адаптер выключен. Проверьте Bluetooth на сервере."));
  } catch (error) {
    showMessage(error.message, true);
    if (action === "status") adapter.textContent = "Адаптер недоступен";
    else try { state = await request("status"); } catch (_) { /* retain previous state */ }
  } finally {
    busy = false;
    render();
  }
}
scan.addEventListener("click", () => run("discover"));
refresh.addEventListener("click", () => run("status"));
run("status");