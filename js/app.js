const API_BASE = "";

function formatApiDetail(detail, status) {
  if (!detail) return `Ошибка запроса (${status})`;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
  }
  return JSON.stringify(detail);
}

async function apiFetch(url, options = {}) {
  const response = await fetch(`${API_BASE}${url}`, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const error = new Error(formatApiDetail(data?.detail, response.status));
    error.status = response.status;
    throw error;
  }

  return data;
}

function formatPrice(value) {
  return `${Number(value || 0).toLocaleString("ru-RU")} ₽`;
}

function formatRub(value) {
  return formatPrice(value);
}

function formatRoomLabel(tv) {
  if (tv.specs && tv.specs.room_label) return tv.specs.room_label;
  return `${tv.room_min}–${tv.room_max} м²`;
}

async function initExternalTip() {
  const statusEl = document.getElementById("external-api-status");
  if (!statusEl) return;

  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 3500);
    const res = await fetch("https://dummyjson.com/quotes/random", { signal: controller.signal });
    clearTimeout(timer);
    if (!res.ok) throw new Error("Network");
    const quote = await res.json();
    statusEl.textContent = `Внешний совет дня: «${quote.quote}» — ${quote.author}`;
  } catch {
    statusEl.textContent = "Совет дня (офлайн-режим): для 4K-контента комфортная дистанция — около 1,5–2 диагоналей.";
  }
}

async function initHomeFeatured() {
  const grid = document.getElementById("featured-grid");
  if (!grid) return;

  try {
    const tvs = await apiFetch("/api/tvs");
    const featured = tvs.slice(0, 6);
    if (!featured.length) {
      grid.innerHTML = `<p class="meta">В базе пока нет моделей.</p>`;
      return;
    }

    grid.innerHTML = featured
      .map(
        (tv) => `
          <article class="card">
            <img src="${tv.image}" alt="${tv.title}">
            <div class="card-body">
              <h2>${tv.title}</h2>
              <p class="meta">${tv.diagonal}" · ${formatRoomLabel(tv)} · ${tv.resolution}</p>
              <p class="price">${formatPrice(tv.price)}</p>
              <div class="card-actions">
                <a class="btn btn-secondary" href="product.html?id=${encodeURIComponent(tv.id)}">Подробнее</a>
              </div>
            </div>
          </article>
        `
      )
      .join("");
  } catch (err) {
    grid.innerHTML = `<p class="meta">Не удалось загрузить подборку: ${err.message}</p>`;
  }
}

async function initCatalog() {
  const grid = document.getElementById("catalog-grid");
  if (!grid) return;

  const diagSelect = document.getElementById("diagonal-filter");
  const roomSelect = document.getElementById("room-filter");
  const sortSelect = document.getElementById("sort-select");
  const resetBtn = document.getElementById("reset-filters");
  const toastEl = document.getElementById("cart-toast");

  async function loadAndRender() {
    const params = new URLSearchParams();
    if (diagSelect && diagSelect.value) params.set("diagonal", diagSelect.value);
    if (roomSelect && roomSelect.value) params.set("room_area", roomSelect.value);
    if (sortSelect && sortSelect.value && sortSelect.value !== "default") {
      params.set("sort", sortSelect.value);
    }

    grid.innerHTML = `<p class="meta">Загрузка каталога из базы...</p>`;
    try {
      const query = params.toString() ? `?${params.toString()}` : "";
      const tvs = await apiFetch(`/api/tvs${query}`);

      if (!tvs.length) {
        grid.innerHTML = `<p class="meta">Под выбранные параметры модели не найдены.</p>`;
        return;
      }

      grid.innerHTML = tvs
        .map(
          (tv) => `
            <article class="card">
              <img src="${tv.image}" alt="${tv.title}">
              <div class="card-body">
                <h2>${tv.title}</h2>
                <p class="meta">${tv.diagonal}" · ${formatRoomLabel(tv)} · ${tv.resolution}</p>
                <p class="price">${formatPrice(tv.price)}</p>
                <div class="card-actions">
                  <a class="btn btn-secondary" href="product.html?id=${encodeURIComponent(tv.id)}">Подробнее</a>
                  <button class="btn" type="button" data-add-tv="${tv.id}">В корзину</button>
                </div>
              </div>
            </article>
          `
        )
        .join("");
    } catch (err) {
      grid.innerHTML = `<p class="meta">Ошибка загрузки каталога: ${err.message}</p>`;
    }
  }

  diagSelect?.addEventListener("change", loadAndRender);
  roomSelect?.addEventListener("change", loadAndRender);
  sortSelect?.addEventListener("change", loadAndRender);

  resetBtn?.addEventListener("click", () => {
    if (diagSelect) diagSelect.value = "";
    if (roomSelect) roomSelect.value = "";
    if (sortSelect) sortSelect.value = "default";
    loadAndRender();
  });

  grid.addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-add-tv]");
    if (!btn) return;
    const tvId = btn.getAttribute("data-add-tv");

    try {
      const cart = await apiFetch("/api/cart/items", {
        method: "POST",
        body: JSON.stringify({ tv_id: tvId, quantity: 1 }),
      });
      if (toastEl) {
        toastEl.textContent = `Добавлено в корзину. Всего позиций: ${cart.total_count}`;
      }
    } catch (err) {
      if (toastEl) {
        toastEl.textContent =
          err.status === 401
            ? "Войдите в аккаунт на странице «Корзина», чтобы сохранять корзину в базе."
            : err.message;
      }
    }
  });

  await loadAndRender();
}

async function initProductPage() {
  const titleEl = document.getElementById("product-title");
  if (!titleEl) return;

  const params = new URLSearchParams(window.location.search);
  const tvId = params.get("id") || "kinetix-50";

  const imgEl = document.getElementById("product-img");
  const priceEl = document.getElementById("product-price");
  const descEl = document.getElementById("product-desc");
  const specsEl = document.getElementById("product-specs");
  const addBtn = document.getElementById("add-product-to-cart");
  const statusEl = document.getElementById("product-status");

  let currentTvId = tvId;

  try {
    const tv = await apiFetch(`/api/tvs/${encodeURIComponent(tvId)}`);
    currentTvId = tv.id;

    document.title = `ТВ-Подбор — ${tv.title}`;
    if (imgEl) {
      imgEl.src = tv.image;
      imgEl.alt = `Телевизор ${tv.title}`;
    }
    titleEl.textContent = tv.title;
    if (priceEl) priceEl.textContent = formatPrice(tv.price);
    if (descEl) descEl.textContent = tv.description;

    if (specsEl) {
      const specs = tv.specs || {};
      const rows = [
        ["Диагональ", `${tv.diagonal} дюймов`],
        ["Разрешение", tv.resolution],
        ["Рекомендуемая комната", formatRoomLabel(tv)],
        ["Частота обновления", specs.refresh_rate || "60 Гц"],
        ["Разъёмы", specs.ports || "HDMI, USB, Wi-Fi"],
      ];
      specsEl.innerHTML = rows
        .map(([label, val]) => `<tr><th>${label}</th><td>${val}</td></tr>`)
        .join("");
    }
  } catch (err) {
    if (statusEl) statusEl.textContent = `Не удалось загрузить товар: ${err.message}`;
  }

  addBtn?.addEventListener("click", async () => {
    try {
      const cart = await apiFetch("/api/cart/items", {
        method: "POST",
        body: JSON.stringify({ tv_id: currentTvId, quantity: 1 }),
      });
      if (statusEl) {
        statusEl.textContent = `Добавлено в корзину (в корзине шт.: ${cart.total_count}).`;
      }
    } catch (err) {
      if (statusEl) {
        statusEl.textContent =
          err.status === 401
            ? "Сначала войдите в аккаунт на странице «Корзина»."
            : err.message;
      }
    }
  });
}

async function initAuthAndCart() {
  const authStatusEl = document.getElementById("auth-status");
  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");
  const logoutBtn = document.getElementById("logout-btn");
  const cartBody = document.getElementById("cart-body");
  const cartTotalEl = document.getElementById("cart-total");
  const cartCountEl = document.getElementById("cart-count");

  if (!authStatusEl && !cartBody) return;

  async function renderCart() {
    if (!cartBody) return;
    try {
      const cart = await apiFetch("/api/cart");
      if (!cart.items.length) {
        cartBody.innerHTML = `<tr><td colspan="6">Корзина пуста. Добавьте модель из каталога.</td></tr>`;
      } else {
        cartBody.innerHTML = cart.items
          .map(
            (item) => `
              <tr>
                <td>${item.title}</td>
                <td>${item.diagonal}" · ${item.room_min}–${item.room_max} м²</td>
                <td>${formatPrice(item.price)}</td>
                <td>
                  <button class="btn btn-secondary" type="button" data-qty="${item.tv_id}" data-delta="-1">−</button>
                  <span style="margin: 0 8px;">${item.quantity}</span>
                  <button class="btn btn-secondary" type="button" data-qty="${item.tv_id}" data-delta="1">+</button>
                </td>
                <td>${formatPrice(item.subtotal)}</td>
                <td>
                  <button class="btn btn-secondary" type="button" data-remove="${item.tv_id}">Удалить</button>
                </td>
              </tr>
            `
          )
          .join("");
      }

      if (cartTotalEl) cartTotalEl.textContent = formatPrice(cart.total_price);
      if (cartCountEl) cartCountEl.textContent = String(cart.total_count);
    } catch {
      cartBody.innerHTML = `<tr><td colspan="6">Войдите в аккаунт, чтобы увидеть и сохранить корзину в базе данных.</td></tr>`;
      if (cartTotalEl) cartTotalEl.textContent = formatPrice(0);
      if (cartCountEl) cartCountEl.textContent = "0";
    }
  }

  async function refreshMe() {
    if (!authStatusEl) return;
    try {
      const user = await apiFetch("/api/auth/me");
      authStatusEl.textContent = `Вы вошли как: ${user.name} (${user.email})`;
      if (logoutBtn) logoutBtn.hidden = false;
      await renderCart();
    } catch {
      authStatusEl.textContent = "Вы не авторизованы. Войдите или зарегистрируйтесь.";
      if (logoutBtn) logoutBtn.hidden = true;
      await renderCart();
    }
  }

  loginForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const formData = new FormData(loginForm);
    try {
      await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: formData.get("email"),
          password: formData.get("password"),
        }),
      });
      loginForm.reset();
      await refreshMe();
      if (typeof window.refreshOrdersHistory === "function") {
        await window.refreshOrdersHistory();
      }
    } catch (err) {
      if (authStatusEl) authStatusEl.textContent = `Ошибка входа: ${err.message}`;
    }
  });

  registerForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const formData = new FormData(registerForm);
    try {
      await apiFetch("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          name: formData.get("name"),
          email: formData.get("email"),
          password: formData.get("password"),
        }),
      });
      registerForm.reset();
      await refreshMe();
      if (typeof window.refreshOrdersHistory === "function") {
        await window.refreshOrdersHistory();
      }
    } catch (err) {
      if (authStatusEl) authStatusEl.textContent = `Ошибка регистрации: ${err.message}`;
    }
  });

  logoutBtn?.addEventListener("click", async () => {
    await apiFetch("/api/auth/logout", { method: "POST" });
    await refreshMe();
    if (typeof window.refreshOrdersHistory === "function") {
      await window.refreshOrdersHistory();
    }
  });

  cartBody?.addEventListener("click", async (e) => {
    const qtyBtn = e.target.closest("[data-qty]");
    const removeBtn = e.target.closest("[data-remove]");

    try {
      if (qtyBtn) {
        const tvId = qtyBtn.getAttribute("data-qty");
        const delta = Number(qtyBtn.getAttribute("data-delta"));
        const currentCart = await apiFetch("/api/cart");
        const existing = currentCart.items.find((i) => i.tv_id === tvId);
        if (!existing) return;
        const nextQty = existing.quantity + delta;
        await apiFetch(`/api/cart/items/${encodeURIComponent(tvId)}`, {
          method: "PATCH",
          body: JSON.stringify({ quantity: Math.max(0, nextQty) }),
        });
        await renderCart();
      } else if (removeBtn) {
        const tvId = removeBtn.getAttribute("data-remove");
        await apiFetch(`/api/cart/items/${encodeURIComponent(tvId)}`, {
          method: "DELETE",
        });
        await renderCart();
      }
    } catch (err) {
      if (authStatusEl) authStatusEl.textContent = `Ошибка обновления корзины: ${err.message}`;
    }
  });

  window.refreshCartView = renderCart;
  await refreshMe();
}

function initFeedbackForm() {
  const form = document.getElementById("feedback-form");
  const statusEl = document.getElementById("feedback-status");
  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const formData = new FormData(form);
    try {
      const res = await apiFetch("/api/feedback", {
        method: "POST",
        body: JSON.stringify({
          name: formData.get("name"),
          email: formData.get("email"),
          message: formData.get("message"),
        }),
      });
      form.reset();
      if (statusEl) {
        statusEl.textContent = `Сообщение сохранено в базе (№ ${res.id}).`;
      }
    } catch (err) {
      if (statusEl) {
        statusEl.textContent = `Не удалось отправить: ${err.message}`;
      }
    }
  });
}

async function initCheckoutAndOrders() {
  const form = document.getElementById("checkout-form");
  const ordersBox = document.getElementById("orders-history");
  const statusEl = document.getElementById("checkout-status");
  if (!form && !ordersBox) return;

  async function renderOrders() {
    if (!ordersBox) return;
    try {
      const orders = await apiFetch("/api/orders");
      if (!orders.length) {
        ordersBox.innerHTML = '<p class="meta">Заказов пока нет.</p>';
        return;
      }
      ordersBox.innerHTML = orders
        .map(
          (o) => `
          <article class="card">
            <h3>Заказ #${o.id} · ${o.status}</h3>
            <p class="meta">${o.customer_name} — ${o.delivery_address}</p>
            <p class="price">${formatRub(o.total_price)}</p>
          </article>
        `
        )
        .join("");
    } catch {
      ordersBox.innerHTML = '<p class="meta">Войдите в аккаунт, чтобы увидеть историю заказов.</p>';
    }
  }

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const customer_name = form.elements.customer_name.value.trim();
    const delivery_address = form.elements.delivery_address.value.trim();

    try {
      const order = await apiFetch("/api/orders", {
        method: "POST",
        body: JSON.stringify({ customer_name, delivery_address }),
      });
      if (statusEl) {
        statusEl.textContent = `Заказ #${order.id} оформлен на сумму ${formatRub(order.total_price)}.`;
      }
      form.reset();
      if (typeof window.refreshCartView === "function") await window.refreshCartView();
      await renderOrders();
    } catch (err) {
      if (statusEl) statusEl.textContent = `Ошибка: ${err.message}`;
    }
  });

  window.refreshOrdersHistory = renderOrders;
  await renderOrders();
}

document.addEventListener("DOMContentLoaded", async () => {
  await initExternalTip();
  await initHomeFeatured();
  await initCatalog();
  await initProductPage();
  await initAuthAndCart();
  initFeedbackForm();
  await initCheckoutAndOrders();
});