const CART_KEY = "mosa-cart-v2";

function loadCart() {
  try {
    const value = JSON.parse(localStorage.getItem(CART_KEY) || "[]");
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

const state = {
  mode: "text",
  category: "",
  products: [],
  currency: document.body.dataset.currency || "VND",
  cart: loadCart(),
  checkoutRequestId: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const elements = {
  grid: $("#productGrid"),
  empty: $("#emptyState"),
  title: $("#resultTitle"),
  meta: $("#resultMeta"),
  toast: $("#toast"),
  cartCount: $("#cartCount"),
  sort: $("#sortSelect"),
  cartDialog: $("#cartDialog"),
  cartItems: $("#cartItems"),
  cartTotal: $("#cartTotal"),
  checkoutForm: $("#checkoutForm"),
  checkoutResult: $("#checkoutResult"),
};

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("is-visible");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => elements.toast.classList.remove("is-visible"), 3000);
}

function formatPrice(value) {
  return new Intl.NumberFormat("vi-VN", {
    style: "currency",
    currency: state.currency,
    maximumFractionDigits: state.currency === "VND" ? 0 : 2,
  }).format(value);
}

function imageUrl(path) {
  const safe = String(path || "")
    .replace(/\\/g, "/")
    .replace(/^\/+/, "")
    .split("/")
    .map(encodeURIComponent)
    .join("/");
  return `/static/${safe}`;
}

function categoryLabel(value) {
  return {
    "but-viet": "Bút viết",
    "so-giay": "Sổ & giấy",
    "dung-cu": "Dụng cụ",
    "luu-tru": "Lưu trữ",
    "do-ban": "Đồ dùng bàn",
  }[value] || value;
}

function colorLabel(value) {
  return {
    black: "đen",
    white: "trắng",
    grey: "xám",
    red: "đỏ",
    green: "xanh lá",
    blue: "xanh dương",
    brown: "nâu",
    yellow: "vàng",
    orange: "cam",
    pink: "hồng",
    purple: "tím",
    multicolor: "nhiều màu",
  }[value] || value;
}

function colorValue(color) {
  return {
    black: "#242529",
    white: "#d8d8d2",
    grey: "#85888e",
    red: "#c91620",
    blue: "#3268a8",
    green: "#3c8b61",
    brown: "#85573d",
  }[color] || "#c91620";
}

function saveCart() {
  localStorage.setItem(CART_KEY, JSON.stringify(state.cart));
  state.checkoutRequestId = null;
  elements.cartCount.textContent = state.cart.reduce((sum, item) => sum + item.quantity, 0);
  renderCart();
}

function addToCart(product) {
  const existing = state.cart.find((item) => item.product_id === product.product_id);
  if (existing) {
    if (existing.quantity >= product.stock || existing.quantity >= 99) {
      showToast("Không thể thêm quá số lượng hiện có.");
      return;
    }
    existing.quantity += 1;
    existing.stock = product.stock;
    existing.price = product.price;
  } else {
    state.cart.push({
      product_id: product.product_id,
      product_code: product.product_code,
      name: product.name_vi || product.name,
      price: product.price,
      quantity: 1,
      stock: product.stock,
      image_path: product.image_path,
    });
  }
  saveCart();
  showToast(`Đã thêm “${product.name_vi || product.name}” vào giỏ`);
  recordInteraction(product.product_id, "cart").then(() => loadRecommendations(product.product_id)).catch(() => {});
}

function productCard(product) {
  const article = document.createElement("article");
  article.className = "product-card";
  article.innerHTML = `<div class="product-image"><img loading="lazy" width="280" height="235" alt=""><span class="product-badge"></span><div class="product-fallback" hidden>M</div></div><div class="product-info"><span class="product-category"></span><h3></h3><span class="product-brand"></span><p class="match-reason"></p><div class="product-bottom"><strong class="price"></strong><button class="add-cart" type="button" aria-label="Thêm vào giỏ hàng">＋</button></div></div>`;
  const img = article.querySelector("img");
  const fallback = article.querySelector(".product-fallback");
  img.alt = product.name_vi || product.name;
  img.src = imageUrl(product.image_path);
  img.onerror = () => {
    img.hidden = true;
    fallback.hidden = false;
    fallback.style.setProperty("--product-color", colorValue(product.color));
  };
  article.querySelector(".product-badge").textContent = product.stock > 1 ? `Còn ${product.stock}` : product.stock === 1 ? "Còn hàng" : "Tạm hết";
  article.querySelector(".product-category").textContent = categoryLabel(product.category);
  article.querySelector("h3").textContent = product.name_vi || product.name;
  const similar = document.createElement("button");
  similar.type = "button";
  similar.className = "similar-product";
  similar.textContent = "Xem sản phẩm tương tự";
  similar.addEventListener("click", () => {
    recordInteraction(product.product_id, "view").then(() => loadRecommendations(product.product_id)).catch(() => {});
    document.querySelector("#recommendationTitle").scrollIntoView({ behavior: "smooth" });
  });
  article.querySelector(".product-info").append(similar);
  const source = product.product_code.startsWith("A") ? "ADCBook · " : "";
  article.querySelector(".product-brand").textContent = `${source}${product.brand} · ${colorLabel(product.color)}`;
  article.querySelector(".match-reason").textContent = (product.match_reasons || [])[0] || (product.stock > 0 ? "Có sẵn trong catalog" : "Sản phẩm tham khảo · tạm hết hàng");
  article.querySelector(".price").textContent = formatPrice(product.price);
  const add = article.querySelector(".add-cart");
  if (product.stock <= 0) {
    add.disabled = true;
    add.textContent = "—";
    add.classList.add("out-of-stock");
  } else {
    add.addEventListener("click", () => addToCart(product));
  }
  return article;
}

function renderProducts() {
  const products = [...state.products];
  if (elements.sort.value === "price-asc") products.sort((a, b) => a.price - b.price);
  if (elements.sort.value === "price-desc") products.sort((a, b) => b.price - a.price);
  elements.grid.replaceChildren(...products.map(productCard));
  elements.empty.hidden = products.length > 0;
  elements.grid.hidden = products.length === 0;
}

function cartRow(item) {
  const row = document.createElement("article");
  row.className = "cart-line";
  row.dataset.productId = item.product_id;
  row.innerHTML = `<img alt=""><div class="cart-line__copy"><b></b><small></small><strong></strong></div><div class="quantity-control"><button type="button" data-action="decrease" aria-label="Giảm số lượng">−</button><span></span><button type="button" data-action="increase" aria-label="Tăng số lượng">＋</button></div><button class="cart-remove" type="button" data-action="remove" aria-label="Xóa khỏi giỏ">×</button>`;
  const image = row.querySelector("img");
  image.src = imageUrl(item.image_path);
  image.alt = item.name;
  row.querySelector("b").textContent = item.name;
  row.querySelector("small").textContent = item.product_code;
  row.querySelector("strong").textContent = formatPrice(item.price * item.quantity);
  row.querySelector(".quantity-control span").textContent = item.quantity;
  return row;
}

function renderCart() {
  elements.cartCount.textContent = state.cart.reduce((sum, item) => sum + item.quantity, 0);
  elements.cartItems.replaceChildren(...state.cart.map(cartRow));
  elements.cartItems.classList.toggle("is-empty", state.cart.length === 0);
  if (!state.cart.length) {
    const empty = document.createElement("p");
    empty.className = "cart-empty";
    empty.textContent = "Giỏ hàng đang trống. Hãy chọn một sản phẩm để tiếp tục.";
    elements.cartItems.append(empty);
  }
  const total = state.cart.reduce((sum, item) => sum + item.price * item.quantity, 0);
  elements.cartTotal.textContent = formatPrice(total);
  elements.checkoutForm.querySelector("button[type=submit]").disabled = state.cart.length === 0;
}

function setLoading(message = "Đang tìm sản phẩm phù hợp…") {
  elements.meta.textContent = message;
  elements.grid.setAttribute("aria-busy", "true");
}

function applyResults(data, label) {
  state.products = data.results || data.products || [];
  elements.title.textContent = label;
  elements.meta.textContent = `${state.products.length} kết quả · xử lý ${data.duration_ms ?? "—"} ms`;
  elements.grid.removeAttribute("aria-busy");
  renderProducts();
}

async function readJson(response) {
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "Yêu cầu không thành công.");
    error.data = data;
    throw error;
  }
  return data;
}

async function loadHome() {
  try {
    const data = await readJson(await fetch("/api/home", { cache: "no-store" }));
    state.currency = data.currency || state.currency;
    state.products = data.products;
    renderCategories(data.categories);
    elements.title.textContent = "Văn phòng phẩm tiếng Việt";
    elements.meta.textContent = `${data.products.length} sản phẩm dùng ảnh thật từ ADCBook`;
    renderProducts();
  } catch (error) {
    elements.meta.textContent = error.message;
    showToast(error.message);
  }
}

function renderCategories(categories) {
  const nav = $("#categoryNav");
  nav.replaceChildren();
  const all = document.createElement("button");
  all.className = "category-chip is-active";
  all.textContent = "Tất cả";
  all.dataset.category = "";
  nav.append(all, ...categories.map((item) => {
    const button = document.createElement("button");
    button.className = "category-chip";
    button.dataset.category = item.name;
    button.textContent = `${categoryLabel(item.name)} (${item.count})`;
    return button;
  }));
  if (nav.dataset.bound) return;
  nav.dataset.bound = "true";
  nav.addEventListener("click", (event) => {
    const button = event.target.closest(".category-chip");
    if (!button) return;
    state.category = button.dataset.category;
    $$(".category-chip").forEach((item) => item.classList.toggle("is-active", item === button));
    const filtered = state.category ? state.products.filter((item) => item.category === state.category) : state.products;
    elements.grid.replaceChildren(...filtered.map(productCard));
    elements.empty.hidden = filtered.length > 0;
  });
}

async function searchText(mode, query) {
  setLoading();
  const data = await readJson(await fetch(`/api/search/${mode}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, category: state.category }),
  }));
  applyResults(data, mode === "voice" ? `Kết quả giọng nói: “${query}”` : `Kết quả cho “${query}”`);
  document.querySelector("#catalog").scrollIntoView({ behavior: "smooth" });
}

$$(".mode-tab").forEach((tab) => tab.addEventListener("click", () => {
  state.mode = tab.dataset.mode;
  $$(".mode-tab").forEach((item) => {
    const active = item === tab;
    item.classList.toggle("is-active", active);
    item.setAttribute("aria-selected", active);
  });
  $$(".search-panel").forEach((panel) => panel.classList.toggle("is-active", panel.dataset.panel === state.mode));
}));

$("#textForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const query = $("#textQuery").value.trim();
  if (!query) return showToast("Hãy nhập nội dung cần tìm");
  try {
    await searchText("text", query);
  } catch (error) {
    showToast(error.message);
  }
});

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const voiceButton = $("#voiceButton");
let recognition;
if (SpeechRecognition) {
  recognition = new SpeechRecognition();
  recognition.lang = "vi-VN";
  recognition.interimResults = true;
  recognition.continuous = false;
  recognition.onstart = () => {
    voiceButton.classList.add("is-listening");
    $("#voiceStatus").textContent = "Đang nghe…";
  };
  recognition.onresult = (event) => {
    const transcript = [...event.results].map((result) => result[0].transcript).join("");
    $("#voiceTranscript").textContent = transcript;
    if (event.results[event.results.length - 1].isFinal) {
      $("#voiceQuery").value = transcript;
      $("#voiceStatus").textContent = "Kiểm tra hoặc sửa nội dung, rồi bấm tìm";
    }
  };
  recognition.onend = () => {
    voiceButton.classList.remove("is-listening");
    $("#voiceStatus").textContent = "Kiểm tra nội dung hoặc chạm micro để nói lại";
  };
  recognition.onerror = (event) => showToast(`Không nhận được giọng nói: ${event.error}`);
} else {
  $("#voiceStatus").textContent = "Trình duyệt chưa hỗ trợ nhận dạng giọng nói";
  voiceButton.disabled = true;
}
voiceButton.addEventListener("click", () => recognition?.start());
$("#voiceConfirmForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const query = $("#voiceQuery").value.trim();
  if (!query) return;
  try { await searchText("voice", query); } catch (error) { showToast(error.message); }
});

const imageInput = $("#imageInput");
const dropZone = $("#dropZone");
const preview = $("#imagePreview");
function selectImage(file) {
  if (!file) return;
  if (file.size > 8 * 1024 * 1024) return showToast("Ảnh vượt quá 8 MB");
  const transfer = new DataTransfer();
  transfer.items.add(file);
  imageInput.files = transfer.files;
  preview.src = URL.createObjectURL(file);
  preview.hidden = false;
  $("#dropIcon").hidden = true;
  dropZone.querySelector("b").textContent = file.name;
}
imageInput.addEventListener("change", () => selectImage(imageInput.files[0]));
["dragenter", "dragover"].forEach((name) => dropZone.addEventListener(name, (event) => {
  event.preventDefault();
  dropZone.classList.add("is-dragging");
}));
["dragleave", "drop"].forEach((name) => dropZone.addEventListener(name, (event) => {
  event.preventDefault();
  dropZone.classList.remove("is-dragging");
}));
dropZone.addEventListener("drop", (event) => selectImage(event.dataTransfer.files[0]));
$("#imageForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!imageInput.files[0]) return showToast("Hãy chọn một ảnh sản phẩm");
  const body = new FormData();
  body.append("image", imageInput.files[0]);
  body.append("query", $("#imageQuery").value.trim());
  body.append("category", state.category);
  setLoading("Đang phân tích màu sắc trong ảnh…");
  try {
    const data = await readJson(await fetch("/api/search/image", { method: "POST", body }));
    applyResults(data, `Kết quả ảnh · màu ${data.image_feature.color}`);
    showToast(`Đã nhận diện màu chủ đạo RGB(${data.image_feature.rgb.join(", ")})`);
    $("#catalog").scrollIntoView({ behavior: "smooth" });
  } catch (error) {
    showToast(error.message);
  }
});

elements.cartItems.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action]");
  const row = event.target.closest(".cart-line");
  if (!button || !row) return;
  const item = state.cart.find((candidate) => candidate.product_id === Number(row.dataset.productId));
  if (!item) return;
  if (button.dataset.action === "increase" && item.quantity < Math.min(item.stock, 99)) item.quantity += 1;
  if (button.dataset.action === "decrease" && item.quantity > 1) item.quantity -= 1;
  if (button.dataset.action === "remove") state.cart = state.cart.filter((candidate) => candidate !== item);
  saveCart();
});

$("#cartButton").addEventListener("click", () => {
  elements.checkoutResult.hidden = true;
  renderCart();
  if (typeof elements.cartDialog.showModal === "function") elements.cartDialog.showModal();
  else elements.cartDialog.setAttribute("open", "");
});
$("#closeCart").addEventListener("click", () => elements.cartDialog.close());

elements.checkoutForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.cart.length) return;
  const submit = elements.checkoutForm.querySelector("button[type=submit]");
  submit.disabled = true;
  submit.textContent = "Đang giữ hàng…";
  state.checkoutRequestId ||= window.crypto?.randomUUID?.() || `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  const form = new FormData(elements.checkoutForm);
  try {
    const data = await readJson(await fetch("/api/checkout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        request_id: state.checkoutRequestId,
        customer_name: form.get("customer_name"),
        contact: form.get("contact"),
        shipping_address: form.get("shipping_address"),
        payment_method: form.get("payment_method"),
        lines: state.cart.map((item) => ({
          product_id: item.product_id,
          quantity: item.quantity,
          confirmed_unit_price: item.price,
        })),
      }),
    }));
    const completedOrderId = data.order_id;
    state.cart = [];
    localStorage.removeItem(CART_KEY);
    state.checkoutRequestId = null;
    renderCart();
    elements.checkoutResult.hidden = false;
    elements.checkoutResult.replaceChildren();
    const title = document.createElement("b");
    title.textContent = "Đặt hàng thành công";
    const details = document.createElement("span");
    details.textContent = `Mã đơn ${completedOrderId} · ${formatPrice(data.total_amount)} · ${data.status}`;
    elements.checkoutResult.append(title, details);
    showToast("Đơn hàng đã được tạo và hàng đã được giữ.");
    await loadHome();
  } catch (error) {
    if (error.data?.code === "PRICE_CHANGED") {
      const item = state.cart.find((candidate) => candidate.product_id === error.data.product_id);
      if (item) item.price = error.data.current_price;
      saveCart();
    }
    showToast(error.message);
  } finally {
    submit.disabled = state.cart.length === 0;
    submit.textContent = "Xác nhận đặt hàng";
  }
});

elements.sort.addEventListener("change", renderProducts);
renderCart();
loadHome();

let recommendationContext = null;
let recommendationVersion = 0;
async function recordInteraction(product_id, kind) {
  return readJson(await fetch("/api/session/events", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({product_id, kind})}));
}
async function loadRecommendations(context = recommendationContext) {
  recommendationContext = context;
  const version = ++recommendationVersion;
  try {
    const data = await readJson(await fetch(`/api/recommendations${context ? `?product_id=${context}` : ""}`, {cache: "no-store"}));
    if (version !== recommendationVersion) return;
    $("#personalizationToggle").checked = data.personalization;
    $("#recommendationMeta").textContent = data.count ? "Gợi ý dựa trên nội dung sản phẩm và lựa chọn cá nhân hóa của bạn" : "Chưa có sản phẩm phù hợp còn hàng";
    $("#recommendationGrid").replaceChildren(...data.results.map((product) => {
      const card = productCard(product);
      if (data.personalization) {
        const dismiss = document.createElement("button");
        dismiss.type = "button";
        dismiss.className = "similar-product";
        dismiss.textContent = "Không quan tâm";
        dismiss.addEventListener("click", () => recordInteraction(product.product_id, "dismiss").then(() => loadRecommendations()).catch((error) => showToast(error.message)));
        card.querySelector(".product-info").append(dismiss);
      }
      return card;
    }));
  } catch {
    if (version !== recommendationVersion) return;
    $("#recommendationMeta").textContent = "Tạm thời chưa tải được gợi ý. Bạn vẫn có thể tìm kiếm và đặt hàng.";
    $("#recommendationGrid").replaceChildren();
  }
}
async function setPersonalization(enabled) {
  ++recommendationVersion;
  try {
    await readJson(await fetch("/api/session/preferences", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({personalization: enabled})}));
    await loadRecommendations();
  } catch (error) { showToast(error.message); }
}
$("#personalizationToggle").addEventListener("change", (event) => setPersonalization(event.target.checked));
$("#forgetSession").addEventListener("click", () => setPersonalization(false));
loadRecommendations();
