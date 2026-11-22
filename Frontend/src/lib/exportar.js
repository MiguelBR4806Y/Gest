/** Utilidades de exportación local (sin pasar por el servidor). */

function celdaCsv(valor) {
  const texto = valor === null || valor === undefined ? "" : String(valor);
  if (/[";\n\r]/.test(texto)) {
    return `"${texto.replace(/"/g, '""')}"`;
  }
  return texto;
}

/**
 * Descarga filas como CSV con BOM y separador `;`, igual que las plantillas
 * del backend. `columnas` es una lista de `{ clave, titulo }`.
 */
export function descargarCsv(nombre, filas, columnas) {
  const encabezado = columnas.map((c) => celdaCsv(c.titulo)).join(";");
  const cuerpo = (filas || []).map((fila) =>
    columnas.map((c) => celdaCsv(typeof c.valor === "function" ? c.valor(fila) : fila[c.clave])).join(";")
  );
  const contenido = "\ufeff" + [encabezado, ...cuerpo].join("\r\n") + "\r\n";
  const blob = new Blob([contenido], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = nombre;
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
