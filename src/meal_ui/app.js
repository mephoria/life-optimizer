"use strict";

const $ = id => document.getElementById(id);
const element = (tag, value) => {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
};
const number = (value, digits = 1) => value.toLocaleString("en-CA", { maximumFractionDigits: digits });
const energy = value => value == null ? "—" : number(value, 0) + " kcal";
const quantity = q => q?.value == null ? "—" : number(q.value) + (q.unit === "%" ? "%" : " " + (q.unit || ""));
const catalog = new Map();
const usable = name => catalog.has(name) && !catalog.get(name).unavailable;
const sample = [
  {name: "Chicken Breasts", amount: 180},
  {name: "Long Grain Brown Rice", amount: 65},
  {name: "Broccoli", amount: 100},
  {name: "Avocado", amount: 80},
];
const mealButtons = ["save-button", "details-button", "log-button", "store-button"];
let items = [];
let summary = null;
let isExample = false;
let saved = read("saved", []);
let toastTimer;

function read(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem("meal-ui:" + key)) ?? fallback;
  } catch {
    return fallback;
  }
}

function write(key, value) {
  try {
    localStorage.setItem("meal-ui:" + key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

function toast(message, undo) {
  clearTimeout(toastTimer);
  const button = $("toast").querySelector("button");
  button.hidden = !undo;
  button.onclick = () => {
    $("toast").hidden = true;
    undo();
  };
  $("toast").querySelector("span").textContent = message;
  $("toast").hidden = false;
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, undo ? 6500 : 3000);
}

function error(message = "") {
  $("error").hidden = !message;
  $("error").textContent = message;
}

const icons = [
  /\bchicken\b/i, /\brice\b/i, /\bbroccoli\b/i, /\bavocados?\b/i,
  /\btomato(es)?\b/i, /\beggs?\b/i, /\bapples?\b/i, /\bcarrots?\b/i,
  /\bbananas?\b/i, /\bspinach\b/i, /\bsalmon\b/i, /\boats?\b|oatmeal/i,
  /blueberr/i, /\bmilk\b/i, /\bbread\b/i, /\bcheese\b/i,
];

function drawPicture(node, name) {
  const index = icons.findIndex(pattern => pattern.test(name));
  if (index < 0) {
    node.innerHTML = '<svg><use href="#bowl"/></svg>';
    return;
  }
  node.dataset.icon = index;
  node.style.backgroundPosition = (index % 4) * 100 / 3 + "% " + Math.floor(index / 4) * 100 / 3 + "%";
}

// Search locally. Only selected catalog names are sent for calculation.
const query = $("query");
const matches = $("matches");
let active = -1;
let results = [];
const normalize = name => name.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");

function search() {
  $("toast").hidden = true;
  const term = normalize(query.value.trim());
  const words = term.split(/\s+/);
  if (term) {
    const rank = food => food.unavailable ? 3 : food.search === term ? 0 : food.search.startsWith(term) ? 1 : 2;
    results = [...catalog.values()].filter(food => words.every(word => food.search.includes(word)))
      .sort((a, b) => rank(a) - rank(b) || a.name.length - b.name.length);
  } else {
    results = [...sample.map(item => item.name), "Bananas, Bunch", "Eggs, Medium", "Rolled Oats", "2% Milk"]
      .filter(usable).map(name => catalog.get(name));
    if (!results.length) results = [...catalog.values()].filter(food => !food.unavailable).slice(0, 8);
  }
  $("result-label").textContent = !results.length ? "No foods found. Try a shorter name." :
    !term ? "Suggestions" : results.length > 60 ? "Top 60 matches · Type more to narrow the list" :
    results.length + (results.length === 1 ? " match" : " matches");
  results = results.slice(0, 60);
  matches.replaceChildren();
  results.forEach((food, index) => {
    const option = element("div", "");
    option.className = "food";
    option.setAttribute("role", "option");
    option.id = "food-" + index;
    option.innerHTML = '<span class="picture" aria-hidden="true"></span><div><span class="name"></span><br><small></small></div><svg><use href="#plus"/></svg>';
    option.querySelector(".name").textContent = food.name;
    option.querySelector("small").textContent = food.unavailable ? "In the catalog, but missing usable nutrition data" :
      energy(food.calories) + " per " + food.serving + " " + food.unit;
    if (food.unavailable) option.setAttribute("aria-disabled", "true");
    drawPicture(option.firstChild, food.name);
    option.onclick = () => addFood(food);
    matches.append(option);
  });
  matches.scrollTop = 0;
  active = -1;
  query.removeAttribute("aria-activedescendant");
  query.setAttribute("aria-expanded", "true");
  $("dropdown").hidden = false;
  $("reset-query").hidden = !query.value;
  document.querySelector("kbd").hidden = !!query.value;
}

function closeSearch() {
  $("dropdown").hidden = true;
  query.setAttribute("aria-expanded", "false");
  query.removeAttribute("aria-activedescendant");
}

function addFood(food) {
  if (food.unavailable) return;
  query.value = "";
  closeSearch();
  $("reset-query").hidden = true;
  document.querySelector("kbd").hidden = false;
  render([...items, {name: food.name, amount: food.serving}]);
  const input = $("ingredients").lastElementChild.querySelector("input");
  input.focus();
  input.select();
  input.scrollIntoView({block: "nearest"});
}

query.onfocus = query.oninput = query.onclick = search;
$("reset-query").onclick = () => {
  query.value = "";
  query.focus();
  search();
};
document.addEventListener("pointerdown", event => {
  if (!event.target.closest(".picker")) closeSearch();
});
document.addEventListener("focusin", event => {
  if (!event.target.closest(".picker")) closeSearch();
});
document.addEventListener("keydown", event => {
  if (event.key === "/" && !event.target.matches("input, select, textarea") && !$("view-meal").hidden && !$("modal").open) {
    event.preventDefault();
    query.focus();
  }
});
query.onkeydown = event => {
  if (event.key === "Escape" || event.key === "Tab") closeSearch();
  if (event.key === "Enter" && !$("dropdown").hidden && results.length) {
    event.preventDefault();
    addFood(results[Math.max(0, active)]);
  }
  if (!["ArrowUp", "ArrowDown"].includes(event.key)) return;
  event.preventDefault();
  if ($("dropdown").hidden) search();
  if (!results.length) return;
  matches.children[active]?.removeAttribute("aria-selected");
  active = event.key === "ArrowDown" ? (active + 1) % results.length : (active <= 0 ? results.length : active) - 1;
  const option = matches.children[active];
  option.setAttribute("aria-selected", "true");
  query.setAttribute("aria-activedescendant", option.id);
  option.scrollIntoView({block: "nearest"});
};

function render(meal, example = false) {
  $("toast").hidden = true;
  items = meal;
  isExample = example;
  $("ingredients").replaceChildren();
  $("count").textContent = items.length;
  $("table").hidden = !items.length;
  $("empty").hidden = !!items.length;
  $("clear").disabled = !items.length;
  $("clear").querySelector("span").textContent = example ? "Clear example" : "Clear all";
  items.forEach(({name, amount}, index) => {
    const row = $("row").content.firstElementChild.cloneNode(true);
    const unit = catalog.get(name)?.unit || "";
    drawPicture(row.querySelector(".picture"), name);
    row.querySelector(".name").textContent = name;
    row.querySelector(".portion span").textContent = unit;
    const input = row.querySelector("input");
    input.value = amount || "";
    input.setAttribute("aria-label", name + " amount in " + unit);
    input.onfocus = () => input.select();
    input.onkeydown = event => {
      if (event.key === "Enter") input.blur();
    };
    input.oninput = () => {
      $("toast").hidden = true;
      const value = input.value.trim().replace(",", ".");
      const amount = /^(?:\d+\.?\d*|\.\d+)$/.test(value) ? Number(value) : null;
      items[index] = {name, amount};
      isExample = false;
      $("clear").querySelector("span").textContent = "Clear all";
      update();
    };
    const remove = row.querySelector("button");
    remove.setAttribute("aria-label", "Remove " + name);
    remove.onclick = () => {
      const previous = items;
      const wasExample = isExample;
      render(items.filter((_, i) => i !== index));
      toast("Ingredient removed", () => render(previous, wasExample));
    };
    $("ingredients").append(row);
  });
  update();
}

$("clear").onclick = () => {
  const previous = items;
  const wasExample = isExample;
  render([]);
  toast("Meal cleared", () => render(previous, wasExample));
};
$("try-example").onclick = () => render(sample.slice(), true);

// The arcs visualize relative gram amounts only. All nutrition values come from Python.
function drawRing(macros) {
  const weights = macros.map(q => q?.value ?? 0);
  const sum = weights.reduce((a, b) => a + b, 0);
  $("segments").replaceChildren();
  let start = 0;
  if (!sum) return;
  const gap = weights.filter(Boolean).length > 1 ? 0.85 : 0;
  for (const weight of weights) {
    const share = weight / sum * 100;
    const space = Math.min(gap, share * 0.25);
    const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    circle.setAttribute("cx", 90);
    circle.setAttribute("cy", 90);
    circle.setAttribute("r", 79);
    circle.setAttribute("pathLength", 100);
    circle.setAttribute("stroke-dasharray", (share - space) + " 100");
    circle.setAttribute("stroke-dashoffset", -start - space / 2);
    $("segments").append(circle);
    start += share;
  }
}

function showTotals(result) {
  summary = result?.total;
  const m = summary?.macronutrients;
  const macros = [m?.protein, m?.carbohydrate?.total, m?.fat?.total];
  drawRing(macros);
  $("kcal").textContent = summary ? number(summary.calories, 0) : items.length ? "—" : "0";
  $("kcal").classList.toggle("large-total", $("kcal").textContent.length > 5);
  $("energy").textContent = energy(summary?.calories);
  $("jump").querySelector("strong").textContent = $("energy").textContent;
  const units = new Set(items.map(item => catalog.get(item.name)?.unit));
  $("amount").textContent = summary && units.size === 1 ? number(summary.amount, 2) + " " + [...units][0] : "";
  $("protein").textContent = quantity(macros[0]);
  $("carbs").textContent = quantity(macros[1]);
  $("fat").textContent = quantity(macros[2]);
  $("fiber").textContent = quantity(m?.carbohydrate?.fiber);
  $("sugars").textContent = quantity(m?.carbohydrate?.sugars);
  $("sodium").textContent = quantity(m?.sodium);
  for (const id of mealButtons) $(id).disabled = !summary;
  [...$("ingredients").children].forEach((row, i) => {
    const kcal = energy(result?.calories[i]);
    row.querySelector(".row-energy").textContent = row.querySelector("small").textContent = kcal;
  });
  $("announcement").textContent = summary ?
    [$("energy").textContent, $("protein").textContent + " protein", $("carbs").textContent + " carbs", $("fat").textContent + " fat"].join(", ") : "";
}

let version = 0;
let pending;
function update() {
  const current = ++version;
  clearTimeout(pending);
  error();
  const invalid = items.map(({amount}, index) => {
    const bad = !Number.isFinite(amount) || amount <= 0;
    $("ingredients").children[index].querySelector("input").setAttribute("aria-invalid", bad);
    return bad;
  }).some(Boolean);
  if (invalid || !items.length) {
    showTotals(null);
    if (invalid) error("Enter a positive amount for each food.");
    else write("draft", []);
    return;
  }
  for (const id of mealButtons) $(id).disabled = true;
  pending = setTimeout(async () => {
    try {
      const response = await fetch("/api/meal", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(items),
      });
      const data = await response.json();
      if (current !== version) return;
      if (!response.ok) {
        showTotals(null);
        error(data.error.startsWith("Cannot add quantities") ?
          "These foods report nutrients in incompatible units. Try a different catalog entry." : data.error);
        return;
      }
      showTotals(data);
      write("draft", isExample ? null : items);
    } catch {
      if (current !== version) return;
      showTotals(null);
      error("Could not calculate the meal. Check the local server and try again.");
    }
  }, 100);
}

new IntersectionObserver(([entry]) => {
  $("jump").hidden = entry.isIntersecting || entry.boundingClientRect.top < 0;
}).observe(document.querySelector(".overview"));

function openDialog(id, title) {
  $("toast").hidden = true;
  closeSearch();
  for (const section of ["details", "instructions", "save-form", "log-form", "store-form", "saved", "dialog-error"]) {
    $(section).hidden = section !== id;
  }
  $("dialog-title").textContent = title;
  $("modal").showModal();
  $("modal").scrollTop = 0;
}

$("help-button").onclick = () => openDialog("instructions", "How it works");
$("close").onclick = () => $("modal").close();
$("modal").onclick = event => {
  if (event.target !== $("modal")) return;
  const box = $("modal").getBoundingClientRect();
  if (event.clientX < box.left || event.clientX > box.right ||
      event.clientY < box.top || event.clientY > box.bottom) $("modal").close();
};

function nutrientGroup(title, values) {
  const list = element("dl", "");
  for (const [label, value] of Object.entries(values)) {
    if (value == null) continue;
    const row = element("div", "");
    row.append(element("dt", label), element("dd", typeof value === "string" ? value : quantity(value)));
    list.append(row);
  }
  if (list.children.length) $("details").append(element("h3", title), list);
}

function showNutrients(total, title, heading) {
  const {fat, carbohydrate, protein, sodium, potassium, cholesterol} = total.macronutrients;
  $("details").replaceChildren(element("p", "Only reported nutrients are included. Some foods have incomplete labels."));
  nutrientGroup(heading, {
    Calories: energy(total.calories), Protein: protein, Carbohydrates: carbohydrate?.total,
    Fiber: carbohydrate?.fiber, Sugars: carbohydrate?.sugars, "Other carbohydrate": carbohydrate?.other_carbohydrate,
    "Total fat": fat?.total, "Saturated fat": fat?.saturates, "Trans fat": fat?.trans,
    "Monounsaturated fat": fat?.monounsaturates, "Polyunsaturated fat": fat?.polyunsaturates,
    "Omega-3 fatty acids": fat?.omega_3_fatty_acids, Sodium: sodium, Potassium: potassium, Cholesterol: cholesterol,
  });
  const vitamins = {};
  for (const [key, value] of Object.entries(total.micronutrients_percent)) {
    const label = key.replace("vitamin_", "Vitamin ").replace(/\b[a-z]/g, letter => letter.toUpperCase());
    vitamins[label] = value;
  }
  nutrientGroup("Vitamins & minerals · % daily value", vitamins);
  openDialog("details", title);
}
$("details-button").onclick = () => showNutrients(summary, "All nutrients", "Meal totals");

$("save-button").onclick = () => {
  $("save-form").reset();
  openDialog("save-form", "Save meal");
  $("meal-name").focus();
};
$("meal-name").oninput = () => $("meal-name").setCustomValidity("");
$("save-form").onsubmit = event => {
  event.preventDefault();
  const name = $("meal-name").value.trim();
  if (!name) {
    $("meal-name").setCustomValidity("Enter a meal name.");
    $("meal-name").reportValidity();
    return;
  }
  const meal = {name, items: items.slice()};
  if (!setSaved([meal, ...saved])) return;
  $("modal").close();
  toast("Meal saved");
};

function setSaved(meals) {
  if (!write("saved", meals)) {
    $("dialog-error").hidden = false;
    $("dialog-error").textContent = "Couldn’t update saved meals. Check browser storage permissions and space.";
    return false;
  }
  saved = meals;
  return true;
}

function showSaved() {
  $("saved").replaceChildren(element("p", saved.length ?
    "Select a meal to replace your current ingredients." : "No saved meals yet. Build a meal and select Save meal to keep a copy in this browser."));
  saved.forEach((meal, index) => {
    const row = element("div", "");
    row.className = "saved-row";
    const load = element("button", "");
    load.append(element("span", meal.name), element("small", meal.items.length + (meal.items.length === 1 ? " ingredient" : " ingredients")));
    load.onclick = () => {
      const previous = items;
      const wasExample = isExample;
      $("modal").close();
      render(meal.items.slice());
      toast("Meal opened", () => render(previous, wasExample));
    };
    const remove = element("button", "");
    remove.className = "square delete";
    remove.setAttribute("aria-label", "Delete " + meal.name);
    remove.innerHTML = '<svg><use href="#trash"/></svg>';
    remove.onclick = () => {
      if (confirm('Delete “' + meal.name + '” from saved meals?') && setSaved(saved.filter((_, i) => i !== index))) showSaved();
    };
    row.append(load, remove);
    $("saved").append(row);
  });
}
$("saved-button").onclick = () => {
  showSaved();
  openDialog("saved", "Saved meals");
};

// The server rereads the catalog file when it changes, so polling picks up new foods.
let catalogTag = null;
let loading = false;
async function refreshCatalog() {
  if (loading) return;
  loading = true;
  try {
    const response = await fetch("/api/foods", {headers: catalogTag ? {"If-None-Match": catalogTag} : {}});
    if (response.status === 304) return;
    if (!response.ok) throw new Error();
    const foods = await response.json();
    const first = catalogTag === null;
    catalog.clear();
    for (const food of foods) catalog.set(food.name, {...food, search: normalize(food.name)});
    catalogTag = response.headers.get("ETag");
    document.dispatchEvent(new Event("catalog"));
    const hasSample = sample.every(item => usable(item.name));
    $("try-example").hidden = !hasSample;
    if (first) {
      const draft = read("draft", null);
      const useSample = hasSample && draft === null;
      error();
      render(useSample ? sample.slice() : draft || [], useSample);
      query.placeholder = "Search for a food to add…";
      query.disabled = false;
      return;
    }
    if (!$("dropdown").hidden) search();
    // Recalculate without rebuilding the rows, which would interrupt typing.
    items.forEach(({name}, index) => {
      const unit = catalog.get(name)?.unit || "";
      const row = $("ingredients").children[index];
      row.querySelector(".portion span").textContent = unit;
      row.querySelector("input").setAttribute("aria-label", name + " amount in " + unit);
    });
    if (items.length) update();
  } catch {
    if (catalogTag !== null) return;
    query.placeholder = "Catalog unavailable";
    error("Couldn’t load foods. Check the local server. This page will keep retrying.");
  } finally {
    loading = false;
  }
}
refreshCatalog();
setInterval(() => { if (!document.hidden) refreshCatalog(); }, 2000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshCatalog(); });
