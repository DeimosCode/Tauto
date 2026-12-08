import logging
import random
import time
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView as BaseLoginView
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import Avg, Count, F, Prefetch, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import webpay
from .carrito import Carrito
from .forms import (
    MAX_MB,
    ContactoForm,
    DatosEnvioForm,
    LineaPedidoFormSet,
    PedidoManualForm,
    PerfilForm,
    ProductoForm,
    RegistroForm,
    ResenaForm,
    RolForm,
)
from .models import (
    FLUJO_ESTADOS,
    MAX_IMAGENES_PRODUCTO,
    Categoria,
    ImagenProducto,
    ItemPedido,
    Marca,
    Pedido,
    Perfil,
    Producto,
    Resena,
)
from .permisos import (
    clase_rol,
    es_interno,
    etiqueta_rol,
    puede_administrar,
    puede_gestionar_pedidos,
    puede_publicar,
    requiere_rol,
    rol_usuario,
)

logger = logging.getLogger(__name__)

ESTADOS_CON_VENTA = [
    Pedido.Estado.PAGADO,
    Pedido.Estado.PREPARANDO,
    Pedido.Estado.LISTO,
    Pedido.Estado.ENVIADO,
    Pedido.Estado.ENTREGADO,
]

ORDEN_PRODUCTOS = {
    "nuevo": "-creado",
    "precio_asc": "precio",
    "precio_desc": "-precio",
    "nombre": "nombre",
}


class LoginView(BaseLoginView):
    """Si es una cuenta interna, tras ingresar la llevamos al panel."""

    def get_success_url(self):
        if not self.get_redirect_url() and es_interno(self.request.user):
            return reverse("panel")
        return super().get_success_url()


# ---------------------------- Utilidades ----------------------------

def _siguiente(request, default="lista"):
    """Devuelve una URL segura a la que volver después de un POST."""
    destino = request.POST.get("next") or request.GET.get("next")
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return destino
    return reverse(default)


def healthz(request):
    """Health check para Render: responde 200 solo si la base de datos responde."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        logger.exception("Health check de base de datos falló")
        return JsonResponse({"status": "error"}, status=503)
    return JsonResponse({"status": "ok"})


def _con_rating(qs):
    """Agrega el promedio y la cantidad de reseñas aprobadas."""
    return qs.annotate(
        rating=Avg("resenas__calificacion", filter=Q(resenas__aprobada=True)),
        n_resenas=Count("resenas", filter=Q(resenas__aprobada=True), distinct=True),
    )


def _costo_envio(subtotal, metodo):
    if metodo == Pedido.Entrega.RETIRO:
        return 0
    if settings.ENVIO_GRATIS_DESDE and subtotal >= settings.ENVIO_GRATIS_DESDE:
        return 0
    return settings.ENVIO_COSTO


def _reservar_stock(lineas):
    """Reserva stock para un dict {producto_id: cantidad}. Debe usarse dentro de atomic."""
    if not lineas:
        return True, ""
    productos = {
        p.pk: p for p in Producto.objects.select_for_update().filter(pk__in=lineas)
    }
    for pk, cantidad in lineas.items():
        producto = productos.get(pk)
        if producto is None or not producto.activo:
            return False, "Uno de los productos ya no está disponible."
        if producto.stock < cantidad:
            return False, (
                f"“{producto.nombre}” solo tiene {producto.stock} unidad(es) disponibles. "
                "Ajusta la cantidad para continuar."
            )
    for pk, cantidad in lineas.items():
        producto = productos[pk]
        producto.stock -= cantidad
        producto.save(update_fields=["stock"])
    return True, ""


def _restaurar_stock(pedido):
    """Devuelve el stock reservado por un pedido cuando se rechaza o anula."""
    if not pedido.stock_descontado:
        return
    for item in pedido.items.select_related("producto"):
        if item.producto_id:
            Producto.objects.filter(pk=item.producto_id).update(
                stock=F("stock") + item.cantidad
            )
    pedido.stock_descontado = False
    pedido.save(update_fields=["stock_descontado"])


def _sincronizar_stock_estado(pedido, nuevo_estado):
    """Ajusta el stock al pasar a un estado anulado/rechazado o al reactivar un pedido."""
    if nuevo_estado in (Pedido.Estado.RECHAZADO, Pedido.Estado.ANULADO):
        _restaurar_stock(pedido)
        return True, ""
    if pedido.estado in (Pedido.Estado.RECHAZADO, Pedido.Estado.ANULADO) and not pedido.stock_descontado:
        lineas = {
            item.producto_id: item.cantidad
            for item in pedido.items.all()
            if item.producto_id
        }
        ok, mensaje = _reservar_stock(lineas)
        if not ok:
            return False, mensaje
        pedido.stock_descontado = True
    return True, ""


def _lineas_desde_formset(formset):
    """Convierte un formset de líneas en {producto_id: cantidad}, sumando duplicados."""
    lineas = {}
    for form in formset:
        if not hasattr(form, "cleaned_data"):
            continue
        producto = form.cleaned_data.get("producto")
        cantidad = form.cleaned_data.get("cantidad") or 0
        if producto and cantidad:
            lineas[producto.pk] = lineas.get(producto.pk, 0) + cantidad
    return lineas


def _completar_contacto_pedido(pedido):
    """Si el vendedor no llenó algún dato de contacto, lo toma del perfil del cliente."""
    perfil = getattr(pedido.usuario, "perfil", None)
    if not pedido.nombre_contacto:
        pedido.nombre_contacto = pedido.usuario.get_full_name() or pedido.usuario.username
    if not pedido.email_contacto:
        pedido.email_contacto = pedido.usuario.email
    if perfil:
        if not pedido.telefono:
            pedido.telefono = perfil.telefono
        if pedido.metodo_entrega == Pedido.Entrega.DESPACHO:
            if not pedido.region:
                pedido.region = perfil.region
            if not pedido.comuna:
                pedido.comuna = perfil.comuna
            if not pedido.direccion:
                pedido.direccion = perfil.direccion
            if not pedido.referencia:
                pedido.referencia = perfil.referencia


# ---------------------------- Catálogo ----------------------------

def lista(request):
    productos = Producto.objects.select_related("categoria", "marca").prefetch_related("imagenes")
    if not puede_publicar(request.user):
        productos = productos.filter(activo=True)

    q = request.GET.get("q", "").strip()
    cat = request.GET.get("categoria", "").strip()
    marca = request.GET.get("marca", "").strip()
    orden = request.GET.get("orden", "nuevo")

    if q:
        productos = productos.filter(
            Q(nombre__icontains=q)
            | Q(pn__icontains=q)
            | Q(descripcion__icontains=q)
            | Q(descripcion_corta__icontains=q)
            | Q(marca__nombre__icontains=q)
            | Q(categoria__nombre__icontains=q)
        )
    if cat.isdigit():
        productos = productos.filter(categoria_id=cat)
    if marca.isdigit():
        productos = productos.filter(marca_id=marca)

    productos = _con_rating(productos).order_by(ORDEN_PRODUCTOS.get(orden, "-creado"))
    page = Paginator(productos, 9).get_page(request.GET.get("page"))

    # Producto destacado para el hero (solo en la portada, sin filtros).
    destacado = None
    if not (q or cat or marca) and orden == "nuevo" and page.number == 1:
        destacado = (
            _con_rating(Producto.objects.filter(activo=True).exclude(imagen="").prefetch_related("imagenes"))
            .order_by("-creado")
            .first()
        )

    return render(request, "lista.html", {
        "page": page,
        "q": q,
        "cat": cat,
        "marca": marca,
        "orden": orden,
        "destacado": destacado,
        "total_resultados": page.paginator.count,
        "categorias": Categoria.objects.annotate(
            n=Count("productos", filter=Q(productos__activo=True))
        ),
        "marcas": Marca.objects.annotate(
            n=Count("productos", filter=Q(productos__activo=True))
        ),
    })


def detalle(request, pk):
    resenas_ok = Resena.objects.filter(aprobada=True).select_related("usuario")
    productos = (
        Producto.objects.select_related("categoria", "marca")
        .prefetch_related("imagenes", Prefetch("resenas", queryset=resenas_ok, to_attr="resenas_visibles"))
    )
    producto = get_object_or_404(_con_rating(productos), pk=pk)
    if not producto.activo and not puede_publicar(request.user):
        messages.info(request, "Ese producto ya no está disponible.")
        return redirect("lista")

    relacionados = (
        _con_rating(Producto.objects.filter(activo=True, categoria=producto.categoria).exclude(pk=producto.pk))
        .select_related("marca")
        .prefetch_related("imagenes")[:4]
    )

    mi_resena = None
    if request.user.is_authenticated:
        mi_resena = Resena.objects.filter(producto=producto, usuario=request.user).first()

    return render(request, "detalle.html", {
        "p": producto,
        "relacionados": relacionados,
        "mi_resena": mi_resena,
        "form_resena": ResenaForm(instance=mi_resena),
    })


@login_required
@require_POST
def resena_crear(request, pk):
    producto = get_object_or_404(Producto, pk=pk, activo=True)
    form = ResenaForm(request.POST)
    if form.is_valid():
        Resena.objects.update_or_create(
            producto=producto,
            usuario=request.user,
            defaults={
                "calificacion": form.cleaned_data["calificacion"],
                "comentario": form.cleaned_data["comentario"],
                "aprobada": True,
            },
        )
        messages.success(request, "¡Gracias! Tu reseña ya está publicada.")
    else:
        errores = " ".join(e for lista_errores in form.errors.values() for e in lista_errores)
        messages.error(request, f"No pudimos publicar tu reseña. {errores}")
    return redirect(reverse("detalle", args=[producto.pk]) + "#resenas")


# ---------------------------- Cuenta ----------------------------

CAPTCHA_TTL = 10 * 60          # la pregunta vale 10 minutos
CAPTCHA_MIN_SEGUNDOS = 2       # evita envíos automáticos instantáneos


def _nuevo_captcha(request):
    """Genera una pregunta nueva y devuelve el texto que se muestra al usuario."""
    a = random.randint(2, 9)
    b = random.randint(2, 9)
    request.session["registro_captcha"] = {"respuesta": a + b, "creado": time.time()}
    return f"¿Cuánto es {a} + {b}?"


def registro(request):
    if request.method == "POST":
        form = RegistroForm(request.POST)
        error_captcha = ""
        captcha = request.session.get("registro_captcha")
        inicio = request.session.get("registro_inicio", 0)

        if not captcha:
            error_captcha = "La verificación expiró. Intenta nuevamente."
        elif time.time() - captcha.get("creado", 0) > CAPTCHA_TTL:
            error_captcha = "La verificación expiró. Responde la nueva pregunta."
        elif time.time() - inicio < CAPTCHA_MIN_SEGUNDOS:
            error_captcha = "Espera un momento antes de enviar el formulario."
        else:
            try:
                respuesta = int(request.POST.get("verificacion", ""))
            except (TypeError, ValueError):
                respuesta = None
            if respuesta != captcha.get("respuesta"):
                error_captcha = "La respuesta de verificación no es correcta."

        if form.is_valid() and not error_captcha:
            usuario = form.save()
            request.session.pop("registro_captcha", None)
            request.session.pop("registro_inicio", None)
            login(request, usuario)
            messages.success(request, f"¡Bienvenido, {usuario.username}! Tu cuenta está lista.")
            return redirect("lista")

        if error_captcha:
            form.add_error("verificacion", error_captcha)
        pregunta_captcha = _nuevo_captcha(request)
    else:
        form = RegistroForm()
        request.session["registro_inicio"] = time.time()
        pregunta_captcha = _nuevo_captcha(request)

    return render(request, "registration/registro.html", {
        "form": form,
        "pregunta_captcha": pregunta_captcha,
    })


@login_required
def perfil(request):
    perfil_obj, _ = Perfil.objects.get_or_create(usuario=request.user)
    if request.method == "POST":
        form = PerfilForm(request.POST, instance=perfil_obj)
        if form.is_valid():
            form.save()
            messages.success(request, "Tus datos se guardaron correctamente.")
            return redirect("perfil")
    else:
        form = PerfilForm(instance=perfil_obj)
    return render(request, "perfil.html", {"form": form, "perfil": perfil_obj})


# ---------------------------- Carrito ----------------------------

def carrito_ver(request):
    carrito = Carrito(request)
    items = carrito.items()
    subtotal = carrito.total(items)
    gratisd = settings.ENVIO_GRATIS_DESDE
    if not items or not gratisd:
        faltante = 0
    else:
        faltante = max(0, gratisd - subtotal)
    envio_estimado = _costo_envio(subtotal, Pedido.Entrega.DESPACHO) if items else 0
    return render(request, "carrito.html", {
        "items": items,
        "total": subtotal,
        "subtotal": subtotal,
        "envio_estimado": envio_estimado,
        "envio_gratis": bool(items) and gratisd and subtotal >= gratisd,
        "faltante_envio_gratis": faltante,
        "problema_stock": any(i["sin_stock"] or i["excede_stock"] for i in items),
    })


@require_POST
def carrito_agregar(request, pk):
    producto = get_object_or_404(Producto, pk=pk, activo=True)
    try:
        cantidad = max(1, int(request.POST.get("cantidad", 1)))
    except (TypeError, ValueError):
        cantidad = 1
    agregado = Carrito(request).agregar(producto.pk, cantidad)
    if agregado == 0:
        messages.error(
            request,
            f"“{producto.nombre}” no tiene stock disponible o ya alcanzaste el máximo permitido.",
        )
    elif agregado < cantidad:
        messages.warning(
            request,
            f"“{producto.nombre}”: solo se agregaron {agregado} unidad(es) por disponibilidad de stock.",
        )
    else:
        messages.success(request, f"“{producto.nombre}” se agregó al carrito.")
    if request.POST.get("ir_a") == "checkout" and agregado:
        return redirect("checkout")
    return redirect(_siguiente(request, "carrito"))


@require_POST
def carrito_actualizar(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    try:
        cantidad = int(request.POST.get("cantidad", 1))
    except (TypeError, ValueError):
        cantidad = 1
    if cantidad > producto.stock:
        messages.warning(
            request,
            f"“{producto.nombre}”: la cantidad se ajustó al stock disponible ({producto.stock}).",
        )
    Carrito(request).fijar(pk, cantidad)
    return redirect("carrito")


@require_POST
def carrito_quitar(request, pk):
    Carrito(request).quitar(pk)
    messages.info(request, "Producto eliminado del carrito.")
    return redirect("carrito")


# ---------------------------- Pago ----------------------------

@login_required
def checkout(request):
    carrito = Carrito(request)
    items = carrito.items()
    if not items:
        messages.error(request, "Tu carrito está vacío.")
        return redirect("carrito")

    perfil_obj, _ = Perfil.objects.get_or_create(usuario=request.user)

    if request.method == "POST":
        form = DatosEnvioForm(request.POST)
        if form.is_valid():
            datos = form.cleaned_data
            subtotal = carrito.total(items)
            metodo = datos["metodo_entrega"]
            costo = _costo_envio(subtotal, metodo)
            total = subtotal + costo
            lineas = {i["producto"].pk: i["cantidad"] for i in items}

            with transaction.atomic():
                ok, error_stock = _reservar_stock(lineas)
                if not ok:
                    messages.error(request, error_stock)
                    return redirect("carrito")
                pedido = Pedido.objects.create(
                    usuario=request.user,
                    subtotal=subtotal,
                    costo_envio=costo,
                    total=total,
                    metodo_entrega=metodo,
                    nombre_contacto=datos["nombre_contacto"],
                    email_contacto=datos["email_contacto"],
                    telefono=datos["telefono"],
                    region=datos.get("region", ""),
                    comuna=datos.get("comuna", ""),
                    direccion=datos.get("direccion", ""),
                    referencia=datos.get("referencia", ""),
                    nota_cliente=datos.get("nota_cliente", ""),
                    buy_order=uuid.uuid4().hex[:20],
                    stock_descontado=True,
                )
                ItemPedido.objects.bulk_create([
                    ItemPedido(
                        pedido=pedido,
                        producto=i["producto"],
                        nombre=i["producto"].nombre,
                        pn=i["producto"].pn,
                        precio_unitario=i["producto"].precio,
                        cantidad=i["cantidad"],
                    )
                    for i in items
                ])

            # Recordamos los datos para la próxima compra.
            perfil_obj.telefono = datos["telefono"]
            if metodo == Pedido.Entrega.DESPACHO:
                perfil_obj.region = datos.get("region") or perfil_obj.region
                perfil_obj.comuna = datos.get("comuna") or perfil_obj.comuna
                perfil_obj.direccion = datos.get("direccion") or perfil_obj.direccion
                perfil_obj.referencia = datos.get("referencia") or perfil_obj.referencia
            perfil_obj.save()

            return_url = request.build_absolute_uri(reverse("webpay_retorno"))
            try:
                url, token = webpay.crear(pedido.buy_order, str(request.user.pk), pedido.total, return_url)
            except Exception:
                logger.exception("No se pudo crear la transacción Webpay (pedido %s)", pedido.pk)
                with transaction.atomic():
                    _restaurar_stock(pedido)
                    pedido.estado = Pedido.Estado.RECHAZADO
                    pedido.save(update_fields=["estado"])
                messages.error(request, "No pudimos iniciar el pago. Intenta nuevamente en unos minutos.")
                return redirect("carrito")

            pedido.token = token
            pedido.save(update_fields=["token"])
            request.session["pedido_pendiente"] = pedido.pk
            return render(request, "webpay_redirect.html", {"url": url, "token": token})
    else:
        form = DatosEnvioForm(initial={
            "nombre_contacto": request.user.get_full_name() or request.user.username,
            "email_contacto": request.user.email,
            "telefono": perfil_obj.telefono,
            "region": perfil_obj.region,
            "comuna": perfil_obj.comuna,
            "direccion": perfil_obj.direccion,
            "referencia": perfil_obj.referencia,
            "metodo_entrega": Pedido.Entrega.DESPACHO,
        })

    subtotal = carrito.total(items)
    return render(request, "checkout.html", {
        "form": form,
        "items": items,
        "subtotal": subtotal,
        "envio_estimado": _costo_envio(subtotal, Pedido.Entrega.DESPACHO),
        "perfil": perfil_obj,
    })


@csrf_exempt  # Transbank vuelve aquí con un POST desde otro dominio
def webpay_retorno(request):
    datos = request.POST if request.method == "POST" else request.GET
    token_ws = datos.get("token_ws")
    tbk_token = datos.get("TBK_TOKEN")
    orden = datos.get("TBK_ORDEN_COMPRA")

    pedido = None
    token = token_ws or tbk_token
    if token:
        pedido = Pedido.objects.filter(token=token).first()
    if pedido is None and orden:
        pedido = Pedido.objects.filter(buy_order=orden).first()
    if pedido is None:
        messages.error(request, "No pudimos identificar el pago.")
        return redirect("lista")

    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
        if pedido.estado == Pedido.Estado.PENDIENTE:       # idempotente: no confirma dos veces
            if token_ws and not tbk_token:
                _confirmar_pago(pedido, token_ws)           # flujo normal
            else:
                pedido.estado = Pedido.Estado.ANULADO       # el cliente abortó, se agotó el tiempo o hubo error
                _restaurar_stock(pedido)
                pedido.save(update_fields=["estado"])

    # Redirección (GET) para que el navegador vuelva a enviar la cookie de sesión del cliente.
    return redirect("pedido_detalle", pk=pedido.pk)


def _confirmar_pago(pedido, token):
    try:
        r = webpay.confirmar(token)
    except Exception:
        # Sin respuesta de Transbank: se deja PENDIENTE para revisarlo (en el admin o consultando el estado).
        logger.exception("Error al confirmar Webpay (pedido %s)", pedido.pk)
        return

    autorizado = (
        r.get("status") == "AUTHORIZED"
        and r.get("response_code") == 0
        and int(r.get("amount", -1)) == pedido.total
        and r.get("buy_order") == pedido.buy_order
    )
    if autorizado:
        pedido.estado = Pedido.Estado.PAGADO
        pedido.pagado_en = timezone.now()
        pedido.codigo_autorizacion = str(r.get("authorization_code", ""))[:20]
        pedido.tarjeta_ultimos4 = str((r.get("card_detail") or {}).get("card_number", ""))[-4:]
        pedido.tipo_pago = str(r.get("payment_type_code", ""))[:4]
        pedido.cuotas = int(r.get("installments_number") or 0)
    else:
        pedido.estado = Pedido.Estado.RECHAZADO
        _restaurar_stock(pedido)
    pedido.save()


# ---------------------------- Pedidos del cliente ----------------------------

def _pasos_pedido(pedido):
    estados = list(FLUJO_ESTADOS)
    if pedido.metodo_entrega == Pedido.Entrega.RETIRO:
        estados.remove(Pedido.Estado.ENVIADO)
    try:
        actual = estados.index(pedido.estado)
    except ValueError:
        actual = -1
    etiquetas = dict(Pedido.Estado.choices)
    return [
        {"estado": estado, "label": etiquetas[estado], "hecho": i <= actual, "actual": i == actual}
        for i, estado in enumerate(estados)
    ]


@login_required
def pedido_detalle(request, pk):
    qs = Pedido.objects.select_related("responsable").prefetch_related("items")
    if not puede_gestionar_pedidos(request.user):
        qs = qs.filter(usuario=request.user)
    pedido = get_object_or_404(qs, pk=pk)

    # Recién ahora vaciamos el carrito, y solo si el pago salió bien.
    if pedido.estado == Pedido.Estado.PAGADO and request.session.get("pedido_pendiente") == pedido.pk:
        Carrito(request).vaciar()
        request.session.pop("pedido_pendiente", None)
        messages.success(request, "¡Pago confirmado! Tu pedido quedó registrado.")

    return render(request, "pedido.html", {
        "pedido": pedido,
        "pasos": _pasos_pedido(pedido),
        "estados": Pedido.Estado.choices,
    })


@login_required
def mis_pedidos(request):
    pedidos = request.user.pedidos.prefetch_related("items")
    estado = request.GET.get("estado", "")
    if estado in Pedido.Estado.values:
        pedidos = pedidos.filter(estado=estado)
    counts = request.user.pedidos.aggregate(**{
        f"total_{clave}": Count("id", filter=Q(estado=clave)) for clave in Pedido.Estado.values
    })
    total_pedidos = request.user.pedidos.count()
    etiquetas_cortas = {
        "pendiente": "Pendiente de pago",
        "pagado": "Pagado",
        "preparando": "En preparación",
        "listo": "Listos",
        "enviado": "Enviados",
        "entregado": "Entregados",
        "rechazado": "Rechazados",
        "anulado": "Anulados",
    }
    tabs = [{"valor": "", "label": "Todos", "n": total_pedidos}]
    tabs += [
        {"valor": valor, "label": etiquetas_cortas.get(valor, etiqueta), "n": counts.get(f"total_{valor}", 0)}
        for valor, etiqueta in Pedido.Estado.choices
    ]
    return render(request, "mis_pedidos.html", {
        "pedidos": pedidos,
        "estado": estado,
        "estados": Pedido.Estado.choices,
        "tabs": tabs,
        "total_pedidos": total_pedidos,
    })


# ---------------------------- Panel interno y gestión de pedidos ----------------------------

@requiere_rol("vendedor", "jefe", "administrador")
def panel(request):
    contexto = {
        "productos_recientes": Producto.objects.select_related("marca").order_by("-creado")[:6],
        "productos_total": Producto.objects.count(),
    }
    if puede_gestionar_pedidos(request.user):
        contexto.update({
            "pedidos_por_preparar": Pedido.objects.filter(
                estado__in=[Pedido.Estado.PAGADO, Pedido.Estado.PREPARANDO]
            ).count(),
            "pedidos_listos": Pedido.objects.filter(estado=Pedido.Estado.LISTO).count(),
            "pedidos_recientes": (
                Pedido.objects.select_related("usuario", "responsable")
                .prefetch_related("items")[:6]
            ),
            "mis_pedidos_responsable": Pedido.objects.filter(responsable=request.user).exclude(
                estado__in=[Pedido.Estado.ENTREGADO, Pedido.Estado.ANULADO, Pedido.Estado.RECHAZADO]
            ).count(),
        })
    if puede_administrar(request.user):
        contexto.update({
            "usuarios_total": User.objects.count(),
            "usuarios_internos": Perfil.objects.exclude(rol=Perfil.Rol.CLIENTE).count(),
            "usuarios_inactivos": User.objects.filter(is_active=False).count(),
        })
    return render(request, "panel.html", contexto)


@requiere_rol("vendedor", "jefe", "administrador")
def gestion_pedidos(request):
    pedidos = Pedido.objects.select_related("usuario", "responsable").prefetch_related("items")
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "")
    responsable = request.GET.get("responsable", "")
    if q:
        filtro = (
            Q(buy_order__icontains=q)
            | Q(nombre_contacto__icontains=q)
            | Q(email_contacto__icontains=q)
            | Q(usuario__username__icontains=q)
            | Q(usuario__email__icontains=q)
        )
        if q.isdigit():
            filtro |= Q(pk=int(q))
        pedidos = pedidos.filter(filtro)
    if estado in Pedido.Estado.values:
        pedidos = pedidos.filter(estado=estado)
    if responsable == "mi":
        pedidos = pedidos.filter(responsable=request.user)
    elif responsable == "sin":
        pedidos = pedidos.filter(responsable__isnull=True)

    counts = Pedido.objects.aggregate(**{
        f"total_{clave}": Count("id", filter=Q(estado=clave)) for clave in Pedido.Estado.values
    })
    page = Paginator(pedidos, 20).get_page(request.GET.get("page"))
    return render(request, "gestion_pedidos.html", {
        "page": page,
        "q": q,
        "estado": estado,
        "responsable": responsable,
        "estados": Pedido.Estado.choices,
        "counts": counts,
        "total_pedidos": Pedido.objects.count(),
        "sin_responsable": Pedido.objects.filter(responsable__isnull=True).count(),
        "pendientes": counts.get("total_pagado", 0) + counts.get("total_preparando", 0),
    })


@requiere_rol("vendedor", "jefe", "administrador")
@require_POST
def pedido_estado(request, pk):
    nuevo = request.POST.get("estado", "")
    if nuevo not in Pedido.Estado.values:
        messages.error(request, "Estado no válido.")
        return redirect(_siguiente(request, "gestion_pedidos"))

    with transaction.atomic():
        pedido = get_object_or_404(
            Pedido.objects.select_for_update().prefetch_related("items"), pk=pk
        )
        ok, error_stock = _sincronizar_stock_estado(pedido, nuevo)
        if not ok:
            messages.error(request, error_stock)
            return redirect(_siguiente(request, "gestion_pedidos"))

        pedido.estado = nuevo
        pedido.responsable = request.user
        if nuevo in ESTADOS_CON_VENTA and not pedido.pagado_en:
            pedido.pagado_en = timezone.now()
        nota = request.POST.get("nota_interna")
        if nota is not None:
            pedido.nota_interna = nota.strip()
        seguimiento = request.POST.get("seguimiento")
        if seguimiento is not None:
            pedido.seguimiento = seguimiento.strip()
        pedido.save()
        messages.success(request, f"Pedido #{pedido.pk} actualizado a “{pedido.get_estado_display()}”.")
    return redirect(_siguiente(request, "gestion_pedidos"))


@requiere_rol("vendedor", "jefe", "administrador")
def pedido_crear(request):
    """Crea una orden manual (venta presencial, telefónica o por WhatsApp)."""
    if request.method == "POST":
        form = PedidoManualForm(request.POST)
        formset = LineaPedidoFormSet(request.POST, prefix="lineas")
        if form.is_valid() and formset.is_valid():
            lineas = _lineas_desde_formset(formset)
            if not lineas:
                form.add_error(None, "Agrega al menos un producto a la orden.")
            else:
                estado = form.cleaned_data["estado"]
                con_stock = estado not in (Pedido.Estado.RECHAZADO, Pedido.Estado.ANULADO)
                with transaction.atomic():
                    productos = {
                        p.pk: p
                        for p in Producto.objects.select_for_update().filter(pk__in=lineas)
                    }
                    if len(productos) != len(lineas):
                        form.add_error(None, "Uno de los productos seleccionados ya no existe.")
                    elif con_stock:
                        ok, error_stock = _reservar_stock(lineas)
                        if not ok:
                            form.add_error(None, error_stock)
                    if not form.errors:
                        subtotal = sum(
                            productos[pk].precio * cantidad
                            for pk, cantidad in lineas.items()
                        )
                        costo = _costo_envio(subtotal, form.cleaned_data["metodo_entrega"])
                        pedido = form.save(commit=False)
                        pedido.subtotal = subtotal
                        pedido.costo_envio = costo
                        pedido.total = subtotal + costo
                        pedido.buy_order = "MAN-" + uuid.uuid4().hex[:20]
                        pedido.stock_descontado = con_stock
                        pedido.responsable = request.user
                        if pedido.estado in ESTADOS_CON_VENTA:
                            pedido.pagado_en = timezone.now()
                        _completar_contacto_pedido(pedido)
                        pedido.save()
                        ItemPedido.objects.bulk_create([
                            ItemPedido(
                                pedido=pedido,
                                producto=productos[pk],
                                nombre=productos[pk].nombre,
                                pn=productos[pk].pn,
                                precio_unitario=productos[pk].precio,
                                cantidad=cantidad,
                            )
                            for pk, cantidad in lineas.items()
                        ])
                        messages.success(request, f"Orden #{pedido.pk} creada correctamente.")
                        return redirect("pedido_detalle", pk=pedido.pk)
    else:
        form = PedidoManualForm(initial={
            "estado": Pedido.Estado.PAGADO,
            "metodo_entrega": Pedido.Entrega.DESPACHO,
        })
        formset = LineaPedidoFormSet(prefix="lineas")

    return render(request, "pedido_form.html", {
        "form": form,
        "formset": formset,
        "titulo": "Nueva orden manual",
        "es_edicion": False,
    })


@requiere_rol("vendedor", "jefe", "administrador")
def pedido_editar(request, pk):
    """Edita datos, estado y entrega de una orden; los ítems se mantienen como snapshot."""
    pedido = get_object_or_404(Pedido.objects.prefetch_related("items"), pk=pk)
    if request.method == "POST":
        form = PedidoManualForm(request.POST, instance=pedido)
        if form.is_valid():
            datos = form.cleaned_data
            with transaction.atomic():
                pedido_lock = (
                    Pedido.objects.select_for_update().prefetch_related("items").get(pk=pk)
                )
                ok, error_stock = _sincronizar_stock_estado(pedido_lock, datos["estado"])
                if not ok:
                    form.add_error(None, error_stock)
                else:
                    for campo in (
                        "usuario", "estado", "metodo_entrega", "nombre_contacto",
                        "email_contacto", "telefono", "region", "comuna", "direccion",
                        "referencia", "nota_cliente", "nota_interna", "seguimiento",
                    ):
                        setattr(pedido_lock, campo, datos[campo])
                    pedido = pedido_lock
                    pedido.subtotal = sum(i.subtotal for i in pedido.items.all())
                    pedido.costo_envio = _costo_envio(pedido.subtotal, pedido.metodo_entrega)
                    pedido.total = pedido.subtotal + pedido.costo_envio
                    pedido.responsable = request.user
                    if pedido.estado in ESTADOS_CON_VENTA and not pedido.pagado_en:
                        pedido.pagado_en = timezone.now()
                    _completar_contacto_pedido(pedido)
                    pedido.save()
                    messages.success(request, f"Orden #{pedido.pk} actualizada.")
                    return redirect("pedido_detalle", pk=pedido.pk)
    else:
        form = PedidoManualForm(instance=pedido)

    return render(request, "pedido_form.html", {
        "form": form,
        "pedido": pedido,
        "items": pedido.items.all(),
        "titulo": f"Editar orden #{pedido.pk}",
        "es_edicion": True,
    })


# ---------------------------- Gestión de usuarios (solo administrador) ----------------------------

@requiere_rol("administrador")
def gestion_usuarios(request):
    usuarios = User.objects.select_related("perfil").annotate(
        n_pedidos=Count("pedidos", distinct=True),
        total_comprado=Sum(
            "pedidos__total", filter=Q(pedidos__estado__in=ESTADOS_CON_VENTA)
        ),
    )
    q = request.GET.get("q", "").strip()
    rol = request.GET.get("rol", "")
    estado = request.GET.get("estado", "")
    if q:
        usuarios = usuarios.filter(
            Q(username__icontains=q) | Q(email__icontains=q)
            | Q(first_name__icontains=q) | Q(last_name__icontains=q)
        )
    if rol in Perfil.Rol.values:
        usuarios = usuarios.filter(perfil__rol=rol)
    if estado == "activos":
        usuarios = usuarios.filter(is_active=True)
    elif estado == "inactivos":
        usuarios = usuarios.filter(is_active=False)

    page = Paginator(usuarios.order_by("-date_joined"), 20).get_page(request.GET.get("page"))
    return render(request, "gestion_usuarios.html", {
        "page": page,
        "q": q,
        "rol": rol,
        "estado": estado,
        "roles": Perfil.Rol.choices,
        "total_usuarios": User.objects.count(),
        "total_internos": Perfil.objects.exclude(rol=Perfil.Rol.CLIENTE).count(),
        "total_clientes": Perfil.objects.filter(rol=Perfil.Rol.CLIENTE).count(),
        "total_inactivos": User.objects.filter(is_active=False).count(),
    })


@requiere_rol("administrador")
def gestion_usuario(request, pk):
    usuario = get_object_or_404(User.objects.select_related("perfil"), pk=pk)
    perfil_obj, _ = Perfil.objects.get_or_create(usuario=usuario)
    pedidos = usuario.pedidos.prefetch_related("items").order_by("-creado")
    total_comprado = pedidos.filter(estado__in=ESTADOS_CON_VENTA).aggregate(
        total=Sum("total")
    )["total"] or 0
    ultimo_con_direccion = pedidos.exclude(direccion="").first()
    return render(request, "gestion_usuario.html", {
        "usuario": usuario,
        "perfil": perfil_obj,
        "pedidos": pedidos[:20],
        "n_pedidos": pedidos.count(),
        "total_comprado": total_comprado,
        "ultimo_con_direccion": ultimo_con_direccion,
        "form_rol": RolForm(initial={"rol": perfil_obj.rol}),
        "es_yo": usuario == request.user,
        "protegido": usuario.is_superuser and not request.user.is_superuser,
    })


@requiere_rol("administrador")
@require_POST
def usuario_rol(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    perfil_obj, _ = Perfil.objects.get_or_create(usuario=usuario)
    if usuario.is_superuser and not request.user.is_superuser:
        messages.error(request, "Solo un superusuario puede modificar a otro superusuario.")
    elif usuario == request.user:
        messages.error(request, "No puedes cambiar tu propio rol.")
    else:
        form = RolForm(request.POST)
        if form.is_valid():
            perfil_obj.rol = form.cleaned_data["rol"]
            perfil_obj.save(update_fields=["rol", "actualizado"])
            messages.success(
                request,
                f"Rol de {usuario.username} actualizado a “{perfil_obj.get_rol_display()}”.",
            )
        else:
            messages.error(request, "Rol no válido.")
    return redirect("gestion_usuario", pk=usuario.pk)


@requiere_rol("administrador")
@require_POST
def usuario_estado(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    accion = request.POST.get("accion", "")
    if usuario.is_superuser and not request.user.is_superuser:
        messages.error(request, "Solo un superusuario puede modificar a otro superusuario.")
    elif usuario == request.user:
        messages.error(request, "No puedes desactivar tu propia cuenta.")
    elif accion not in ("activar", "desactivar"):
        messages.error(request, "Acción no válida.")
    else:
        usuario.is_active = accion == "activar"
        usuario.save(update_fields=["is_active"])
        if usuario.is_active:
            messages.success(request, f"Cuenta de {usuario.username} reactivada.")
        else:
            messages.warning(request, f"Cuenta de {usuario.username} desactivada. Ya no podrá ingresar.")
    return redirect("gestion_usuario", pk=usuario.pk)


@requiere_rol("administrador")
@require_POST
def usuario_restaurar(request, pk):
    """Recupera teléfono y dirección del último pedido con despacho del usuario."""
    usuario = get_object_or_404(User, pk=pk)
    if usuario.is_superuser and not request.user.is_superuser:
        messages.error(request, "Solo un superusuario puede modificar a otro superusuario.")
        return redirect("gestion_usuario", pk=usuario.pk)

    perfil_obj, _ = Perfil.objects.get_or_create(usuario=usuario)
    pedido = usuario.pedidos.exclude(direccion="").order_by("-creado").first()
    if pedido is None:
        messages.error(request, "No hay pedidos con dirección registrada para restaurar.")
        return redirect("gestion_usuario", pk=usuario.pk)

    if pedido.telefono:
        perfil_obj.telefono = pedido.telefono
    if pedido.region:
        perfil_obj.region = pedido.region
    if pedido.comuna:
        perfil_obj.comuna = pedido.comuna
    if pedido.direccion:
        perfil_obj.direccion = pedido.direccion
    if pedido.referencia:
        perfil_obj.referencia = pedido.referencia
    perfil_obj.save()

    if not usuario.email and pedido.email_contacto:
        usuario.email = pedido.email_contacto
        usuario.save(update_fields=["email"])

    messages.success(
        request,
        f"Datos de contacto y dirección restaurados desde el pedido #{pedido.pk}.",
    )
    return redirect("gestion_usuario", pk=usuario.pk)


# ---------------------------- Productos (vendedor, jefe y administrador) ----------------------------

def _guardar_galeria(request, producto):
    archivos = request.FILES.getlist("imagenes")
    if not archivos:
        return
    ya = producto.imagenes.count() + (1 if producto.imagen else 0)
    disponibles = max(0, MAX_IMAGENES_PRODUCTO - ya)
    if disponibles == 0:
        messages.warning(
            request,
            f"“{producto.nombre}” ya tiene {MAX_IMAGENES_PRODUCTO} imágenes (el máximo). "
            "Elimina una para agregar otra.",
        )
        return
    if len(archivos) > disponibles:
        messages.warning(
            request,
            f"Solo se agregaron {disponibles} imágenes para no superar el máximo de "
            f"{MAX_IMAGENES_PRODUCTO} por producto.",
        )
    agregadas = 0
    for archivo in archivos[:disponibles]:
        if archivo.size > MAX_MB * 1024 * 1024:
            messages.warning(request, f"“{archivo.name}” pesa más de {MAX_MB} MB y se omitió.")
            continue
        try:
            ImagenProducto.objects.create(
                producto=producto, imagen=archivo, alt=producto.nombre, orden=ya + agregadas
            )
            agregadas += 1
        except Exception:
            logger.exception("No se pudo procesar la imagen %s", archivo.name)
            messages.warning(request, f"No pudimos procesar “{archivo.name}”. Usa JPG, PNG o WebP.")
    if agregadas:
        messages.success(request, f"Se agregaron {agregadas} imagen(es) a la galería.")


@requiere_rol("vendedor", "jefe", "administrador")
def gestion_productos(request):
    productos = Producto.objects.select_related("categoria", "marca")
    q = request.GET.get("q", "").strip()
    cat = request.GET.get("categoria", "")
    estado = request.GET.get("estado", "")
    if q:
        productos = productos.filter(
            Q(nombre__icontains=q) | Q(pn__icontains=q) | Q(marca__nombre__icontains=q)
        )
    if cat.isdigit():
        productos = productos.filter(categoria_id=cat)
    if estado == "activos":
        productos = productos.filter(activo=True)
    elif estado == "inactivos":
        productos = productos.filter(activo=False)
    elif estado == "sin_stock":
        productos = productos.filter(stock=0)
    elif estado == "stock_bajo":
        productos = productos.filter(stock__gt=0, stock__lte=3)

    counts = Producto.objects.aggregate(
        total=Count("id"),
        activos=Count("id", filter=Q(activo=True)),
        inactivos=Count("id", filter=Q(activo=False)),
        sin_stock=Count("id", filter=Q(stock=0)),
        stock_bajo=Count("id", filter=Q(stock__gt=0, stock__lte=3)),
    )
    page = Paginator(productos.order_by("-creado"), 20).get_page(request.GET.get("page"))
    return render(request, "gestion_productos.html", {
        "page": page,
        "q": q,
        "cat": cat,
        "estado": estado,
        "categorias": Categoria.objects.all(),
        "counts": counts,
    })


@requiere_rol("administrador")
@require_POST
def producto_estado(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    producto.activo = not producto.activo
    producto.save(update_fields=["activo"])
    if producto.activo:
        messages.success(request, f"“{producto.nombre}” está visible en la tienda.")
    else:
        messages.warning(request, f"“{producto.nombre}” fue inhabilitado y ya no se muestra a los clientes.")
    return redirect(_siguiente(request, "gestion_productos"))


@requiere_rol("vendedor", "jefe", "administrador")
@require_POST
def producto_stock(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    try:
        stock = int(request.POST.get("stock", ""))
    except (TypeError, ValueError):
        messages.error(request, "Ingresa un número válido de unidades.")
        return redirect(_siguiente(request, "gestion_productos"))
    if stock < 0:
        messages.error(request, "El stock no puede ser negativo.")
        return redirect(_siguiente(request, "gestion_productos"))
    producto.stock = min(stock, 999999)
    producto.save(update_fields=["stock"])
    messages.success(request, f"Stock de “{producto.nombre}” actualizado a {producto.stock} unidad(es).")
    return redirect(_siguiente(request, "gestion_productos"))


@requiere_rol("vendedor", "jefe", "administrador")
def producto_crear(request):
    form = ProductoForm(
        request.POST or None, request.FILES or None,
        permitir_activo=puede_administrar(request.user),
    )
    if request.method == "POST" and form.is_valid():
        producto = form.save()
        _guardar_galeria(request, producto)
        messages.success(request, "Producto creado.")
        return redirect("detalle", pk=producto.pk)
    return render(request, "form_producto.html", {"form": form, "titulo": "Nuevo producto"})


@requiere_rol("vendedor", "jefe", "administrador")
def producto_editar(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    form = ProductoForm(
        request.POST or None, request.FILES or None, instance=producto,
        permitir_activo=puede_administrar(request.user),
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        _guardar_galeria(request, producto)
        messages.success(request, "Producto actualizado.")
        return redirect("detalle", pk=pk)
    return render(request, "form_producto.html", {
        "form": form,
        "titulo": "Editar producto",
        "producto": producto,
        "imagenes": producto.imagenes.all(),
    })


@requiere_rol("vendedor", "jefe", "administrador")
@require_POST
def imagen_borrar(request, pk):
    imagen = get_object_or_404(ImagenProducto.objects.select_related("producto"), pk=pk)
    producto_pk = imagen.producto_id
    imagen.delete()
    messages.success(request, "Imagen eliminada.")
    return redirect("producto_editar", pk=producto_pk)


@requiere_rol("jefe", "administrador")
def producto_borrar(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    if request.method == "POST":
        producto.delete()
        messages.success(request, "Producto eliminado.")
        return redirect("lista")
    return render(request, "confirmar_borrar.html", {"p": producto})


# ---------------------------- Páginas institucionales ----------------------------

def quienes_somos(request):
    return render(request, "paginas/quienes_somos.html")


def como_comprar(request):
    return render(request, "paginas/como_comprar.html")


def resenas(request):
    qs = Resena.objects.filter(aprobada=True).select_related("producto", "usuario")
    total = qs.count()
    promedio = qs.aggregate(promedio=Avg("calificacion"))["promedio"] or 0
    distribucion = qs.aggregate(**{
        f"estrellas_{n}": Count("id", filter=Q(calificacion=n)) for n in range(5, 0, -1)
    })
    barras = [
        {
            "n": n,
            "cantidad": distribucion[f"estrellas_{n}"],
            "pct": round(distribucion[f"estrellas_{n}"] * 100 / total, 1) if total else 0,
        }
        for n in range(5, 0, -1)
    ]
    page = Paginator(qs, 9).get_page(request.GET.get("page"))
    return render(request, "paginas/resenas.html", {
        "page": page,
        "promedio": promedio,
        "total_resenas": total,
        "barras": barras,
    })


def contacto(request):
    if request.method == "POST":
        form = ContactoForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                "¡Mensaje enviado! Te responderemos a la brevedad en horario de atención.",
            )
            return redirect("contacto")
    else:
        form = ContactoForm()
    return render(request, "paginas/contacto.html", {"form": form})


def terminos(request):
    return render(request, "paginas/terminos.html")


def envios(request):
    return render(request, "paginas/envios.html")


def devoluciones(request):
    return render(request, "paginas/devoluciones.html")
