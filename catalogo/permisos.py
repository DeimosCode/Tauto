"""Reglas de acceso por rol interno.

Roles internos:
- Vendedor: publica productos y agrega/edita/ve pedidos.
- Jefe: publica productos, gestiona pedidos y supervisa el catálogo.
- Administrador: además revisa usuarios, roles, stock y restaura datos.
- Superusuario de Django: acceso total, incluido /admin/.
"""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .models import Perfil

SUPERUSUARIO = "superusuario"

ETIQUETAS_ROL = {
    SUPERUSUARIO: "Superusuario",
    Perfil.Rol.CLIENTE: "Cliente",
    Perfil.Rol.VENDEDOR: "Vendedor",
    Perfil.Rol.JEFE: "Jefe",
    Perfil.Rol.ADMINISTRADOR: "Administrador",
}


def rol_usuario(user):
    """Devuelve el rol efectivo del usuario (sin consultar de más si no hay sesión)."""
    if not getattr(user, "is_authenticated", False):
        return ""
    if user.is_superuser:
        return SUPERUSUARIO
    perfil = getattr(user, "perfil", None)
    return perfil.rol if perfil else Perfil.Rol.CLIENTE


def etiqueta_rol(user):
    return ETIQUETAS_ROL.get(rol_usuario(user), "Cliente")


def clase_rol(user):
    rol = rol_usuario(user)
    return Perfil.Rol.ADMINISTRADOR if rol == SUPERUSUARIO else rol


def es_interno(user):
    return rol_usuario(user) not in ("", Perfil.Rol.CLIENTE)


def puede_publicar(user):
    """Crear y editar productos: vendedor, jefe y administrador."""
    return rol_usuario(user) == SUPERUSUARIO or rol_usuario(user) in (
        Perfil.Rol.VENDEDOR, Perfil.Rol.JEFE, Perfil.Rol.ADMINISTRADOR,
    )


def puede_gestionar_pedidos(user):
    """Ver, crear y editar pedidos: vendedor, jefe y administrador."""
    return rol_usuario(user) == SUPERUSUARIO or rol_usuario(user) in (
        Perfil.Rol.VENDEDOR, Perfil.Rol.JEFE, Perfil.Rol.ADMINISTRADOR,
    )


def puede_administrar(user):
    """Revisar usuarios, roles y restauración: administrador."""
    return rol_usuario(user) == SUPERUSUARIO or rol_usuario(user) == Perfil.Rol.ADMINISTRADOR


def puede_eliminar_productos(user):
    """Eliminar productos del catálogo: jefe y administrador."""
    return rol_usuario(user) == SUPERUSUARIO or rol_usuario(user) in (
        Perfil.Rol.JEFE, Perfil.Rol.ADMINISTRADOR,
    )


def requiere_rol(*roles):
    """Decorador que exige uno de los roles indicados (el superusuario siempre pasa)."""
    def decorador(vista):
        @login_required
        @wraps(vista)
        def _vista(request, *args, **kwargs):
            if rol_usuario(request.user) in (SUPERUSUARIO, *roles):
                return vista(request, *args, **kwargs)
            messages.error(request, "No tienes permisos para acceder a esa sección.")
            return redirect("panel" if es_interno(request.user) else "lista")
        return _vista
    return decorador
