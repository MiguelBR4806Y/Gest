import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle, Barcode, CheckSquare, Download, Eye, FileDown, Layers, Minus,
  PackageSearch, Plus, RefreshCw, Search, Square, Tag,
} from "lucide-react";

import { Button, IconButton } from "../components/ui/Button";
import { Card, CardHeader, EmptyState } from "../components/ui/Card";
import { Field, Input, Select } from "../components/ui/Field";
import { Spinner, TableSkeleton } from "../components/ui/Feedback";
import { useToast } from "../context/ToastContext";
import { useDebounce } from "../hooks/useDebounce";
import { api, fmtMoney, formatFechaHora } from "../lib/api";

const MODOS = [
  { id: "productos", label: "Elegir productos", icon: CheckSquare },
  { id: "categoria", label: "Por categoría", icon: Tag },
  { id: "todos", label: "Todo el inventario", icon: Layers },
];

const cantidadDe = (cantidades, id) => cantidades[id] ?? 1;

export default function EtiquetasPage() {
  const { toast } = useToast();
  const [params] = useSearchParams();

  const [productos, setProductos] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [modo, setModo] = useState("productos");
  const [seleccion, setSeleccion] = useState(() => {
    const ids = (params.get("ids") || "").split(",").map(Number).filter(Boolean);
    return new Set(ids);
  });
  const [cantidades, setCantidades] = useState({});
  const [busqueda, setBusqueda] = useState("");
  const busquedaDiferida = useDebounce(busqueda, 200);
  const [categoria, setCategoria] = useState("");
  const [verificacion, setVerificacion] = useState(null);
  const [verificando, setVerificando] = useState(false);
  const [generando, setGenerando] = useState(false);

  const [historial, setHistorial] = useState([]);
  const [cargandoHistorial, setCargandoHistorial] = useState(true);

  const cargar = useCallback(async () => {
    setCargando(true);
    try {
      const data = await api.get("/productos/");
      setProductos(Array.isArray(data) ? data : []);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setCargando(false);
    }
  }, [toast]);

  const cargarHistorial = useCallback(async () => {
    setCargandoHistorial(true);
    try {
      const data = await api.get("/etiquetas/");
      setHistorial(Array.isArray(data) ? data : []);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setCargandoHistorial(false);
    }
  }, [toast]);

  useEffect(() => {
    cargar();
    cargarHistorial();
  }, [cargar, cargarHistorial]);

  useEffect(() => {
    setVerificacion(null);
  }, [modo, categoria, seleccion, cantidades]);

  const categorias = useMemo(() => {
    const mapa = new Map();
    productos.forEach((p) => {
      if (p.categoria) mapa.set(p.categoria, (mapa.get(p.categoria) || 0) + 1);
    });
    return [...mapa.entries()].sort((a, b) => a[0].localeCompare(b[0], "es"));
  }, [productos]);

  const visibles = useMemo(() => {
    const q = busquedaDiferida.trim().toLowerCase();
    return productos.filter((p) => {
      if (modo === "categoria" && categoria && p.categoria !== categoria) return false;
      if (!q) return true;
      return (
        p.nombre.toLowerCase().includes(q) ||
        (p.descripcion || "").toLowerCase().includes(q) ||
        (p.codigo_barras || "").toLowerCase().includes(q)
      );
    });
  }, [productos, busquedaDiferida, modo, categoria]);

  const elegidos = useMemo(() => {
    if (modo === "productos") return productos.filter((p) => seleccion.has(p.id));
    if (modo === "categoria") return productos.filter((p) => p.categoria === categoria);
    return productos;
  }, [modo, productos, seleccion, categoria]);

  const totalEtiquetas = useMemo(
    () => elegidos.reduce((total, p) => total + cantidadDe(cantidades, p.id), 0),
    [elegidos, cantidades]
  );
  const hojas = Math.ceil(totalEtiquetas / 24);

  function alternar(id) {
    setSeleccion((actual) => {
      const siguiente = new Set(actual);
      if (siguiente.has(id)) siguiente.delete(id);
      else siguiente.add(id);
      return siguiente;
    });
  }

  function alternarVisibles() {
    const visiblesIds = visibles.map((p) => p.id);
    const todos = visiblesIds.every((id) => seleccion.has(id));
    setSeleccion((actual) => {
      const siguiente = new Set(actual);
      visiblesIds.forEach((id) => (todos ? siguiente.delete(id) : siguiente.add(id)));
      return siguiente;
    });
  }

  function cambiarCantidad(id, delta) {
    setCantidades((actual) => {
      const valor = Math.min(50, Math.max(1, cantidadDe(actual, id) + delta));
      return { ...actual, [id]: valor };
    });
  }

  function construirPayload() {
    return {
      modo,
      producto_ids: modo === "productos" ? [...seleccion] : [],
      categoria: modo === "categoria" ? categoria || null : null,
      cantidades,
    };
  }

  async function verificar() {
    if (!elegidos.length) {
      toast("Selecciona al menos un producto", "info");
      return;
    }
    setVerificando(true);
    try {
      const data = await api.post("/etiquetas/verificar", construirPayload());
      setVerificacion(data);
      toast(`${data.total_etiquetas} etiquetas en ${data.hojas} hoja(s)`, "success");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setVerificando(false);
    }
  }

  async function verHoja(hoja) {
    try {
      await api.abrir(`/etiquetas/${hoja.id}`);
    } catch (e) {
      toast(e.message, "error");
    }
  }

  async function descargarHoja(hoja) {
    try {
      await api.descargar(`/etiquetas/${hoja.id}/descargar`, hoja.nombre_archivo);
    } catch (e) {
      toast(e.message, "error");
    }
  }

  async function generar() {
    if (!elegidos.length) {
      toast("Selecciona al menos un producto", "info");
      return;
    }
    setGenerando(true);
    try {
      await api.descargarPost(
        "/etiquetas/generar",
        construirPayload(),
        `etiquetas_${new Date().toISOString().slice(0, 10)}.pdf`
      );
      toast(`PDF generado con ${totalEtiquetas} etiquetas`);
      cargarHistorial();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setGenerando(false);
    }
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="page-header">
        <div>
          <h1>Etiquetas</h1>
          <p>24 etiquetas por hoja · código de barras, nombre, descripción y precio</p>
        </div>
        <Button icon={FileDown} onClick={generar} loading={generando} disabled={!elegidos.length}>
          Generar PDF
        </Button>
      </div>

      <div className="segmented w-full sm:w-auto overflow-x-auto">
        {MODOS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            className={`segment flex items-center gap-1.5 shrink-0 ${modo === id ? "segment-active" : ""}`}
            onClick={() => setModo(id)}
            aria-pressed={modo === id}
          >
            <Icon size={14} aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[1.6fr_1fr] gap-6 items-start">
        <Card className="overflow-hidden">
          <CardHeader
            title="Productos"
            subtitle={`${visibles.length} visibles · ${elegidos.length} en la selección`}
            action={
              modo === "productos" ? (
                <Button variant="secondary" size="sm" icon={CheckSquare} onClick={alternarVisibles}>
                  {visibles.every((p) => seleccion.has(p.id)) ? "Quitar visibles" : "Seleccionar visibles"}
                </Button>
              ) : null
            }
          />

          <div className="p-4 border-b border-border/60 flex flex-col sm:flex-row gap-3">
            <div className="relative flex-1">
              <Search
                size={16}
                className="absolute left-3.5 top-1/2 -translate-y-1/2 text-content-subtle pointer-events-none"
              />
              <Input
                className="pl-10"
                placeholder="Buscar por nombre, código o descripción…"
                value={busqueda}
                onChange={(e) => setBusqueda(e.target.value)}
                aria-label="Buscar productos"
              />
            </div>
            <Select
              value={categoria}
              onChange={(e) => setCategoria(e.target.value)}
              aria-label="Filtrar por categoría"
              className="sm:max-w-[220px]"
            >
              <option value="">Todas las categorías</option>
              {categorias.map(([nombre, total]) => (
                <option key={nombre} value={nombre}>
                  {nombre} ({total})
                </option>
              ))}
            </Select>
          </div>

          {cargando ? (
            <div className="p-4">
              <TableSkeleton filas={8} columnas={5} />
            </div>
          ) : visibles.length === 0 ? (
            <EmptyState
              icon={PackageSearch}
              title="Sin productos"
              text="Ajusta la búsqueda o registra productos en el inventario."
            />
          ) : (
            <div className="overflow-x-auto max-h-[62vh] overflow-y-auto">
              <table className="w-full">
                <thead className="table-sticky">
                  <tr>
                    {modo === "productos" && <th className="th w-10"><span className="sr-only">Elegir</span></th>}
                    <th className="th">Producto</th>
                    <th className="th hidden md:table-cell">Código</th>
                    <th className="th text-right">Precio</th>
                    <th className="th text-center">Etiquetas</th>
                  </tr>
                </thead>
                <tbody>
                  {visibles.map((p) => {
                    const elegido = modo === "productos" ? seleccion.has(p.id) : true;
                    return (
                      <tr key={p.id} className="table-row">
                        {modo === "productos" && (
                          <td className="td">
                            <button
                              type="button"
                              onClick={() => alternar(p.id)}
                              className="text-brand-600 dark:text-brand-300"
                              aria-label={elegido ? `Quitar ${p.nombre}` : `Elegir ${p.nombre}`}
                              aria-pressed={elegido}
                            >
                              {elegido ? <CheckSquare size={18} /> : <Square size={18} />}
                            </button>
                          </td>
                        )}
                        <td className="td">
                          <p className="font-medium text-content">{p.nombre}</p>
                          <p className="text-xs text-content-subtle truncate max-w-[280px]">
                            {p.descripcion || p.categoria || "Sin descripción"}
                          </p>
                        </td>
                        <td className="td hidden md:table-cell">
                          {p.codigo_barras ? (
                            <span className="font-mono text-xs">{p.codigo_barras}</span>
                          ) : (
                            <span className="badge-yellow">Se generará</span>
                          )}
                        </td>
                        <td className="td text-right tabular">{fmtMoney(p.precio)}</td>
                        <td className="td">
                          <div className="flex justify-center">
                            <div className="stepper">
                              <IconButton
                                label="Menos etiquetas"
                                icon={Minus}
                                onClick={() => cambiarCantidad(p.id, -1)}
                                className="stepper-btn"
                              />
                              <span className="stepper-value">{cantidadDe(cantidades, p.id)}</span>
                              <IconButton
                                label="Más etiquetas"
                                icon={Plus}
                                onClick={() => cambiarCantidad(p.id, 1)}
                                className="stepper-btn"
                              />
                            </div>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <div className="space-y-4 xl:sticky xl:top-6">
          {modo === "categoria" && (
            <Card className="p-4">
              <Field label="Categoría a etiquetar" hint="Se incluyen todos los productos de esa categoría.">
                <Select value={categoria} onChange={(e) => setCategoria(e.target.value)}>
                  <option value="">Elige una categoría…</option>
                  {categorias.map(([nombre, total]) => (
                    <option key={nombre} value={nombre}>
                      {nombre} ({total} productos)
                    </option>
                  ))}
                </Select>
              </Field>
            </Card>
          )}

          <Card className="p-5 space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="metric-label">Trabajo de impresión</p>
                <p className="text-3xl font-bold text-content tabular">{totalEtiquetas}</p>
                <p className="text-xs text-content-subtle">etiquetas en {hojas} hoja(s)</p>
              </div>
              <div className="w-11 h-11 rounded-xl bg-brand-500/10 flex items-center justify-center">
                <Barcode size={20} className="text-brand-600 dark:text-brand-300" aria-hidden="true" />
              </div>
            </div>

            <div className="divider" />

            <div className="space-y-2 text-sm">
              <div className="flex justify-between gap-3">
                <span className="text-content-muted">Productos distintos</span>
                <span className="font-semibold tabular">{elegidos.length}</span>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-content-muted">Por hoja</span>
                <span className="font-semibold tabular">24 (4×6)</span>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-content-muted">Máximo por PDF</span>
                <span className="font-semibold tabular">2.000</span>
              </div>
            </div>

            <Button variant="secondary" icon={Barcode} onClick={verificar} loading={verificando} className="w-full">
              Verificar antes de imprimir
            </Button>
            <Button icon={FileDown} onClick={generar} loading={generando} className="w-full">
              Generar PDF
            </Button>

            <p className="text-xs text-content-subtle">
              Los productos sin código reciben uno interno de la empresa (G + número).
              Revisa la verificación con la persona que controla el inventario antes de imprimir.
            </p>
          </Card>

          {verificacion && (
            <Card className="overflow-hidden">
              <CardHeader title="Verificación" subtitle={`${verificacion.total_etiquetas} etiquetas · ${verificacion.hojas} hoja(s)`} />
              <div className="p-4 space-y-3 max-h-[42vh] overflow-y-auto">
                {verificacion.productos.map((item) => (
                  <div key={item.producto_id} className="flex items-start justify-between gap-3 text-sm">
                    <div className="min-w-0">
                      <p className="font-medium truncate">{item.nombre}</p>
                      <p className="text-xs text-content-subtle font-mono truncate">{item.codigo_barras}</p>
                    </div>
                    <span className="badge-neutral shrink-0">{item.etiquetas}×</span>
                  </div>
                ))}
                {verificacion.advertencias.length > 0 && (
                  <div className="rounded-lg border border-accent-500/30 bg-accent-500/5 p-3 space-y-1.5">
                    <p className="text-xs font-semibold text-accent-700 dark:text-accent-400 flex items-center gap-1.5">
                      <AlertTriangle size={13} aria-hidden="true" /> Advertencias
                    </p>
                    {verificacion.advertencias.map((aviso, i) => (
                      <p key={`${aviso.producto_id}-${i}`} className="text-xs text-content-muted">
                        <span className="font-medium">{aviso.nombre}:</span> {aviso.motivo}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            </Card>
          )}

          {verificando && (
            <div className="flex items-center justify-center gap-2 text-sm text-content-muted py-2">
              <Spinner size={16} /> Verificando…
            </div>
          )}
        </div>
      </div>

      <Card className="overflow-hidden">
        <CardHeader
          icon={FileDown}
          title="PDFs generados"
          subtitle="Cada hoja de etiquetas queda guardada, igual que las facturas"
          action={
            <Button
              variant="secondary"
              size="sm"
              icon={RefreshCw}
              onClick={cargarHistorial}
              loading={cargandoHistorial}
            >
              Actualizar
            </Button>
          }
        />

        {cargandoHistorial ? (
          <div className="p-4">
            <TableSkeleton filas={4} columnas={4} />
          </div>
        ) : historial.length === 0 ? (
          <EmptyState
            icon={Barcode}
            title="Aún no hay hojas de etiquetas"
            text="Cuando generes un PDF aparecerá aquí para que puedas verlo o descargarlo otra vez."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full table-sticky">
              <thead>
                <tr>
                  <th className="th">Fecha</th>
                  <th className="th">Contenido</th>
                  <th className="th text-center">Etiquetas</th>
                  <th className="th hidden sm:table-cell">Archivo</th>
                  <th className="th text-right">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {historial.map((hoja) => {
                  const muestra = (hoja.detalle ?? []).slice(0, 3);
                  const restantes = (hoja.detalle ?? []).length - muestra.length;
                  return (
                    <tr key={hoja.id} className="table-row">
                      <td className="td text-content-muted text-xs whitespace-nowrap">
                        {formatFechaHora(hoja.creado_en)}
                      </td>
                      <td className="td max-w-[18rem]">
                        <p className="truncate text-sm">
                          {muestra.map((d) => d.nombre).join(", ") || "Sin detalle"}
                          {restantes > 0 && (
                            <span className="text-content-subtle"> y {restantes} más</span>
                          )}
                        </p>
                        <p className="text-xs text-content-subtle">
                          {hoja.total_productos} producto(s)
                        </p>
                      </td>
                      <td className="td text-center">
                        <span className="badge-blue">{hoja.total_etiquetas}</span>
                        <span className="block text-[11px] text-content-subtle mt-1">
                          {hoja.hojas} hoja(s)
                        </span>
                      </td>
                      <td className="td hidden sm:table-cell">
                        <span className="font-mono text-[11px] text-content-subtle">
                          {hoja.nombre_archivo}
                        </span>
                      </td>
                      <td className="td">
                        <div className="flex items-center justify-end gap-0.5">
                          <IconButton
                            label="Ver PDF"
                            icon={Eye}
                            onClick={() => verHoja(hoja)}
                          />
                          <IconButton
                            label="Descargar PDF"
                            icon={Download}
                            onClick={() => descargarHoja(hoja)}
                          />
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
