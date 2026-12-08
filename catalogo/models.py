import logging
import os
from io import BytesIO

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

MAX_LADO = 1200          # px del lado más largo
CALIDAD_WEBP = 82        # 75-85 es un buen equilibrio peso/calidad
MAX_IMAGENES_PRODUCTO = 5  # imágenes extra además de la portada (total máximo 5)

REGIONES = [
    ("Arica y Parinacota", "Arica y Parinacota"),
    ("Tarapacá", "Tarapacá"),
    ("Antofagasta", "Antofagasta"),
    ("Atacama", "Atacama"),
    ("Coquimbo", "Coquimbo"),
    ("Valparaíso", "Valparaíso"),
    ("Metropolitana de Santiago", "Metropolitana de Santiago"),
    ("O'Higgins", "O'Higgins"),
    ("Maule", "Maule"),
    ("Ñuble", "Ñuble"),
    ("Biobío", "Biobío"),
    ("La Araucanía", "La Araucanía"),
    ("Los Ríos", "Los Ríos"),
    ("Los Lagos", "Los Lagos"),
    ("Aysén", "Aysén"),
    ("Magallanes", "Magallanes"),
]


def _optimizar_campo_imagen(campo):
    """Comprime la imagen en WebP y la deja en el storage (sin guardar el modelo)."""
    img = Image.open(campo)
    img = ImageOps.exif_transpose(img)      # respeta la rotación del celular
    img.thumbnail((MAX_LADO, MAX_LADO))      # reduce, nunca agranda
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    buffer = BytesIO()
    img.save(buffer, format="WEBP", quality=CALIDAD_WEBP, method=6)
    nombre = os.path.splitext(os.path.basename(campo.name))[0] + ".webp"
    campo.save(nombre, ContentFile(buffer.getvalue()), save=False)


def _borrar_archivo_storage(storage, nombre):
    """Elimina el archivo del storage activo (disco local o R2)."""
    if not nombre:
        return
    try:
        storage.delete(nombre)
    except Exception:
        # No impedimos borrar el registro de la base si R2 falla; queda el log.
        logger.exception("No se pudo eliminar el archivo de imágenes: %s", nombre)


class Categoria(models.Model):
    nombre = models.CharField(max_length=80, unique=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Marca(models.Model):
    nombre = models.CharField(max_length=80, unique=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    nombre = models.CharField(max_length=200)
    descripcion_corta = models.CharField(
        "Descripción corta", max_length=180, blank=True,
        help_text="Frase breve que se muestra en las tarjetas del catálogo.",
    )
    descripcion = models.TextField("Descripción", blank=True)
    especificaciones = models.TextField(
        blank=True,
        help_text="Una característica por línea. Ej: Medida: 205/55 R16",
    )
    precio = models.PositiveIntegerField(help_text="Valor en CLP, sin decimales")
    stock = models.PositiveIntegerField(
        "Stock disponible", default=0,
        help_text="Unidades disponibles para vender. Se descuenta al reservar un pedido.",
    )
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name="productos")
    marca = models.ForeignKey(Marca, on_delete=models.PROTECT, related_name="productos")
    pn = models.CharField("PN (número de parte)", max_length=80, db_index=True)
    imagen = models.ImageField("Imagen de portada", upload_to="productos/%Y/%m/", blank=True)
    activo = models.BooleanField(default=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "producto"
        verbose_name_plural = "productos"

    def __str__(self):
        return f"{self.nombre} ({self.pn})"

    @property
    def disponible(self):
        return self.activo and self.stock > 0

    @property
    def stock_bajo(self):
        return 0 < self.stock <= 3

    def save(self, *args, **kwargs):
        imagen_anterior = None
        if self.pk:
            imagen_anterior = (
                Producto.objects.filter(pk=self.pk)
                .values_list("imagen", flat=True)
                .first()
            )
        # Solo procesa cuando se sube una imagen nueva (aún no guardada en el storage)
        if self.imagen and not getattr(self.imagen, "_committed", True):
            _optimizar_campo_imagen(self.imagen)
        super().save(*args, **kwargs)

        # Si se reemplazó o quitó la portada, borra el archivo anterior (también en R2).
        imagen_nueva = getattr(self.imagen, "name", "") or ""
        if imagen_anterior and imagen_anterior != imagen_nueva:
            _borrar_archivo_storage(
                self._meta.get_field("imagen").storage, imagen_anterior
            )

    @property
    def lista_especificaciones(self):
        return [linea.strip() for linea in (self.especificaciones or "").splitlines() if linea.strip()]

    @property
    def galeria(self):
        """Portada + imágenes extra, con un máximo de MAX_IMAGENES_PRODUCTO (5)."""
        fotos = []
        if self.imagen:
            fotos.append({"url": self.imagen.url, "alt": self.nombre})
        for img in self.imagenes.all():
            if len(fotos) >= MAX_IMAGENES_PRODUCTO:
                break
            if img.imagen:
                fotos.append({"url": img.imagen.url, "alt": img.alt or self.nombre})
        return fotos

    @property
    def descripcion_breve(self):
        return self.descripcion_corta or (self.descripcion[:120] if self.descripcion else "")


class ImagenProducto(models.Model):
    """Imágenes adicionales de un producto (máximo 5 en total con la portada)."""

    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name="imagenes")
    imagen = models.ImageField(upload_to="productos/galeria/%Y/%m/")
    alt = models.CharField("Texto alternativo", max_length=200, blank=True)
    orden = models.PositiveSmallIntegerField(default=0)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["orden", "id"]
        verbose_name = "imagen del producto"
        verbose_name_plural = "imágenes del producto"

    def __str__(self):
        return f"Imagen de {self.producto}"

    def clean(self):
        if not self.pk and self.producto_id:
            total = self.producto.imagenes.count() + (1 if self.producto.imagen else 0)
            if total >= MAX_IMAGENES_PRODUCTO:
                raise ValidationError(
                    f"Este producto ya tiene {MAX_IMAGENES_PRODUCTO} imágenes. "
                    "Elimina una antes de agregar otra."
                )

    def save(self, *args, **kwargs):
        # Límite duro, incluso si se crea desde el ORM y no desde un formulario.
        if not self.pk and self.producto_id:
            total = self.producto.imagenes.count() + (1 if self.producto.imagen else 0)
            if total >= MAX_IMAGENES_PRODUCTO:
                raise ValidationError(
                    f"Este producto ya tiene {MAX_IMAGENES_PRODUCTO} imágenes. "
                    "Elimina una antes de agregar otra."
                )
        imagen_anterior = None
        if self.pk:
            imagen_anterior = (
                ImagenProducto.objects.filter(pk=self.pk)
                .values_list("imagen", flat=True)
                .first()
            )
        if self.imagen and not getattr(self.imagen, "_committed", True):
            _optimizar_campo_imagen(self.imagen)
        super().save(*args, **kwargs)

        imagen_nueva = getattr(self.imagen, "name", "") or ""
        if imagen_anterior and imagen_anterior != imagen_nueva:
            _borrar_archivo_storage(
                self._meta.get_field("imagen").storage, imagen_anterior
            )


@receiver(post_delete, sender=ImagenProducto)
def _borrar_archivo_imagen(sender, instance, **kwargs):
    _borrar_archivo_storage(
        instance.imagen.storage, getattr(instance.imagen, "name", "")
    )


@receiver(post_delete, sender=Producto)
def _borrar_portada_producto(sender, instance, **kwargs):
    """Cubre tanto delete() como borrados masivos desde el admin o un QuerySet."""
    _borrar_archivo_storage(
        instance.imagen.storage, getattr(instance.imagen, "name", "")
    )


class Perfil(models.Model):
    """Datos de contacto y dirección del cliente, además de su rol interno."""

    class Rol(models.TextChoices):
        CLIENTE = "cliente", "Cliente"
        VENDEDOR = "vendedor", "Vendedor"
        JEFE = "jefe", "Jefe"
        ADMINISTRADOR = "administrador", "Administrador"

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil"
    )
    rol = models.CharField(
        "Rol interno", max_length=20, choices=Rol.choices, default=Rol.CLIENTE, db_index=True,
        help_text="Solo los roles internos pueden acceder a los paneles de gestión.",
    )
    telefono = models.CharField(max_length=30, blank=True)
    region = models.CharField(max_length=80, choices=REGIONES, blank=True)
    comuna = models.CharField(max_length=80, blank=True)
    direccion = models.CharField("Dirección", max_length=200, blank=True, help_text="Calle y número")
    referencia = models.CharField(
        "Referencia", max_length=200, blank=True,
        help_text="Depto, oficina, entre calles o indicaciones para el repartidor.",
    )
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "perfil"
        verbose_name_plural = "perfiles"

    def __str__(self):
        return f"Perfil de {self.usuario} ({self.get_rol_display()})"

    @property
    def direccion_completa(self):
        partes = [self.direccion, self.comuna, self.region]
        return ", ".join(p for p in partes if p)

    @property
    def es_interno(self):
        return self.rol != self.Rol.CLIENTE

    @property
    def puede_publicar(self):
        return self.rol in (self.Rol.VENDEDOR, self.Rol.JEFE, self.Rol.ADMINISTRADOR)

    @property
    def puede_gestionar_pedidos(self):
        return self.rol in (self.Rol.JEFE, self.Rol.ADMINISTRADOR)

    @property
    def puede_administrar(self):
        return self.rol == self.Rol.ADMINISTRADOR


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def _crear_perfil(sender, instance, created, **kwargs):
    if created:
        Perfil.objects.get_or_create(usuario=instance)


class Pedido(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de pago"
        PAGADO = "pagado", "Pagado"
        PREPARANDO = "preparando", "En preparación"
        LISTO = "listo", "Listo para retirar / despachar"
        ENVIADO = "enviado", "Enviado"
        ENTREGADO = "entregado", "Entregado"
        RECHAZADO = "rechazado", "Rechazado"
        ANULADO = "anulado", "Anulado por el cliente"

    class Entrega(models.TextChoices):
        DESPACHO = "despacho", "Despacho a domicilio"
        RETIRO = "retiro", "Retiro en tienda"

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pedidos")
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)

    # Montos (se congelan al momento de comprar)
    subtotal = models.PositiveIntegerField(default=0, help_text="Suma de productos en CLP")
    costo_envio = models.PositiveIntegerField(default=0, help_text="CLP")
    total = models.PositiveIntegerField(help_text="CLP (productos + envío)")
    stock_descontado = models.BooleanField(
        default=False,
        help_text="Indica si el stock de los productos ya está reservado/descontado en este pedido.",
    )

    # Entrega y contacto
    metodo_entrega = models.CharField(max_length=10, choices=Entrega.choices, default=Entrega.DESPACHO)
    nombre_contacto = models.CharField(max_length=120, blank=True)
    email_contacto = models.EmailField(blank=True)
    telefono = models.CharField(max_length=30, blank=True)
    region = models.CharField(max_length=80, blank=True)
    comuna = models.CharField(max_length=80, blank=True)
    direccion = models.CharField(max_length=200, blank=True)
    referencia = models.CharField(max_length=200, blank=True)
    nota_cliente = models.TextField("Nota del cliente", blank=True)
    nota_interna = models.TextField("Nota interna", blank=True, help_text="Solo visible para el equipo.")

    # Responsable interno del pedido (visible solo para jefes y administradores).
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="pedidos_responsable", verbose_name="Responsable interno",
        help_text="Se asigna automáticamente al usuario interno que actualiza el estado.",
    )

    # Webpay
    buy_order = models.CharField(max_length=26, unique=True)   # Webpay: máx. 26 caracteres
    token = models.CharField(max_length=100, blank=True, db_index=True)
    codigo_autorizacion = models.CharField(max_length=20, blank=True)
    tarjeta_ultimos4 = models.CharField(max_length=4, blank=True)
    tipo_pago = models.CharField(max_length=4, blank=True)
    cuotas = models.PositiveSmallIntegerField(default=0)
    seguimiento = models.CharField(max_length=100, blank=True)

    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)
    pagado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "pedido"
        verbose_name_plural = "pedidos"

    def __str__(self):
        return f"Pedido #{self.pk} · {self.get_estado_display()} · ${self.total}"

    @property
    def cantidad_items(self):
        return sum(item.cantidad for item in self.items.all())

    @property
    def direccion_entrega(self):
        if self.metodo_entrega == self.Entrega.RETIRO:
            return f"Retiro en tienda · {settings.SITE_ADDRESS}"
        partes = [self.direccion, self.comuna, self.region]
        return ", ".join(p for p in partes if p)

    @property
    def esta_listo(self):
        return self.estado in (self.Estado.LISTO, self.Estado.ENVIADO, self.Estado.ENTREGADO)


# Orden del flujo logístico que se muestra en la línea de tiempo del pedido.
FLUJO_ESTADOS = [
    Pedido.Estado.PENDIENTE,
    Pedido.Estado.PAGADO,
    Pedido.Estado.PREPARANDO,
    Pedido.Estado.LISTO,
    Pedido.Estado.ENVIADO,
    Pedido.Estado.ENTREGADO,
]


class ItemPedido(models.Model):
    """Copia del producto al momento de la compra (si luego cambias el precio, el pedido no cambia)."""

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="items")
    producto = models.ForeignKey(Producto, on_delete=models.SET_NULL, null=True, blank=True)
    nombre = models.CharField(max_length=200)
    pn = models.CharField(max_length=80)
    precio_unitario = models.PositiveIntegerField()
    cantidad = models.PositiveSmallIntegerField()

    @property
    def subtotal(self):
        return self.precio_unitario * self.cantidad


class Resena(models.Model):
    """Opinión de un cliente sobre un producto (una por cliente y producto)."""

    CALIFICACIONES = [(i, str(i)) for i in range(5, 0, -1)]

    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name="resenas")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="resenas")
    calificacion = models.PositiveSmallIntegerField(choices=CALIFICACIONES, default=5)
    comentario = models.TextField("Comentario", max_length=1500)
    aprobada = models.BooleanField(default=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "reseña"
        verbose_name_plural = "reseñas"
        constraints = [
            models.UniqueConstraint(fields=["producto", "usuario"], name="una_resena_por_cliente_producto"),
        ]

    def __str__(self):
        return f"{self.producto} · {self.calificacion}★ · {self.usuario}"


class MensajeContacto(models.Model):
    ASUNTOS = [
        ("consulta", "Consulta general"),
        ("cotizacion", "Cotización de repuestos"),
        ("envio", "Envío y despacho"),
        ("postventa", "Postventa / garantía"),
        ("otro", "Otro"),
    ]

    nombre = models.CharField(max_length=120)
    email = models.EmailField()
    telefono = models.CharField(max_length=30, blank=True)
    asunto = models.CharField(max_length=20, choices=ASUNTOS, default="consulta")
    mensaje = models.TextField()
    atendido = models.BooleanField(default=False)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "mensaje de contacto"
        verbose_name_plural = "mensajes de contacto"

    def __str__(self):
        return f"{self.nombre} · {self.get_asunto_display()}"
