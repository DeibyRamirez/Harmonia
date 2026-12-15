/* Lógica del formulario de reservas - fetch a la API, validación UX, render seguro */

document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("form-reserva");
    const inputFecha = document.getElementById("fecha");
    const selectHora = document.getElementById("hora");
    const btnReservar = document.getElementById("btn-reservar");
    const resultadoSec = document.getElementById("resultado");
    const resultadoTitulo = document.getElementById("resultado-titulo");
    const resultadoMensaje = document.getElementById("resultado-mensaje");
    const alternativasDiv = document.getElementById("alternativas");
    const listaAlternativas = document.getElementById("lista-alternativas");

    // Establecer fecha mínima = hoy
    const hoy = new Date();
    const hoyISO = hoy.toISOString().split("T")[0];
    inputFecha.min = hoyISO;

    // Franjas horarias válidas (deben coincidir con el backend)
    const FRANJAS = [
        "09:00", "10:00", "11:00", "12:00", "13:00",
        "14:00", "15:00", "16:00", "17:00"
    ];

    // ---- Utilidades de render seguro ----
    function setText(el, texto) {
        el.textContent = texto;
    }

    function limpiarErrores() {
        document.querySelectorAll(".error").forEach(e => e.textContent = "");
    }

    function mostrarResultado(exito, mensaje, alternativas = []) {
        resultadoSec.classList.remove("oculto", "exito", "error");
        resultadoSec.classList.add(exito ? "exito" : "error");
        setText(resultadoTitulo, exito ? "¡Reserva confirmada!" : "No se pudo reservar");
        setText(resultadoMensaje, mensaje);

        if (alternativas.length > 0) {
            listaAlternativas.innerHTML = "";
            alternativas.forEach(alt => {
                const li = document.createElement("li");
                li.textContent = `${alt.fecha} a las ${alt.hora}`;
                li.addEventListener("click", () => {
                    inputFecha.value = alt.fecha;
                    cargarDisponibilidad(alt.fecha).then(() => {
                        selectHora.value = alt.hora;
                        selectHora.disabled = false;
                    });
                });
                listaAlternativas.appendChild(li);
            }
            alternativasDiv.classList.remove("oculto");
        } else {
            alternativasDiv.classList.add("oculto");
        }
    }

    // ---- Cargar disponibilidad desde la API ----
    async function cargarDisponibilidad(fechaISO) {
        try {
            const resp = await fetch(`/api/disponibilidad?fecha=${encodeURIComponent(fechaISO)}`);
            if (!resp.ok) {
                const err = await resp.json().catch(() => ({ detail: "Error desconocido" }));
                throw new Error(err.detail || `HTTP ${resp.status}`);
            }
            const data = await resp.json();

            // Poblar select de horas
            selectHora.innerHTML = '<option value="">Selecciona una hora</option>';
            if (data.abierta && Array.isArray(data.horarios)) {
                data.horarios.forEach(h => {
                    if (h.disponible) {
                        const opt = document.createElement("option");
                        opt.value = h.hora;
                        opt.textContent = h.hora;
                        selectHora.appendChild(opt);
                    }
                });
                selectHora.disabled = false;
            } else {
                const opt = document.createElement("option");
                opt.value = "";
                opt.textContent = data.abierta ? "Todas las franjas están ocupadas" : "Día no disponible (domingo o pasado)";
                selectHora.appendChild(opt);
                selectHora.disabled = true;
            }
        } catch (e) {
            console.error("Error cargando disponibilidad:", e);
            selectHora.innerHTML = '<option value="">Error al cargar</option>';
            selectHora.disabled = true;
            setText(document.getElementById("err-fecha"), e.message);
        }
    }

    // Cuando cambia la fecha, pedir disponibilidad
    ["change", "input", "blur"].forEach(evt => {
        inputFecha.addEventListener(evt, () => {
            console.log("[DEBUG] Evento", evt, "fecha:", inputFecha.value);
            limpiarErrores();
            const fecha = inputFecha.value;
            if (fecha) {
                cargarDisponibilidad(fecha);
            } else {
                selectHora.innerHTML = '<option value="">Primero elige una fecha</option>';
                selectHora.disabled = true;
            }
            resultadoSec.classList.add("oculto");
        });
    });

    // ---- Utilidades de render seguro ----
    function setText(el, texto) {
        el.textContent = texto;
    }

    function limpiarErrores() {
        document.querySelectorAll(".error").forEach(e => e.textContent = "");
    }

    function mostrarResultado(exito, mensaje, alternativas = []) {
        resultadoSec.classList.remove("oculto", "exito", "error");
        resultadoSec.classList.add(exito ? "exito" : "error");
        setText(resultadoTitulo, exito ? "¡Reserva confirmada!" : "No se pudo reservar");
        setText(resultadoMensaje, mensaje);

        if (alternativas.length > 0) {
            listaAlternativas.innerHTML = "";
            alternativas.forEach(alt => {
                const li = document.createElement("li");
                li.textContent = `${alt.fecha} a las ${alt.hora}`;
                li.addEventListener("click", () => {
                    inputFecha.value = alt.fecha;
                    cargarDisponibilidad(alt.fecha).then(() => {
                        selectHora.value = alt.hora;
                        selectHora.disabled = false;
                    });
                });
                listaAlternativas.appendChild(li);
            }
            alternativasDiv.classList.remove("oculto");
        } else {
            alternativasDiv.classList.add("oculto");
        }
    }

    // ---- Cargar disponibilidad desde la API ----
    async function cargarDisponibilidad(fechaISO) {
        try {
            const resp = await fetch(`/api/disponibilidad?fecha=${encodeURIComponent(fechaISO)}`);
            if (!resp.ok) {
                const err = await resp.json().catch(() => ({ detail: "Error desconocido" }));
                throw new Error(err.detail || `HTTP ${resp.status}`);
            }
            const data = await resp.json();

            // Poblar select de horas
            selectHora.innerHTML = '<option value="">Selecciona una hora</option>';
            if (data.abierta && Array.isArray(data.horarios)) {
                data.horarios.forEach(h => {
                    if (h.disponible) {
                        const opt = document.createElement("option");
                        opt.value = h.hora;
                        opt.textContent = h.hora;
                        selectHora.appendChild(opt);
                    }
                });
                selectHora.disabled = false;
            } else {
                const opt = document.createElement("option");
                opt.value = "";
                opt.textContent = data.abierta ? "Todas las franjas están ocupadas" : "Día no disponible (domingo o pasado)";
                selectHora.appendChild(opt);
                selectHora.disabled = true;
            }
        } catch (e) {
            console.error("Error cargando disponibilidad:", e);
            selectHora.innerHTML = '<option value="">Error al cargar</option>';
            selectHora.disabled = true;
            setText(document.getElementById("err-fecha"), e.message);
        }
    }

    // Cuando cambia la fecha, pedir disponibilidad
    ["change", "input", "blur"].forEach(evt => {
        inputFecha.addEventListener(evt, () => {
            console.log("[DEBUG] Evento", evt, "fecha:", inputFecha.value);
            limpiarErrores();
            const fecha = inputFecha.value;
            if (fecha) {
                cargarDisponibilidad(fecha);
            } else {
                selectHora.innerHTML = '<option value="">Primero elige una fecha</option>';
                selectHora.disabled = true;
            }
            resultadoSec.classList.add("oculto");
        });
    });

    // Validación simple en cliente antes de enviar
    function validarCliente() {
        let valido = true;
        limpiarErrores();

        const nombre = form.nombre.value.trim();
        if (nombre.length < 2 || nombre.length > 80) {
            setText(document.getElementById("err-nombre"), "El nombre debe tener 2-80 caracteres.");
            valido = false;
        }

        const fecha = form.fecha.value;
        if (!fecha) {
            setText(document.getElementById("err-fecha"), "La fecha es obligatoria.");
            valido = false;
        } else {
            const d = new Date(fecha + "T00:00:00");
            const hoyLocal = new Date();
            hoyLocal.setHours(0, 0, 0, 0);
            if (d < hoyLocal) {
                setText(document.getElementById("err-fecha"), "No se permiten fechas pasadas.");
                valido = false;
            }
            if (d.getDay() === 0) {
                setText(document.getElementById("err-fecha"), "La peluquería cierra los domingos.");
                valido = false;
            }
        }

        const hora = form.hora.value;
        if (!hora || !FRANJAS.includes(hora)) {
            setText(document.getElementById("err-hora"), "Selecciona una hora válida.");
            valido = false;
        }

        const servicio = form.servicio.value.trim();
        if (servicio.length > 80) {
            setText(document.getElementById("err-servicio"), "El servicio no puede exceder 80 caracteres.");
            valido = false;
        }

        return valido;
    }

    // Escape HTML para render seguro
    function escapeHtml(texto) {
        const div = document.createElement("div");
        div.textContent = texto;
        return div.innerHTML;
    }

    // ---- Cargar listado de reservas ----
    async function cargarListadoReservas() {
        const contenedor = document.getElementById("listado-reservas");
        if (!contenedor) return;

        contenedor.innerHTML = '<p class="cargando">Cargando...</p>';

        try {
            const resp = await fetch("/api/reservas");
            if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
            const reservas = await resp.json();

            if (!reservas.length) {
                contenedor.innerHTML = '<p class="cargando">No hay reservas aún.</p>';
                return;
            }

            const ul = document.createElement("ul");
            ul.className = "listado-reservas";
            reservas.forEach(r => {
                const li = document.createElement("li");
                li.innerHTML = `
                    <div class="reserva-item">
                        <span class="reserva-fecha-hora">${r.fecha} ${r.hora}</span>
                        <span class="reserva-nombre">${escapeHtml(r.nombre)}</span>
                        <span class="reserva-servicio">${escapeHtml(r.servicio || "—")}</span>
                    </div>
                `;
                ul.appendChild(li);
            });
            contenedor.innerHTML = "";
            contenedor.appendChild(ul);
        } catch (e) {
            console.error("Error cargando listado:", e);
            contenedor.innerHTML = '<p class="cargando" style="color:var(--err);">Error al cargar.</p>';
        }
    }

    // Escape HTML para render seguro
    function escapeHtml(texto) {
        const div = document.createElement("div");
        div.textContent = texto;
        return div.innerHTML;
    }

    // ---- Cargar listado de reservas al iniciar ----
    cargarListadoReservas();

    // Botón actualizar listado
    const btnActualizar = document.getElementById("btn-actualizar");
    if (btnActualizar) {
        btnActualizar.addEventListener("click", cargarListadoReservas);
    }

    // Envío del formulario
    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        resultadoSec.classList.add("oculto");
        limpiarErrores();

        if (!validarCliente()) return;

        btnReservar.disabled = true;
        btnReservar.textContent = "Reservando...";

        const payload = {
            nombre: form.nombre.value.trim(),
            fecha: form.fecha.value,
            hora: form.hora.value,
            servicio: form.servicio.value.trim() || ""
        };

        try {
            const resp = await fetch("/api/reservas", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });

            const data = await resp.json().catch(() => ({}));

            if (resp.ok) {
                // 201 - éxito
                mostrarResultado(true, data.mensaje || "Tu reserva ha sido confirmada.");
                form.reset();
                selectHora.innerHTML = '<option value="">Primero elige una fecha</option>';
                selectHora.disabled = true;
                cargarListadoReservas();
            } else if (resp.status === 409) {
                // Conflicto - franja ocupada
                const alt = Array.isArray(data.alternativas) ? data.alternativas : [];
                mostrarResultado(false, data.detail || "Esa franja ya está reservada.", alt);
            } else {
                // 422 u otro error
                const msg = data.detail || data.message || `Error ${resp.status}`;
                mostrarResultado(false, msg);
                if (resp.status === 422) {
                    const campo = data.field || "";
                    if (campo) {
                        setText(document.getElementById(`err-${campo}`), msg);
                    }
                }
            }
        } catch (e) {
            console.error("Error de red:", e);
            mostrarResultado(false, "Error de conexión. Inténtalo de nuevo.");
        } finally {
            btnReservar.disabled = false;
            btnReservar.textContent = "Reservar";
        }
    });

    // Si hay fecha preseleccionada (p.ej. al recargar), cargar disponibilidad
    if (inputFecha.value) {
        cargarDisponibilidad(inputFecha.value);
    }
});