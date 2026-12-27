"use strict";

// Every section except the meal calculator. Shares helpers with app.js, which loads first.
const form = id => $(id).elements;
const today = () => {
  const now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map(part => String(part).padStart(2, "0")).join("-");
};
const money = value => value == null ? "—" : "$" + value.toFixed(2);
const titled = value => value.replace(/[_.+]/g, " ").trim().replace(/^./, letter => letter.toUpperCase());

async function api(path, payload) {
  let response;
  try {
    response = await fetch(path, payload && {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
    });
  } catch {
    throw new Error("Could not reach the local server. Check that it is running.");
  }
  const data = await response.json().catch(() => ({error: "The server refused this request."}));
  if (!response.ok) throw new Error(data.error);
  return data;
}

function say(node, message = "", bad = false) {
  node.textContent = message;
  node.classList.toggle("bad", bad);
}

// Run an action once at a time, showing its result or error in the given message element.
async function run(node, buttons, action) {
  if (buttons.some(button => button.disabled)) return;
  buttons.forEach(button => { button.disabled = true; });
  say(node, "Working…");
  try {
    say(node, (await action())?.message);
  } catch (problem) {
    say(node, problem.message, true);
  } finally {
    buttons.forEach(button => { button.disabled = false; });
  }
}

function onSubmit(id, action) {
  $(id).onsubmit = event => {
    event.preventDefault();
    run($(id).querySelector(".message"), [...$(id).querySelectorAll("button")], () => action(event.submitter?.value));
  };
}

// Number inputs become numbers, and blank ones become null.
function values(id) {
  const result = {};
  for (const input of form(id)) {
    if (input.name) result[input.name] = input.type === "number" ? (input.value === "" ? null : Number(input.value)) : input.value.trim();
  }
  return result;
}

// Columns are [heading, row => text or node, "num" for right alignment].
function table(target, rows, columns, empty) {
  if (!rows.length) {
    const note = element("p", empty);
    note.className = "hint";
    $(target).replaceChildren(note);
    return;
  }
  const node = element("table", "");
  const head = node.createTHead().insertRow();
  for (const [title, , align] of columns) {
    const cell = element("th", title);
    cell.scope = "col";
    cell.className = align || "";
    head.append(cell);
  }
  const body = node.createTBody();
  for (const row of rows) {
    const line = body.insertRow();
    for (const [, value, align] of columns) {
      const cell = line.insertCell();
      cell.className = align || "";
      cell.append(value(row));
    }
  }
  const scroll = element("div", "");
  scroll.className = "scroll";
  scroll.append(node);
  $(target).replaceChildren(scroll);
}

function link(label, action) {
  const button = element("button", label);
  button.type = "button";
  button.onclick = action;
  return button;
}

// --- Sections ---

const views = {
  meal: null, log: loadLog, reports: loadReports, fridge: loadFridge, planner: loadPlanner, catalog: loadCatalog,
};

function showView() {
  const name = location.hash.slice(1) || "meal";
  // Other fragments, such as the nutrition jump link, stay in the current section.
  if (!Object.hasOwn(views, name)) return;
  for (const view of Object.keys(views)) $("view-" + view).hidden = view !== name;
  for (const anchor of document.querySelectorAll("nav a")) {
    if (anchor.hash === "#" + name) anchor.setAttribute("aria-current", "page");
    else anchor.removeAttribute("aria-current");
  }
  $("saved-button").hidden = name !== "meal";
  scrollTo(0, 0);
  views[name]?.().catch(problem => toast(problem.message));
}
addEventListener("hashchange", showView);

// --- Meal calculator actions ---

$("log-button").onclick = () => {
  form("log-form").date.value = today();
  say($("log-form").querySelector(".message"));
  openDialog("log-form", "Log this meal");
};
onSubmit("log-form", async () => {
  const result = await api("/api/log/food", {...values("log-form"), items});
  $("modal").close();
  toast(result.message);
});
$("store-button").onclick = () => {
  $("store-form").reset();
  say($("store-form").querySelector(".message"));
  openDialog("store-form", "Add to fridge");
};
onSubmit("store-form", async () => {
  const result = await api("/api/fridge/add", {...values("store-form"), items});
  $("modal").close();
  toast(result.message);
});

// --- Log ---

for (const id of ["weight-form", "workout-form", "food-form"]) form(id).date.value = today();
let unitChosen = false;

async function loadLog() {
  const [log, day] = await Promise.all([api("/api/log"), api("/api/day?date=" + today())]);
  if (!unitChosen) form("weight-form").unit.value = form("workout-form").unit.value = log.unit;
  unitChosen = true;
  $("batch-dir").textContent = log.batch_dir;
  $("exercises").replaceChildren(...[...new Set(log.workouts.map(row => row.type))].map(name => new Option(name, name)));
  table("recent-weights", log.weights.slice(-5).reverse(), [
    ["Date", row => row.date], ["Weight", row => number(row.weight) + " " + row.unit, "num"],
  ], "No weights logged yet.");
  table("recent-workouts", log.workouts.slice(-6).reverse(), workoutColumns, "No workouts logged yet.");
  table("today-food", day.entries, entryColumns, "Nothing logged today.");
}

const workoutColumns = [
  ["Date", row => row.date], ["Exercise", row => row.type],
  ["Load", row => number(Number(row.weight)) + " " + row.unit, "num"], ["Reps", row => row.reps, "num"],
];
const entryColumns = [
  ["Food", row => row.item], ["Amount", row => number(row.amount), "num"],
  ["Calories", row => energy(row.calories), "num"], ["Cost", row => money(row.price), "num"],
];

// Submit, clear the given inputs, and refresh the recent entries.
function logger(id, path, payload, clear) {
  onSubmit(id, async () => {
    const result = await api(path, payload());
    for (const name of clear) form(id)[name].value = "";
    await loadLog();
    return result;
  });
}
logger("weight-form", "/api/log/weight", () => values("weight-form"), ["weight"]);
logger("workout-form", "/api/log/workout", () => values("workout-form"), []);
logger("food-form", "/api/log/food", () => {
  const {date, name, amount} = values("food-form");
  if (!usable(name)) throw new Error("Choose a food from the list. It needs nutrition data to be logged.");
  return {date, items: [{name, amount}]};
}, ["name", "amount"]);
form("food-form").name.oninput = event => {
  const unit = catalog.get(event.target.value)?.unit;
  $("food-unit").textContent = unit ? "(" + unit + ")" : "";
};
onSubmit("batch-form", async choice => {
  const result = await api("/api/log/batch", {dry_run: choice !== "import"});
  await loadLog();
  return result;
});

// --- Reports ---

const rankable = {
  Protein: "protein", Calories: "calories", Fiber: "fiber", Carbohydrates: "carbohydrate.total", Fat: "fat.total",
  "Omega-3": "omega_3_fatty_acids", Potassium: "potassium", Calcium: "calcium", Iron: "iron", Magnesium: "magnesium",
  Zinc: "zinc", "Vitamin A": "vitamin_a", "Vitamin C": "vitamin_c", "Vitamin D": "vitamin_d", Folate: "folate",
};
$("rank-nutrient").replaceChildren(...Object.entries(rankable).map(([label, path]) => new Option(label, path)));
$("report-date").value = today();
let weights = [];
let dayTotal = null;

async function loadReports() {
  const [log] = await Promise.all([api("/api/log"), loadDay(), loadRanking()]);
  const factor = {lb: {lb: 1, kg: 2.2046226218}, kg: {kg: 1, lb: 1 / 2.2046226218}}[log.unit];
  weights = log.weights.map(row => ({date: row.date, value: row.weight * factor[row.unit]}));
  weights.unit = log.unit;
  drawWeights();
  table("weight-table", weights.slice().reverse(), [
    ["Date", row => row.date], ["Weight", row => number(row.value) + " " + log.unit, "num"],
  ], "No weights logged yet.");
  table("workout-history", log.workouts.slice(-40).reverse(), workoutColumns, "No workouts logged yet.");
}

async function loadDay() {
  const date = $("report-date").value || today();
  say($("day-message"));
  try {
    const day = await api("/api/day?date=" + date);
    if (date !== ($("report-date").value || today())) return;
    dayTotal = day.total;
    const macros = day.total?.macronutrients;
    const stats = {
      Calories: energy(day.total?.calories), Protein: quantity(macros?.protein), Carbs: quantity(macros?.carbohydrate?.total),
      Fat: quantity(macros?.fat?.total), Cost: money(day.total?.price),
    };
    $("day-totals").replaceChildren(...Object.entries(stats).map(([label, value]) => {
      const tile = element("div", "");
      tile.append(element("dt", label), element("dd", value));
      return tile;
    }));
    $("day-details").hidden = !dayTotal;
    table("day-entries", day.entries, entryColumns, "No food logged on this day.");
    table("day-history", day.history, [
      ["Date", row => link(row.date, () => { $("report-date").value = row.date; loadDay(); })],
      ["Calories", row => energy(row.calories), "num"],
    ], "No food logged yet.");
  } catch (problem) {
    say($("day-message"), problem.message, true);
  }
}
$("report-date").onchange = loadDay;
$("day-details").onclick = () => showNutrients(dayTotal, dayTotal.date, "Day totals");

async function loadRanking() {
  const nutrient = $("rank-nutrient").value;
  const rows = await api("/api/ranking?nutrient=" + encodeURIComponent(nutrient));
  if (nutrient !== $("rank-nutrient").value) return;
  table("ranking", rows, [
    ["Food", row => row.name],
    ["Per dollar", row => number(row.score) + (row.unit === "%" ? "% DV" : " " + (row.unit || "")), "num"],
  ], "No foods have both this nutrient and a usable price.");
}
$("rank-nutrient").onchange = () => loadRanking().catch(problem => toast(problem.message));

function drawWeights() {
  const box = $("weight-chart");
  box.replaceChildren();
  const last = weights.at(-1);
  $("weight-summary").textContent = !last ? "No weights logged yet." : weights.length < 2 ? "Log another weight to see a trend." :
    `${number(last.value)} ${weights.unit} on ${last.date}, ${number(Math.abs(last.value - weights[0].value))} ${weights.unit} ${last.value < weights[0].value ? "less" : "more"} than ${weights[0].date}.`;
  if (weights.length < 2 || !box.clientWidth) return;

  const width = box.clientWidth, height = 220, left = 38, right = 14, top = 34, bottom = 26;
  const time = row => Date.parse(row.date);
  const start = time(weights[0]), span = time(last) - start || 1;
  const all = weights.map(row => row.value);
  const step = [1, 2, 5, 10, 20, 50, 100].find(size => (Math.max(...all) - Math.min(...all)) / size <= 4) || 200;
  const low = Math.floor(Math.min(...all) / step) * step;
  const high = Math.max(low + step, Math.ceil(Math.max(...all) / step) * step);
  const x = row => left + (time(row) - start) / span * (width - left - right);
  const y = value => top + (high - value) / (high - low) * (height - top - bottom);
  const shape = (tag, attributes, label) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (label) node.textContent = label;
    return node;
  };
  const svg = shape("svg", {role: "img", "aria-label": "Weight over time. " + $("weight-summary").textContent});
  for (let tick = low; tick <= high; tick += step) {
    svg.append(shape("line", {class: "rule", x1: left, x2: width - right, y1: y(tick), y2: y(tick)}));
    svg.append(shape("text", {x: left - 8, y: y(tick) + 4, "text-anchor": "end"}, String(tick)));
  }
  svg.append(shape("text", {x: left, y: height - 6}, weights[0].date));
  svg.append(shape("text", {x: width - right, y: height - 6, "text-anchor": "end"}, last.date));
  svg.append(shape("polyline", {class: "line", points: weights.map(row => x(row) + "," + y(row.value)).join(" ")}));
  const cursor = shape("line", {class: "rule", y1: top, y2: height - bottom, visibility: "hidden"});
  const dot = shape("circle", {class: "dot", r: 5, cx: x(last), cy: y(last.value)});
  svg.append(cursor, dot);
  const tip = element("div", "");
  tip.className = "tip";
  tip.hidden = true;
  box.append(svg, tip);
  svg.onpointermove = event => {
    const at = event.clientX - svg.getBoundingClientRect().left;
    const row = weights.reduce((best, other) => Math.abs(x(other) - at) < Math.abs(x(best) - at) ? other : best);
    cursor.setAttribute("x1", x(row));
    cursor.setAttribute("x2", x(row));
    cursor.setAttribute("visibility", "visible");
    dot.setAttribute("cx", x(row));
    dot.setAttribute("cy", y(row.value));
    tip.textContent = row.date + " · " + number(row.value) + " " + weights.unit;
    tip.hidden = false;
    tip.style.left = Math.min(Math.max(x(row), tip.offsetWidth / 2), width - tip.offsetWidth / 2) + "px";
  };
  svg.onpointerleave = () => {
    cursor.setAttribute("visibility", "hidden");
    dot.setAttribute("cx", x(last));
    dot.setAttribute("cy", y(last.value));
    tip.hidden = true;
  };
}
addEventListener("resize", () => { if (!$("view-reports").hidden) drawWeights(); });

// --- Fridge ---

async function loadFridge() {
  const meals = await api("/api/fridge");
  $("fridge-items").replaceChildren();
  if (!meals.length) $("fridge-items").append(element("p", "Your fridge is empty."));
  meals.forEach((meal, index) => {
    const card = element("section", "");
    card.className = "card";
    const left = meal.amount > 0;
    const note = element("p", left ? `${number(meal.amount)} left · ${energy(meal.calories)} · made ${meal.date}` :
      `More was eaten than stored (${number(meal.amount)}). Remove this meal to clear it.`);
    note.className = left ? "hint" : "hint message bad";
    const eat = element("form", "");
    eat.className = "fields";
    eat.innerHTML = '<label>Date<input type="date" name="date" required></label>' +
      '<label>Amount eaten<input type="number" name="amount" min="0" step="any" required></label>' +
      '<button class="primary">Eat and log</button>';
    eat.elements.date.value = today();
    eat.elements.amount.max = meal.amount;
    const message = element("p", "");
    message.className = "message";
    message.setAttribute("role", "status");
    const nutrients = link("View nutrients", () => showNutrients(meal, meal.item, "What is left"));
    const remove = link("Remove", () => {
      if (confirm(`Remove “${meal.item}” from the fridge without logging it?`)) change("/api/fridge/remove", {});
    });
    nutrients.className = remove.className = "secondary";
    const pair = element("div", "");
    pair.className = "pair";
    pair.append(nutrients, remove);
    const change = (path, extra) => run(message, [...card.querySelectorAll("button")], async () => {
      const result = await api(path, {index, item: meal.item, remaining: meal.amount, ...extra});
      await loadFridge();
      toast(result.message);
    });
    eat.onsubmit = event => {
      event.preventDefault();
      change("/api/fridge/eat", {date: eat.elements.date.value, amount: Number(eat.elements.amount.value)});
    };
    card.append(element("h2", meal.item), note);
    if (left) card.append(eat);
    card.append(message, pair);
    $("fridge-items").append(card);
  });
}

// --- Planner ---

let planReady = false;
let planItems = [];

async function loadPlanner() {
  if (planReady) return;
  for (const [key, value] of Object.entries(await api("/api/planner"))) form("plan-form")[key].value = value;
  planReady = true;
}

onSubmit("plan-form", async () => {
  const plan = await api("/api/plan", values("plan-form"));
  const sum = (rows, key) => rows.reduce((total, row) => total + (row[key] ?? 0), 0);
  const unpriced = plan.foods.filter(food => food.price == null).length;
  $("plan-summary").textContent = `Daily target ${energy(plan.target_calories)}. Already logged ${energy(sum(plan.consumed, "calories"))}. ` +
    `This plan adds ${energy(sum(plan.foods, "calories"))} for about ${money(sum(plan.foods, "price"))}` +
    (unpriced ? `, not counting ${unpriced} without a usable price.` : ".");
  table("plan-foods", plan.foods, [
    ["Food", row => row.name],
    ["Amount", row => row.amount == null ? number(row.servings, 2) + " servings" : number(row.amount) + " " + row.unit, "num"],
    ["Calories", row => energy(row.calories), "num"], ["Cost", row => money(row.price), "num"],
  ], "Nothing more is needed today.");
  planItems = plan.foods.filter(food => usable(food.name) && food.amount >= 0.1)
    .map(food => ({name: food.name, amount: Math.round(food.amount * 10) / 10}));
  $("plan-open").hidden = !planItems.length;

  const missed = plan.constraints.filter(row => !row.status.startsWith("OK"));
  $("plan-status").textContent = missed.length ?
    `No plan can meet every target with this catalog. This is the closest one: it meets ${plan.constraints.length - missed.length} of ${plan.constraints.length}.` :
    `Meets all ${plan.constraints.length} targets.`;
  const amount = value => value == null ? "—" : number(value);
  table("plan-constraints", [...missed, ...plan.constraints.filter(row => !missed.includes(row))], [
    ["Nutrient", row => `${titled(row.nutrient)} (${row.unit})`],
    ["Range", row => amount(row.lb) + " – " + amount(row.ub), "num"],
    ["Plan", row => number(Math.max(0, row.achieved) || 0), "num"],
    ["Result", row => row.status.startsWith("OK") ? "Met" : `${row.status === "BELOW MIN" ? "Low" : "High"} by ${row.off_by_pct < 1 ? "<1" : number(row.off_by_pct, 0)}%`, "num"],
  ], "No targets.");
  for (const card of document.querySelectorAll(".plan-result")) card.hidden = false;
});
$("plan-open").onclick = () => {
  const previous = items;
  const wasExample = isExample;
  location.hash = "#meal";
  render(planItems.slice());
  toast("Plan opened", () => render(previous, wasExample));
};

// --- Catalog ---

let fields = null;
let editing = null;

function listCatalog() {
  const words = normalize($("catalog-query").value.trim()).split(/\s+/);
  const found = [...catalog.values()].filter(food => words.every(word => food.search.includes(word)));
  $("catalog-count").textContent = found.length > 100 ? `Showing 100 of ${found.length}. Search to narrow the list.` : `${found.length} foods`;
  table("catalog-list", found.slice(0, 100), [
    ["Food", food => link(food.name, () => edit(food.name))],
    ["Serving", food => food.unavailable ? "Missing nutrition" : number(food.serving) + " " + food.unit, "num"],
    ["Calories", food => food.unavailable ? "—" : energy(food.calories), "num"],
  ], "No foods found.");
}
function catalogChanged() {
  $("food-names").replaceChildren(...[...catalog.keys()].map(name => new Option(name, name)));
  listCatalog();
}
document.addEventListener("catalog", catalogChanged);
if (catalog.size) catalogChanged();
$("catalog-query").oninput = listCatalog;

async function loadCatalog() {
  if (!fields) {
    fields = await api("/api/fields");
    for (const field of fields) {
      const micro = field.path[0] === "micronutrients_percent";
      const group = {fat: "Fat", carbohydrate: "Carbs"}[field.path[1]];
      const name = field.path.at(-1).replace("+ ", "");
      const label = element("label", (group ? `${group}: ${name}` : titled(name)) + (micro ? "" : ` (${field.unit})`));
      const input = element("input", "");
      input.type = "number";
      input.min = 0;
      input.step = "any";
      input.name = "nutrient:" + field.key;
      input.required = field.key === "calories";
      label.append(input);
      $(micro ? "micro-fields" : "nutrient-fields").append(label);
    }
  }
  await loadScraper();
}

function startNew() {
  editing = null;
  $("food-editor").reset();
  form("food-editor").name.readOnly = false;
  $("editor-title").textContent = "Add a food";
  $("editor-info").textContent = "Leave a nutrient blank if the label doesn’t list it.";
  say($("food-editor").querySelector(".message"));
}
startNew();
$("new-food").onclick = () => {
  startNew();
  form("food-editor").name.focus();
};

async function edit(name) {
  try {
    const food = await api("/api/food?name=" + encodeURIComponent(name));
    startNew();
    editing = name;
    const inputs = form("food-editor");
    for (const key of ["name", "price", "serving", "comparison_value", "comparison_unit"]) inputs[key].value = food[key] ?? "";
    inputs.serving_unit.value = food.serving_unit || "g";
    for (const field of fields) inputs["nutrient:" + field.key].value = food.nutrients[field.key] ?? "";
    inputs.name.readOnly = true;
    $("editor-title").textContent = "Edit food";
    $("editor-info").textContent = [
      food.breadcrumb.slice(2).join(" › "), food.product_number && "Product " + food.product_number,
      food.ingredients && "Ingredients: " + food.ingredients,
      food.matches > 1 && `${food.matches} entries share this name, so it can’t be edited here.`,
    ].filter(Boolean).join(" · ");
    $("editor-title").scrollIntoView({block: "center"});
  } catch (problem) {
    toast(problem.message);
  }
}

onSubmit("food-editor", async () => {
  const payload = {nutrients: {}};
  for (const [key, value] of Object.entries(values("food-editor"))) {
    if (key.startsWith("nutrient:")) payload.nutrients[key.slice(9)] = value;
    else payload[key] = value;
  }
  const result = await api(editing ? "/api/catalog/update" : "/api/catalog/add", payload);
  if (!editing) startNew();
  await refreshCatalog();
  return result;
});
onSubmit("units-form", async choice =>
  api("/api/catalog/units", {...values("units-form"), dry_run: choice !== "save"}));

let scraperTimer;
async function loadScraper() {
  clearTimeout(scraperTimer);
  const state = await api("/api/scraper");
  table("scraper-queue", state.queue, [
    ["Link", row => row.valid ? row.url : row.url + " (not a product link)"],
    ["", row => link("Remove", () => run($("scraper-message"), [$("scraper-start")], async () => {
      const result = await api("/api/scraper/remove", {url: row.url});
      await loadScraper();
      return result;
    })), "num"],
  ], "The queue is empty.");
  $("scraper-start").hidden = state.running;
  $("scraper-stop").hidden = !state.running;
  $("scraper-output").hidden = !state.output.length;
  $("scraper-output").textContent = state.output.join("\n");
  $("scraper-output").scrollTop = $("scraper-output").scrollHeight;
  if (state.running) scraperTimer = setTimeout(() => loadScraper().catch(() => {}), 2000);
  else if (state.exit_code) say($("scraper-message"), "The scraper stopped early. See the output below.", true);
  else if (state.exit_code === 0) say($("scraper-message"), "The scraper finished.");
}
onSubmit("scraper-form", async () => {
  const result = await api("/api/scraper/queue", values("scraper-form"));
  $("scraper-form").reset();
  await loadScraper();
  return result;
});
for (const action of ["start", "stop"]) {
  $("scraper-" + action).onclick = () => run($("scraper-message"), [$("scraper-" + action)], async () => {
    const result = await api("/api/scraper/" + action, {});
    await loadScraper();
    return result;
  });
}

showView();
