/* =========================================================
   Mi Tienda — interacciones
   ========================================================= */
(function () {
  "use strict";

  const formatoCLP = (valor) => "$" + Math.round(valor).toLocaleString("es-CL");

  /* ---------- Galería de producto (hasta 5 imágenes) ---------- */
  const principal = document.querySelector("[data-galeria-principal]");
  if (principal) {
    const thumbs = document.querySelectorAll("[data-galeria-thumb]");
    thumbs.forEach((thumb) => {
      thumb.addEventListener("click", () => {
        principal.src = thumb.dataset.src;
        principal.alt = thumb.dataset.alt || principal.alt;
        thumbs.forEach((t) => t.classList.remove("activa"));
        thumb.classList.add("activa");
      });
    });
  }

  /* ---------- Selector de cantidad ---------- */
  document.querySelectorAll("[data-cantidad]").forEach((caja) => {
    const input = caja.querySelector("input");
    if (!input) return;
    const minimo = parseInt(input.min || "1", 10);
    const maximo = parseInt(input.max || "99", 10);
    const form = caja.closest("form");
    const auto = form && form.dataset.auto === "1";

    const aplicar = (valor) => {
      const n = Math.min(maximo, Math.max(minimo, valor));
      input.value = n;
      if (auto) form.submit();
    };

    caja.querySelectorAll("[data-menos]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.preventDefault();
        aplicar(parseInt(input.value || "1", 10) - 1);
      })
    );
    caja.querySelectorAll("[data-mas]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.preventDefault();
        aplicar(parseInt(input.value || "1", 10) + 1);
      })
    );
    input.addEventListener("change", () => {
      let n = parseInt(input.value || "1", 10);
      if (Number.isNaN(n)) n = minimo;
      input.value = Math.min(maximo, Math.max(minimo, n));
    });
  });

  /* ---------- Checkout: método de entrega y total ---------- */
  const resumen = document.querySelector("[data-checkout-resumen]");
  const radiosEntrega = document.querySelectorAll('input[name="metodo_entrega"]');
  if (resumen && radiosEntrega.length) {
    const subtotal = parseInt(resumen.dataset.subtotal || "0", 10);
    const costo = parseInt(resumen.dataset.envio || "0", 10);
    const gratisDesde = parseInt(resumen.dataset.gratisDesde || "0", 10);
    const campos = document.querySelectorAll("[data-campos-despacho]");
    const lineaEnvio = document.querySelector("[data-linea-envio]");
    const lineaTotal = document.querySelector("[data-linea-total]");

    const actualizar = () => {
      const seleccionado = document.querySelector('input[name="metodo_entrega"]:checked');
      const esRetiro = seleccionado && seleccionado.value === "retiro";
      const envio = esRetiro || (gratisDesde > 0 && subtotal >= gratisDesde) ? 0 : costo;
      campos.forEach((c) => (c.hidden = esRetiro));
      if (lineaEnvio) lineaEnvio.textContent = envio === 0 ? "Gratis" : formatoCLP(envio);
      if (lineaTotal) lineaTotal.textContent = formatoCLP(subtotal + envio);
    };

    radiosEntrega.forEach((r) => r.addEventListener("change", actualizar));
    actualizar();
  }

  /* ---------- Menú de cuenta: cerrar al hacer clic fuera ---------- */
  const cuenta = document.querySelector("[data-cuenta]");
  if (cuenta) {
    document.addEventListener("click", (e) => {
      if (cuenta.open && !cuenta.contains(e.target)) cuenta.open = false;
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") cuenta.open = false;
    });
  }

  /* ---------- Mensajes flash: se ocultan solos ---------- */
  document.querySelectorAll("[data-flash]").forEach((flash) => {
    setTimeout(() => {
      flash.style.transition = "opacity .4s ease, transform .4s ease";
      flash.style.opacity = "0";
      flash.style.transform = "translateY(-6px)";
      setTimeout(() => flash.remove(), 420);
    }, 6500);
  });

  /* ---------- Imprimir pedido ---------- */
  document.querySelectorAll("[data-imprimir]").forEach((b) =>
    b.addEventListener("click", (e) => {
      e.preventDefault();
      window.print();
    })
  );

  /* ---------- Confirmar acciones destructivas ---------- */
  document.querySelectorAll("form[data-confirmar]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (!window.confirm(form.dataset.confirmar)) e.preventDefault();
    });
  });
})();
