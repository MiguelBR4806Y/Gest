import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle, CheckCircle2, ClipboardCheck, Download, FileDown, FileUp, Plus,
  Receipt, ShieldCheck, Truck, UploadCloud, XCircle,
} from "lucide-react";

import Modal from "../components/Modal";
import { Button } from "../components/ui/Button";
import { Card, CardHeader, EmptyState, StatCard } from "../components/ui/Card";
import { Checkbox, Field, Input, Select, Textarea } from "../components/ui/Field";
import { Spinner } from "../components/ui/Feedback";
import { useToast } from "../context/ToastContext";
import { api, fmtMoney } from "../lib/api";
import { descargarCsv } from "../lib/exportar";

const VACIO_PROVEEDOR = { nombre: "", contacto: "", email: "", telefono: "" };
const hoy = () => new Date().toISOString().slice(0, 10);

function claveIdempotencia() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return `rec-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export default function RecepcionesPage() {
  const { toast } = useToast();
  const [params] = useSearchParams();

  const [proveedores, setProveedores] = useState([]);
  const [proveedorId, setProveedorId] = useState(params.get("proveedor") || "");
  const [nuevoProveedor, setNuevoProveedor] = useState(false);
  const [datosProveedor, setDatosProveedor] = useState(VACIO_PROVEEDOR);

  const [archivo, setArchivo] = useState(null);
  const [clave, setClave] = useState("");
  const [permitirNuevas, setPermitirNuevas] = useState(false);
  const [actualizarPrecios, setActualizarPrecios] = useState(true);
  const [nota, setNota] = useState("");

  const [informe, setInforme] = useState(null);
  const [verificando, setVerificando] = useState(false);
  const [confirmarAbierto, setConfirmarAbierto] = useState(false);
  const [confirmando, setConfirmando] = useState(false);
  const [resultado, setResultado] = useState(null);
  const [tab, setTab] = useState("validas");
  const [arrastrando, setArrastrando] = useState(false);

  const cargarProveedores = useCallback(async () => {
    try {
      const data = await api.get("/proveedores/");
      setProveedores(Array.isArray(data) ? data : []);
    } catch (e) {
      toast(e.message, "error");
    }
  }, [toast]);

  useEffect(() => {
    cargarProveedores();
  }, [cargarProveedores]);

  const reporte = resultado
    ? { fallidas: resultado.fallidas, advertencias: resultado.advertencias, resumen: resultado.resumen }
    : informe;

  const proveedorElegido = useMemo(
    () => proveedores.find((p) => String(p.id) === String(proveedorId)),
    [proveedores, proveedorId]
  );

  function elegirArchivo(file) {
    if (!file) return;
    if (!/\.csv$/i.test(file.name)) {
      toast("El archivo debe ser un CSV", "error");
      return;
    }
    setArchivo(file);
    setClave(claveIdempotencia());
    setInforme(null);
    setResultado(null);
    setTab("validas");
  }

  function limpiar() {
    setArchivo(null);
    setClave("");
    setInforme(null);
    setResultado(null);
    setNota("");
  }

  function proveedorValido() {
    if (nuevoProveedor) return datosProveedor.nombre.trim().length >= 2;
    return Boolean(proveedorId);
  }

  async function verificar() {
    if (!archivo) {
      toast("Sube el CSV del proveedor", "info");
      return;
    }
    if (!proveedorValido()) {
      toast("Elige un proveedor o escribe su nombre", "error");
      return;
    }
    setVerificando(true);
    try {
      const fd = new FormData();
      fd.append("archivo", archivo);
      if (!nuevoProveedor && proveedorId) fd.append("proveedor_id", proveedorId);
      fd.append("permitir_nuevas_categorias", String(permitirNuevas));
      fd.append("actualizar_precios", String(actualizarPrecios));

      const data = await api.postForm("/recepciones/verificar", fd);
      setInforme(data);
      setResultado(null);
      setTab(data.resumen.validas > 0 ? "validas" : "fallidas");
      toast(
        `${data.resumen.validas} válidas y ${data.resumen.fallidas} fallidas`,
        data.resumen.fallidas ? "info" : "success"
      );
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setVerificando(false);
    }
  }

  async function confirmar() {
    if (!archivo || !informe) return;
    setConfirmando(true);
    try {
      const fd = new FormData();
      fd.append("archivo", archivo);
      if (!nuevoProveedor && proveedorId) fd.append("proveedor_id", proveedorId);
      if (nuevoProveedor) {
        fd.append("proveedor_nombre", datosProveedor.nombre);
        fd.append("proveedor_contacto", datosProveedor.contacto);
        fd.append("proveedor_email", datosProveedor.email);
        fd.append("proveedor_telefono", datosProveedor.telefono);
      }
      fd.append("permitir_nuevas_categorias", String(permitirNuevas));
      fd.append("actualizar_precios", String(actualizarPrecios));
      if (nota.trim()) fd.append("nota", nota.trim());

      const data = await api.postForm("/recepciones/confirmar", fd, {
        headers: { "Idempotency-Key": clave },
      });
      setResultado(data);
      setConfirmarAbierto(false);
      toast(`Compra ${data.compra.numero} cargada con ${data.cargados} producto(s)`, "success");
      cargarProveedores();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setConfirmando(false);
    }
  }

  function descargarReporte() {
    const fallidas = reporte?.fallidas || [];
    if (!fallidas.length) {
      toast("No hay filas fallidas que reportar", "info");
      return;
    }
    descargarCsv(`recepcion_fallidas_${hoy()}.csv`, fallidas, [
      { clave: "fila", titulo: "Fila" },
      { clave: "nombre", titulo: "Producto" },
      { clave: "campo", titulo: "Campo" },
      { clave: "valor", titulo: "Valor recibido" },
      { clave: "motivo", titulo: "Motivo" },
      { clave: "sugerencia", titulo: "Sugerencia" },
    ]);
  }

  async function descargarEtiquetas() {
    if (!resultado?.productos_aceptados?.length) {
      toast("No hay productos cargados para etiquetar", "info");
      return;
    }
    try {
      await api.descargarPost(
        "/etiquetas/generar",
        { modo: "productos", producto_ids: resultado.productos_aceptados, cantidades: {} },
        `etiquetas_recepcion_${hoy()}.pdf`
      );
      toast("Etiquetas de lo recibido generadas");
    } catch (e) {
      toast(e.message, "error");
    }
  }

  const resumen = reporte?.resumen;

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="page-header">
        <div>
          <h1>Recepción de proveedores</h1>
          <p>Verifica lo que llega, carga solo lo correcto y deja constancia de lo fallido</p>
        </div>
        <Button variant="secondary" icon={Download} onClick={() => api.descargar("/recepciones/plantilla", "recepcion_proveedor.csv")}>
          Plantilla CSV
        </Button>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[1fr_1.35fr] gap-6 items-start">
        <div className="space-y-4">
          <Card className="overflow-hidden">
            <CardHeader icon={Truck} title="1. Proveedor" subtitle="Quién manda la mercancía" />
            <div className="p-5 space-y-4">
              <div className="flex gap-2">
                <Button
                  variant={nuevoProveedor ? "secondary" : "primary"}
                  size="sm"
                  onClick={() => setNuevoProveedor(false)}
                >
                  Existente
                </Button>
                <Button
                  variant={nuevoProveedor ? "primary" : "secondary"}
                  size="sm"
                  icon={Plus}
                  onClick={() => setNuevoProveedor(true)}
                >
                  Nuevo proveedor
                </Button>
              </div>

              {nuevoProveedor ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="sm:col-span-2">
                    <Field label="Nombre" required>
                      <Input
                        value={datosProveedor.nombre}
                        onChange={(e) => setDatosProveedor({ ...datosProveedor, nombre: e.target.value })}
                        placeholder="Distribuidora del Norte"
                      />
                    </Field>
                  </div>
                  <Field label="Contacto">
                    <Input
                      value={datosProveedor.contacto}
                      onChange={(e) => setDatosProveedor({ ...datosProveedor, contacto: e.target.value })}
                    />
                  </Field>
                  <Field label="Teléfono">
                    <Input
                      value={datosProveedor.telefono}
                      onChange={(e) => setDatosProveedor({ ...datosProveedor, telefono: e.target.value })}
                    />
                  </Field>
                  <div className="sm:col-span-2">
                    <Field label="Correo">
                      <Input
                        type="email"
                        value={datosProveedor.email}
                        onChange={(e) => setDatosProveedor({ ...datosProveedor, email: e.target.value })}
                      />
                    </Field>
                  </div>
                </div>
              ) : (
                <Field label="Proveedor registrado" required hint="El producto y la compra quedarán ligados a este proveedor.">
                  <Select value={proveedorId} onChange={(e) => setProveedorId(e.target.value)}>
                    <option value="">Elige un proveedor…</option>
                    {proveedores.filter((p) => p.activo).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.nombre}
                      </option>
                    ))}
                  </Select>
                </Field>
              )}
            </div>
          </Card>

          <Card className="overflow-hidden">
            <CardHeader icon={FileUp} title="2. Archivo del proveedor" subtitle="CSV con lo que realmente llegó" />
            <div className="p-5 space-y-4">
              <label
                htmlFor="recepcion-archivo"
                onDragOver={(e) => { e.preventDefault(); setArrastrando(true); }}
                onDragLeave={() => setArrastrando(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setArrastrando(false);
                  elegirArchivo(e.dataTransfer.files?.[0]);
                }}
                className={`dropzone ${arrastrando ? "dropzone-active" : ""}`}
              >
                <UploadCloud size={26} className="text-brand-600 dark:text-brand-300" aria-hidden="true" />
                <span className="text-sm font-medium text-content">
                  {archivo ? archivo.name : "Arrastra el CSV o haz clic para elegirlo"}
                </span>
                <span className="text-xs text-content-subtle">
                  {archivo ? `${(archivo.size / 1024).toFixed(1)} KB` : "Máximo 5 MB · separador ; o ,"}
                </span>
                <input
                  id="recepcion-archivo"
                  type="file"
                  accept=".csv,text/csv"
                  className="sr-only"
                  onChange={(e) => elegirArchivo(e.target.files?.[0])}
                />
              </label>

              <div className="space-y-2.5">
                <Checkbox
                  label="Permitir categorías nuevas"
                  checked={permitirNuevas}
                  onChange={(e) => setPermitirNuevas(e.target.checked)}
                />
                <Checkbox
                  label="Actualizar precios de productos existentes"
                  checked={actualizarPrecios}
                  onChange={(e) => setActualizarPrecios(e.target.checked)}
                />
              </div>

              <Field label="Referencia / factura del proveedor" hint="Se guarda en la compra para control interno.">
                <Input
                  value={nota}
                  onChange={(e) => setNota(e.target.value)}
                  placeholder="Factura 001-2026-000123"
                  maxLength={300}
                />
              </Field>

              <div className="flex gap-2">
                <Button icon={ShieldCheck} onClick={verificar} loading={verificando} disabled={!archivo}>
                  Verificar archivo
                </Button>
                {archivo && (
                  <Button variant="ghost" onClick={limpiar}>
                    Quitar
                  </Button>
                )}
              </div>
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          {!reporte ? (
            <Card>
              <EmptyState
                icon={ClipboardCheck}
                title="Aún no hay nada verificado"
                text="Elige el proveedor y sube su CSV. Aquí verás lo válido, lo fallido y el total de la compra antes de cargar nada."
              />
            </Card>
          ) : (
            <>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                <StatCard icon={CheckCircle2} label="Válidas" value={resumen.validas} tono="green" />
                <StatCard icon={XCircle} label="Fallidas" value={resumen.fallidas} tono="red" />
                <StatCard icon={Plus} label="Nuevos" value={resumen.nuevos} />
                <StatCard icon={Receipt} label="Total" value={fmtMoney(resumen.total_compra)} tono="yellow" />
              </div>

              {resultado && (
                <Card className="p-5 border-secondary-500/30 bg-secondary-500/5 space-y-3">
                  <div className="flex items-start gap-3">
                    <CheckCircle2 size={22} className="text-secondary-600 dark:text-secondary-400 shrink-0" aria-hidden="true" />
                    <div>
                      <p className="font-semibold text-content">Recepción cargada</p>
                      <p className="text-sm text-content-muted">
                        Compra <span className="font-mono">{resultado.compra.numero}</span> por{" "}
                        {fmtMoney(resultado.compra.total)} · {resultado.cargados} producto(s) · proveedor{" "}
                        {resultado.proveedor.nombre}
                      </p>
                      {resultado.fallidas.length > 0 && (
                        <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                          {resultado.fallidas.length} fila(s) fallidas no se cargaron.
                        </p>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" icon={FileDown} onClick={descargarEtiquetas}>
                      Etiquetas de lo recibido
                    </Button>
                    <Button size="sm" variant="secondary" icon={Download} onClick={descargarReporte}>
                      Reporte de fallidas
                    </Button>
                  </div>
                </Card>
              )}

              <Card className="overflow-hidden">
                <CardHeader
                  title="Resultado de la verificación"
                  subtitle={`${resumen.total_filas} fila(s) leídas · las fallidas no se cargan`}
                  action={
                    <div className="flex gap-2">
                      <Button size="sm" variant="secondary" icon={Download} onClick={descargarReporte}>
                        Reporte
                      </Button>
                      {!resultado && (
                        <Button
                          size="sm"
                          icon={ShieldCheck}
                          onClick={() => setConfirmarAbierto(true)}
                          disabled={resumen.validas === 0}
                        >
                          Cargar {resumen.validas}
                        </Button>
                      )}
                    </div>
                  }
                />

                <div className="px-4 pt-4">
                  <div className="segmented">
                    <button
                      type="button"
                      className={`segment ${tab === "validas" ? "segment-active" : ""}`}
                      onClick={() => setTab("validas")}
                    >
                      Válidas ({informe?.validas.length ?? resultado?.cargados ?? 0})
                    </button>
                    <button
                      type="button"
                      className={`segment ${tab === "fallidas" ? "segment-active" : ""}`}
                      onClick={() => setTab("fallidas")}
                    >
                      Fallidas ({reporte.fallidas.length})
                    </button>
                  </div>
                </div>

                {tab === "validas" ? (
                  informe?.validas?.length ? (
                    <div className="overflow-x-auto max-h-[52vh] overflow-y-auto mt-3">
                      <table className="w-full">
                        <thead className="table-sticky">
                          <tr>
                            <th className="th">Fila</th>
                            <th className="th">Producto</th>
                            <th className="th hidden md:table-cell">Categoría</th>
                            <th className="th text-right">Cant.</th>
                            <th className="th text-right hidden sm:table-cell">Costo</th>
                            <th className="th text-right">Precio</th>
                            <th className="th">Acción</th>
                          </tr>
                        </thead>
                        <tbody>
                          {informe.validas.map((item) => (
                            <tr key={item.fila} className="table-row">
                              <td className="td text-content-subtle tabular">{item.fila}</td>
                              <td className="td">
                                <p className="font-medium">{item.nombre}</p>
                                <p className="text-xs text-content-subtle font-mono">
                                  {item.codigo_barras || "código interno"}
                                </p>
                              </td>
                              <td className="td hidden md:table-cell">{item.categoria}</td>
                              <td className="td text-right tabular">{item.cantidad}</td>
                              <td className="td text-right tabular hidden sm:table-cell">{fmtMoney(item.costo)}</td>
                              <td className="td text-right tabular">{fmtMoney(item.precio)}</td>
                              <td className="td">
                                <span className={item.accion === "crear" ? "badge-green" : "badge-blue"}>
                                  {item.accion}
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <EmptyState
                      icon={CheckCircle2}
                      title={resultado ? "Sin detalle previo" : "Sin filas válidas"}
                      text={resultado ? "La carga ya se realizó. Revisa el resultado arriba." : "Corrige el archivo y vuelve a verificar."}
                    />
                  )
                ) : reporte.fallidas.length ? (
                  <div className="overflow-x-auto max-h-[52vh] overflow-y-auto mt-3">
                    <table className="w-full">
                      <thead className="table-sticky">
                        <tr>
                          <th className="th">Fila</th>
                          <th className="th">Producto</th>
                          <th className="th">Campo</th>
                          <th className="th hidden sm:table-cell">Valor</th>
                          <th className="th">Motivo</th>
                        </tr>
                      </thead>
                      <tbody>
                        {reporte.fallidas.map((item, i) => (
                          <tr key={`${item.fila}-${i}`} className="table-row">
                            <td className="td text-content-subtle tabular">{item.fila}</td>
                            <td className="td font-medium">{item.nombre || "—"}</td>
                            <td className="td">
                              <span className="badge-neutral">{item.campo}</span>
                            </td>
                            <td className="td hidden sm:table-cell text-content-muted">{item.valor || "—"}</td>
                            <td className="td">
                              <p className="text-red-600 dark:text-red-400">{item.motivo}</p>
                              {item.sugerencia && (
                                <p className="text-xs text-content-subtle mt-0.5">{item.sugerencia}</p>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <EmptyState icon={CheckCircle2} title="Ninguna fila falló" text="Todo lo recibido calza con el catálogo y las reglas." />
                )}
              </Card>

              {reporte.advertencias?.length > 0 && (
                <Card className="p-4 border-accent-500/30 bg-accent-500/5">
                  <p className="text-sm font-semibold text-content flex items-center gap-2 mb-2">
                    <AlertTriangle size={15} className="text-accent-600 dark:text-accent-400" aria-hidden="true" />
                    Advertencias ({reporte.advertencias.length})
                  </p>
                  <ul className="space-y-1.5 max-h-40 overflow-y-auto">
                    {reporte.advertencias.map((a, i) => (
                      <li key={i} className="text-xs text-content-muted">
                        <span className="font-medium text-content">Fila {a.fila}:</span> {a.motivo}
                      </li>
                    ))}
                  </ul>
                </Card>
              )}
            </>
          )}
        </div>
      </div>

      <Modal
        open={confirmarAbierto}
        onClose={() => setConfirmarAbierto(false)}
        title="Cargar mercancía al inventario"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmarAbierto(false)} disabled={confirmando}>
              Cancelar
            </Button>
            <Button onClick={confirmar} loading={confirmando}>
              Confirmar y cargar
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-sm text-content-muted">
          <p>
            Se cargarán <strong className="text-content">{resumen?.validas ?? 0}</strong> producto(s) al inventario,
            se sumará el stock y se creará la compra por{" "}
            <strong className="text-content">{fmtMoney(resumen?.total_compra ?? 0)}</strong>.
          </p>
          <p>
            Proveedor: <strong className="text-content">{nuevoProveedor ? datosProveedor.nombre : proveedorElegido?.nombre || "—"}</strong>
          </p>
          <p className="rounded-lg border border-red-500/30 bg-red-500/5 p-3 text-xs text-red-600 dark:text-red-400">
            {resumen?.fallidas ?? 0} fila(s) fallidas no se cargarán. Podrás descargar el reporte después.
          </p>
        </div>
      </Modal>

      {verificando && (
        <div className="fixed bottom-6 right-6 card px-4 py-3 flex items-center gap-3 shadow-lg" role="status">
          <Spinner size={16} /> Verificando el archivo…
        </div>
      )}
    </div>
  );
}
