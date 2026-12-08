from django.conf import settings
from django.contrib import admin
from django.contrib.admin.exceptions import NotRegistered
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.utils.html import format_html

from .models import (
    MAX_IMAGENES_PRODUCTO,
    Categoria,
    ImagenProducto,
    ItemPedido,
    Marca,
    MensajeContacto,
    Pedido,
    Perfil,
    Producto,
    Resena,
)

admin.site.site_header = f"{settings.SITE_NAME} · Administración"
admin.site.site_title = settings.SITE_NAME
admin.site.index_title = "Panel de la tienda"


def _solo_superusuario(request):
    """El admin de Django queda reservado exclusivamente al superusuario."""
    return request.user.is_active and request.user.is_superuser


admin.site.has_permission = _solo_superusuario


class PerfilInline(admin.StackedInline):
    model = Perfil
    can_delete = False
    extra = 0
    max_num = 1
    fields = ("rol", "telefono", "region", "comuna", "direccion", "referencia")


try:
    admin.site.unregister(User)
except NotRegistered:
    pass


@admin.register(User)
class UsuarioAdmin(BaseUserAdmin):
    inlines = [PerfilInline]
    list_display = ("username", "email", "rol_mostrado", "is_active", "is_superuser", "date_joined")
    list_filter = ("is_active", "is_superuser", "perfil__rol")

    @admin.display(description="Rol interno")
    def rol_mostrado(self, obj):
        perfil = getattr(obj, "perfil", None)
        return perfil.get_rol_display() if perfil else "—"


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "cantidad_productos")
    search_fields = ("nombre",)

    @admin.display(description="Productos")
    def cantidad_productos(self, obj):
        return obj.productos.count()


@admin.register(Marca)
class MarcaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "cantidad_productos")
    search_fields = ("nombre",)

    @admin.display(description="Productos")
    def cantidad_productos(self, obj):
        return obj.productos.count()


class ImagenInline(admin.TabularInline):
    model = ImagenProducto
    extra = 1
    max_num = 5
    fields = ("imagen", "alt", "orden")
    verbose_name = "imagen extra"
    verbose_name_plural = "imágenes extra (máx. 5 en total con la portada)"

    def get_max_num(self, request, obj=None, **kwargs):
        max_num = MAX_IMAGENES_PRODUCTO
        if obj and obj.imagen:
            max_num -= 1  # la portada ocupa uno de los 5 espacios
        return max_num


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("miniatura", "nombre", "pn", "marca", "categoria", "precio", "stock", "activo")
    list_display_links = ("miniatura", "nombre")
    list_editable = ("precio", "stock", "activo")
    list_filter = ("categoria", "marca", "activo")
    search_fields = ("nombre", "pn", "descripcion", "descripcion_corta")
    inlines = [ImagenInline]
    fieldsets = (
        ("Información", {"fields": ("nombre", "descripcion_corta", "descripcion", "especificaciones")}),
        ("Clasificación", {"fields": ("categoria", "marca", "pn")}),
        ("Venta e inventario", {"fields": ("precio", "stock", "imagen", "activo")}),
    )

    @admin.display(description="")
    def miniatura(self, obj):
        if obj.imagen:
            return format_html(
                '<img src="{}" style="width:44px;height:44px;object-fit:cover;border-radius:6px">',
                obj.imagen.url,
            )
        return "—"


class ItemInline(admin.TabularInline):
    model = ItemPedido
    extra = 0
    readonly_fields = ("producto", "nombre", "pn", "precio_unitario", "cantidad")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ("id", "usuario", "nombre_contacto", "estado", "metodo_entrega", "responsable", "total", "creado")
    list_filter = ("estado", "metodo_entrega", "creado")
    search_fields = ("buy_order", "usuario__username", "usuario__email", "nombre_contacto", "email_contacto", "telefono")
    readonly_fields = (
        "buy_order", "token", "codigo_autorizacion", "tarjeta_ultimos4", "tipo_pago",
        "cuotas", "subtotal", "costo_envio", "total", "stock_descontado", "creado",
        "actualizado", "pagado_en",
    )
    inlines = [ItemInline]
    fieldsets = (
        ("Estado", {"fields": ("estado", "responsable", "seguimiento", "nota_interna")}),
        ("Cliente", {"fields": ("usuario", "nombre_contacto", "email_contacto", "telefono")}),
        ("Entrega", {"fields": ("metodo_entrega", "region", "comuna", "direccion", "referencia", "nota_cliente")}),
        ("Montos", {"fields": ("subtotal", "costo_envio", "total", "stock_descontado")}),
        ("Pago Webpay", {"fields": ("buy_order", "token", "codigo_autorizacion", "tarjeta_ultimos4", "tipo_pago", "cuotas", "pagado_en")}),
        ("Fechas", {"fields": ("creado", "actualizado")}),
    )
    actions = ("marcar_preparando", "marcar_listo", "marcar_enviado", "marcar_entregado")

    @admin.action(description="Marcar como “En preparación”")
    def marcar_preparando(self, request, queryset):
        queryset.update(estado=Pedido.Estado.PREPARANDO, responsable=request.user)

    @admin.action(description="Marcar como “Listo para retirar / despachar”")
    def marcar_listo(self, request, queryset):
        queryset.update(estado=Pedido.Estado.LISTO, responsable=request.user)

    @admin.action(description="Marcar como “Enviado”")
    def marcar_enviado(self, request, queryset):
        queryset.update(estado=Pedido.Estado.ENVIADO, responsable=request.user)

    @admin.action(description="Marcar como “Entregado”")
    def marcar_entregado(self, request, queryset):
        queryset.update(estado=Pedido.Estado.ENTREGADO, responsable=request.user)


@admin.register(Resena)
class ResenaAdmin(admin.ModelAdmin):
    list_display = ("producto", "usuario", "calificacion", "aprobada", "creado")
    list_filter = ("aprobada", "calificacion", "creado")
    search_fields = ("producto__nombre", "usuario__username", "comentario")
    list_editable = ("aprobada",)


@admin.register(Perfil)
class PerfilAdmin(admin.ModelAdmin):
    list_display = ("usuario", "rol", "telefono", "comuna", "region", "direccion")
    list_filter = ("rol",)
    search_fields = ("usuario__username", "usuario__email", "telefono", "direccion", "comuna")


@admin.register(MensajeContacto)
class MensajeContactoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "email", "asunto", "atendido", "creado")
    list_filter = ("atendido", "asunto", "creado")
    search_fields = ("nombre", "email", "mensaje")
    list_editable = ("atendido",)
    readonly_fields = ("creado",)
