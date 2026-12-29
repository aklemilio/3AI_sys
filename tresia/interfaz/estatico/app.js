// Interfaz local de Tres IA: botón de copiar y carga de archivos de texto en un cuadro.
"use strict";

document.addEventListener("click", async (ev) => {
  const boton = ev.target.closest("[data-copiar]");
  if (!boton) return;
  const caja = document.getElementById(boton.dataset.copiar);
  if (!caja) return;
  const original = boton.textContent;
  try {
    await navigator.clipboard.writeText(caja.value);
  } catch {
    caja.select();
    document.execCommand("copy");
  }
  boton.textContent = "Copiado ✓";
  setTimeout(() => { boton.textContent = original; }, 1800);
});

document.querySelectorAll("textarea[data-archivo]").forEach((caja) => {
  const entrada = document.getElementById(caja.dataset.archivo);
  if (!entrada) return;
  entrada.addEventListener("change", () => {
    const archivo = entrada.files && entrada.files[0];
    if (!archivo) return;
    const lector = new FileReader();
    lector.onload = () => {
      caja.value = lector.result;
      const nombre = caja.form && caja.form.elements.namedItem("nombre");
      if (nombre && !nombre.value) nombre.value = archivo.name.replace(/\.[^.]+$/, "");
    };
    lector.readAsText(archivo, "utf-8");
  });
});

document.addEventListener("click", (ev) => {
  if (ev.target.closest("[data-imprimir]")) window.print();
});

// Al imprimir o exportar a PDF se abre todo lo plegado, para que no se pierda ningún detalle.
window.addEventListener("beforeprint", () => {
  document.querySelectorAll("details:not([open])").forEach((d) => {
    d.dataset.abiertoParaImprimir = "1";
    d.open = true;
  });
});
window.addEventListener("afterprint", () => {
  document.querySelectorAll("details[data-abierto-para-imprimir]").forEach((d) => {
    d.open = false;
    delete d.dataset.abiertoParaImprimir;
  });
});

// Dos formularios en la misma página (responder y ficha): enviar uno descarta lo escrito en el otro.
document.querySelectorAll("form[data-otros-cambios]").forEach((form) => {
  form.addEventListener("input", () => { form.dataset.cambiado = "1"; });
  form.addEventListener("submit", (ev) => {
    const otro = [...document.querySelectorAll("form[data-otros-cambios][data-cambiado]")].some((f) => f !== form);
    if (otro && !window.confirm("Has escrito algo en la otra parte de la página y no está guardado. ¿Enviar esto y perderlo?")) {
      ev.preventDefault();
    }
  });
});
