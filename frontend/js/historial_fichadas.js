// ============================================================================
// historial_fichadas.js - RECURSOS HUMANOS / HISTORIAL DE FICHADAS
// Consulta de lo guardado cada día desde el Excel de fichadas (primera carga del día)
// ============================================================================

const HI = { anio: null, mes: null, dias: {}, seleccionado: null, filas: [], modo: "dia" };
const HI_DIAS_SEMANA = ["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"];
const HI_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];

function hiHeaders() {
    return { "Authorization": `Bearer ${localStorage.getItem("token")}` };
}

async function hiError(res, defecto) {
    const j = await res.json().catch(() => ({}));
    return typeof j.detail === "string" ? j.detail : defecto;
}

const hiIso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function hiFecha(iso) {
    if (!iso) return "—";
    const [a, m, d] = String(iso).slice(0, 10).split("-");
    return `${d}/${m}/${a}`;
}

function hiFechaLarga(iso) {
    const [a, m, d] = String(iso).slice(0, 10).split("-").map(Number);
    const f = new Date(a, m - 1, d);
    return `${HI_DIAS_SEMANA[f.getDay()]} ${d} de ${HI_MESES[m - 1]} de ${a}`;
}

function hiFechaHora(iso) {
    if (!iso) return "";
    const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z");
    return d.toLocaleString("es-AR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

function hiMin(hhmm) {
    if (!hhmm) return null;
    const [h, m] = hhmm.split(":").map(Number);
    return h * 60 + m;
}

function hiHoraReal(real, teorica) {
    if (!real) return `<span class="fi-sub">—</span>`;
    const a = hiMin(real), b = hiMin(teorica);
    return a !== null && b !== null && Math.abs(a - b) > 60
        ? `<span class="fi-dif" title="Teórico ${escapeHTML(teorica)}">${escapeHTML(real)}</span>` : escapeHTML(real);
}

const HI_ICONO_VACIO = `<svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>`;

function hiVacio(texto) {
    document.getElementById("hi-cuerpo").innerHTML =
        `<tr><td colspan="8" class="hi-vacio">${HI_ICONO_VACIO}${escapeHTML(texto)}</td></tr>`;
}

// ---- Calendario ----
async function hiCargarMes() {
    const mes = HI_MESES[HI.mes - 1];
    document.getElementById("hi-mes-titulo").textContent = `${mes[0].toUpperCase()}${mes.slice(1)} de ${HI.anio}`;
    HI.dias = {};
    try {
        const res = await fetch(`/api/rrhh/historial/dias?anio=${HI.anio}&mes=${HI.mes}`, { headers: hiHeaders() });
        if (!res.ok) throw new Error(await hiError(res, "No se pudo cargar el calendario."));
        (await res.json()).forEach(d => { HI.dias[String(d.fecha).slice(0, 10)] = d; });
    } catch (e) {
        hiVacio(e.message);
    }
    hiPintarCalendario();
}

function hiPintarCalendario() {
    const primero = new Date(HI.anio, HI.mes - 1, 1);
    const enMes = new Date(HI.anio, HI.mes, 0).getDate();
    const hoy = hiIso(new Date());
    const offset = (primero.getDay() + 6) % 7;  // lunes = 0
    let html = "<tr>";
    for (let i = 0; i < offset; i++) html += "<td></td>";
    for (let d = 1; d <= enMes; d++) {
        const iso = hiIso(new Date(HI.anio, HI.mes - 1, d));
        const info = HI.dias[iso];
        const clases = ["hi-dia", info ? "con-datos" : "", info && info.con_alertas ? "con-alertas" : "",
                        HI.seleccionado === iso ? "seleccionado" : "", iso === hoy ? "hoy" : ""].join(" ");
        const titulo = info ? `${info.personas} personas, ${info.con_alertas} con alertas` : "Sin datos";
        html += `<td><button type="button" class="${clases}" data-dia="${iso}" title="${titulo}" ${info ? "" : "disabled"}>${d}</button></td>`;
        if ((offset + d) % 7 === 0 && d < enMes) html += "</tr><tr>";
    }
    html += "</tr>";
    document.getElementById("hi-cal-cuerpo").innerHTML = html;
}

// ---- Día seleccionado ----
async function hiCargarDia(iso) {
    HI.seleccionado = iso;
    HI.modo = "dia";
    hiPintarCalendario();
    document.getElementById("hi-dia-titulo").textContent = hiFechaLarga(iso);
    try {
        const res = await fetch(`/api/rrhh/historial/dia/${iso}`, { headers: hiHeaders() });
        if (!res.ok) throw new Error(await hiError(res, "No se pudo cargar el día."));
        const d = await res.json();
        HI.filas = d.filas;
        document.getElementById("hi-dia-personas").textContent = d.filas.length || "Sin datos";
        document.getElementById("hi-dia-alertas").textContent = d.filas.length ? d.filas.filter(f => f.alertas.length).length : "Sin datos";
        document.getElementById("hi-dia-archivo").innerHTML = d.archivos.length
            ? d.archivos.map(a => `${escapeHTML(a.nombre)}<br><span class="fi-sub">${escapeHTML(a.subido_por || "")} · ${hiFechaHora(a.fecha_subida)}</span>`).join("<br>")
            : "Sin datos";
        document.getElementById("hi-res-titulo").textContent = `Fichadas del ${hiFecha(iso)}`;
        hiPintar();
    } catch (e) {
        hiVacio(e.message);
    }
}

// ---- Buscar por persona y fechas ----
async function hiBuscar() {
    const q = document.getElementById("hi-q").value.trim();
    if (q.length < 2) { hiVacio("Escribí al menos 2 letras del nombre o el CUIL."); return; }
    const p = new URLSearchParams({ q });
    const desde = document.getElementById("hi-desde").value, hasta = document.getElementById("hi-hasta").value;
    if (desde) p.set("desde", desde);
    if (hasta) p.set("hasta", hasta);
    try {
        const res = await fetch(`/api/rrhh/historial/buscar?${p}`, { headers: hiHeaders() });
        if (!res.ok) throw new Error(await hiError(res, "No se pudo buscar."));
        HI.filas = await res.json();
        HI.modo = "busqueda";
        document.getElementById("hi-res-titulo").textContent = `Fichadas de "${q}"`;
        hiPintar();
    } catch (e) {
        hiVacio(e.message);
    }
}

function hiResetear() {
    document.getElementById("hi-q").value = "";
    document.getElementById("hi-desde").value = "";
    document.getElementById("hi-hasta").value = "";
    if (HI.seleccionado) hiCargarDia(HI.seleccionado);
    else { HI.filas = []; hiPintar(); }
}

function hiPintar() {
    const q = document.getElementById("hi-filtro").value.trim().toLowerCase();
    const solo = document.getElementById("hi-solo-alertas").checked;
    const filas = HI.filas.filter(f => (!q || `${f.nombre} ${f.cuil}`.toLowerCase().includes(q)) && (!solo || f.alertas.length));
    document.getElementById("hi-res-sub").textContent = HI.filas.length
        ? `${filas.length} de ${HI.filas.length} fila(s)` : "";
    if (!HI.filas.length) {
        hiVacio(HI.modo === "busqueda" ? "No se han encontrado datos. Probá con otras fechas o con otro nombre."
                                       : "Elegí un día marcado en el calendario o buscá a una persona.");
        return;
    }
    if (!filas.length) { hiVacio("No hay filas con estos filtros."); return; }
    document.getElementById("hi-cuerpo").innerHTML = filas.map(f => `
        <tr>
            <td>${escapeHTML(f.nombre)}<br><span class="fi-sub">${escapeHTML(f.sector || "")}</span></td>
            <td>${hiFecha(f.fecha)}</td>
            <td class="c">${f.convocado ? "Sí" : "No"}</td>
            <td class="c">${escapeHTML(f.teorico_ingreso || "—")} a ${escapeHTML(f.teorico_salida || "—")}</td>
            <td class="c">${hiHoraReal(f.real_ingreso, f.teorico_ingreso)} a ${hiHoraReal(f.real_salida, f.teorico_salida)}</td>
            <td class="c">${escapeHTML(f.horas || "—")}</td>
            <td>${f.incidencia ? `<b>${escapeHTML(f.incidencia)}</b> ${escapeHTML(f.estado_incidencia || "")}<br>` : ""}
                <span class="fi-sub">${escapeHTML(f.estado || "")}</span></td>
            <td>${f.alertas.length
                ? f.alertas.map(a => `<span class="fi-alerta ${a.codigo}" title="${escapeHTML(a.detalle || "")}">${escapeHTML(a.texto)}</span>`).join("")
                : `<span class="fi-ok">${f.incidencia ? "Con incidencia" : "Sin alertas"}</span>`}</td>
        </tr>`).join("");
}

document.addEventListener("DOMContentLoaded", async () => {
    const hoy = new Date();
    HI.anio = hoy.getFullYear();
    HI.mes = hoy.getMonth() + 1;
    document.getElementById("hi-mes-ant").addEventListener("click", () => {
        HI.mes -= 1; if (HI.mes < 1) { HI.mes = 12; HI.anio -= 1; } hiCargarMes();
    });
    document.getElementById("hi-mes-sig").addEventListener("click", () => {
        HI.mes += 1; if (HI.mes > 12) { HI.mes = 1; HI.anio += 1; } hiCargarMes();
    });
    document.getElementById("hi-cal-cuerpo").addEventListener("click", e => {
        const b = e.target.closest("button.con-datos");
        if (b) hiCargarDia(b.dataset.dia);
    });
    document.getElementById("hi-buscar").addEventListener("click", hiBuscar);
    document.getElementById("hi-q").addEventListener("keydown", e => { if (e.key === "Enter") hiBuscar(); });
    document.getElementById("hi-resetear").addEventListener("click", hiResetear);
    document.getElementById("hi-filtro").addEventListener("input", hiPintar);
    document.getElementById("hi-solo-alertas").addEventListener("change", hiPintar);
    hiPintar();
    await hiCargarMes();
    // Si el mes actual no tiene datos, ir al último día cargado
    if (!Object.keys(HI.dias).length) {
        for (let i = 1; i <= 12 && !Object.keys(HI.dias).length; i++) {
            HI.mes -= 1; if (HI.mes < 1) { HI.mes = 12; HI.anio -= 1; }
            await hiCargarMes();
        }
        if (!Object.keys(HI.dias).length) { HI.anio = hoy.getFullYear(); HI.mes = hoy.getMonth() + 1; await hiCargarMes(); }
    }
    const ultimo = Object.keys(HI.dias).sort().pop();
    if (ultimo) hiCargarDia(ultimo);
});
