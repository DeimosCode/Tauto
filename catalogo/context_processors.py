from django.conf import settings

from .models import Categoria
from .permisos import (
    clase_rol,
    es_interno,
    etiqueta_rol,
    puede_administrar,
    puede_eliminar_productos,
    puede_gestionar_pedidos,
    puede_publicar,
    rol_usuario,
)


def tienda(request):
    """Datos globales disponibles en todas las plantillas."""
    data = request.session.get("carrito", {})
    user = request.user
    return {
        "carrito_cantidad": sum(data.values()),
        "site_nombre": settings.SITE_NAME,
        "site_slogan": settings.SITE_TAGLINE,
        "site_email": settings.SITE_EMAIL,
        "site_telefono": settings.SITE_PHONE,
        "site_whatsapp": settings.SITE_WHATSAPP,
        "site_direccion": settings.SITE_ADDRESS,
        "site_horario": settings.SITE_HOURS,
        "envio_costo": settings.ENVIO_COSTO,
        "envio_gratis_desde": settings.ENVIO_GRATIS_DESDE,
        "categorias_menu": Categoria.objects.all(),
        "rol_actual": rol_usuario(user),
        "rol_etiqueta": etiqueta_rol(user),
        "rol_clase": clase_rol(user),
        "es_interno": es_interno(user),
        "puede_publicar": puede_publicar(user),
        "puede_gestionar_pedidos": puede_gestionar_pedidos(user),
        "puede_administrar": puede_administrar(user),
        "puede_eliminar_productos": puede_eliminar_productos(user),
    }
